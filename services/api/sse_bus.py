"""Publish/subscribe bus for Server-Sent Events (ADR-0005).

Each subscriber gets its own bounded ``asyncio.Queue`` keyed by topic; publishers
push to every subscriber queue for the topic.

Design notes:

* Publishers may be sync (called from blocking DB code in
  ``services/runtime/store.py``) or async. ``publish_sync()`` schedules delivery
  on each subscriber's loop via ``loop.call_soon_threadsafe`` so a sync caller
  does not need an active event loop. ``publish()`` is the natural async variant.
* Subscriber queues are bounded (default 256 events). If a queue is full the
  oldest event is dropped — slow consumers never back-pressure publishers.
* A per-topic monotonic event id is kept in ``_event_seq`` (per pod, reset on
  restart) for same-pod replay of the non-durable topics.
* A bounded ring buffer per topic (default 128 entries) feeds that replay.
* **Run topics are durable** (``runs:<run_id>``, spec teach-recorded-workflow-e2e
  R-16, review UI-1): ``publish``/``publish_sync`` first append the envelope to the
  run's Postgres log (``services.runtime.run_stream_events``), whose ``seq`` is
  monotonic per run on every replica — that ``seq`` is the id they return and the
  ``Last-Event-ID`` ``GET /runs/{id}/events`` replays from. A failed append raises
  (the frame is not published). Other topics keep no persistence: a restart drops
  their buffer; browsers reconnect and the FE invalidates queries.

**Cross-replica fan-out (R-7, spec enterprise-scale-25k).** The local delivery
above is per-process. To work across N API replicas, every publish is ALSO
mirrored onto a per-stream Redis pub/sub channel and each pod runs a listener
that re-delivers remote envelopes to its own local subscribers — see
:mod:`services.api.sse_bus_redis`. The in-process semantics here (ordering per
stream, bounded queues, same-pod replay) are unchanged; the Redis layer is purely
the cross-pod transport. ``start_redis_bridge`` / ``stop_redis_bridge`` wire it on
the API lifespan. Worker publishers mirror lazily (publish-only, no listener).
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from .sse_bus_redis import RedisSSETransport, SSEBusRedisUnavailable, count_delivered

logger = logging.getLogger("agentos.sse_bus")

# Tunables (intentionally module-level constants — no env knob yet).
QUEUE_MAXSIZE = 256
REPLAY_BUFFER_SIZE = 128


def _utc_now_iso() -> str:
    """ISO-8601 UTC with a trailing ``Z`` per ADR-0005 envelope.

    Single ``datetime.now()`` snapshot — calling it twice can straddle a second
    boundary and emit a timestamp whose milliseconds disagree with its seconds
    (e.g. ``08:00:00.001Z`` when the wall clock just rolled to ``08:00:01``).
    Captured once to make the envelope ``ts`` field monotonic-friendly across
    rapid bursts.
    """
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _envelope(event: str, data: dict, *, run_id: str | None = None,
              trace_id: str | None = None, tenant: str | None = None) -> dict[str, Any]:
    """The ADR-0005 envelope — ONE spelling for live delivery and the durable log."""
    envelope: dict[str, Any] = {"event": event, "data": data, "ts": _utc_now_iso()}
    if run_id is not None:
        envelope["run_id"] = run_id
    if trace_id is not None:
        envelope["trace_id"] = trace_id
    if tenant:
        envelope["tenant"] = tenant
    return envelope


def _persist(topic: str, event: str, data: dict, *, run_id: str | None = None,
             trace_id: str | None = None, tenant: str | None = None) -> int | None:
    """Durable append for a run topic (→ its ``seq``); ``None`` for any other topic."""
    from services.runtime.run_stream_events import persist_for_topic, run_id_of

    if run_id_of(topic) is None:
        return None
    return persist_for_topic(topic, _envelope(event, data, run_id=run_id,
                                              trace_id=trace_id, tenant=tenant))


class SSEBus:
    """Fan-out bus for SSE event delivery (local + cross-pod via Redis)."""

    def __init__(self) -> None:
        # topic → list of (queue, loop) tuples. ``loop`` is captured at
        # ``subscribe`` time so cross-thread sync publishers can schedule
        # ``put_nowait`` safely.
        self._subscribers: dict[str, list[tuple[asyncio.Queue, asyncio.AbstractEventLoop]]] = (
            defaultdict(list)
        )
        # topic → deque of (event_id, envelope) for Last-Event-ID replay.
        self._replay: dict[str, deque[tuple[int, dict]]] = defaultdict(
            lambda: deque(maxlen=REPLAY_BUFFER_SIZE)
        )
        # topic → next event id (monotonic, per-topic, per-pod).
        self._event_seq: dict[str, int] = defaultdict(int)
        # Cross-pod transport (Redis pub/sub). Lazy — no connection until a
        # publish mirrors or ``start_redis_bridge`` wires the listener.
        self._transport = RedisSSETransport(self._publish_local)

    # ── Publishing ────────────────────────────────────────────────────────
    def _build_envelope(
        self,
        topic: str,
        event: str,
        data: dict,
        *,
        run_id: str | None = None,
        trace_id: str | None = None,
        tenant: str | None = None,
    ) -> tuple[int, dict]:
        """Allocate the next event id and build the ADR-0005 envelope.

        ``tenant`` (the owning run's chain) is stamped on the envelope so the
        per-subscriber drain loop can hard-filter a global firehose
        (``runs:global`` / ``approvals:global``): a subscriber only receives
        envelopes whose ``tenant`` matches its own (admins + untagged
        legacy/system events bypass — see ``_drain_subscription``). A blank /
        ``None`` tenant is intentionally NOT stamped so legacy events stay
        visible to all (cannot be isolated)."""
        self._event_seq[topic] += 1
        event_id = self._event_seq[topic]
        envelope = _envelope(event, data, run_id=run_id, trace_id=trace_id, tenant=tenant)
        self._replay[topic].append((event_id, envelope))
        return event_id, envelope

    def _publish_local(
        self,
        topic: str,
        event: str,
        data: dict,
        *,
        run_id: str | None = None,
        trace_id: str | None = None,
        tenant: str | None = None,
    ) -> int:
        """Allocate id, append to replay, deliver to THIS process's subscribers.

        The shared core for both public publishers AND the Redis listener (a
        remote envelope is delivered locally without being re-mirrored to Redis).
        """
        event_id, envelope = self._build_envelope(
            topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant
        )
        self._deliver(topic, event_id, envelope)
        return event_id

    async def publish(
        self,
        topic: str,
        event: str,
        data: dict,
        *,
        run_id: str | None = None,
        trace_id: str | None = None,
        tenant: str | None = None,
    ) -> int:
        """Publish ``event`` to all subscribers of ``topic``. Async variant (the durable
        append of a run topic runs off the event loop)."""
        durable = await asyncio.to_thread(
            _persist, topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant)
        event_id = self._publish_local(
            topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant
        )
        self._transport.publish(
            topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant
        )
        return event_id if durable is None else durable

    def publish_sync(
        self,
        topic: str,
        event: str,
        data: dict,
        *,
        run_id: str | None = None,
        trace_id: str | None = None,
        tenant: str | None = None,
    ) -> int:
        """Publish from synchronous code. Schedules delivery on each subscriber's loop.

        Safe to call from blocking DB code (e.g. ``Store.audit``) even when no
        event loop is running in the calling thread. A run topic is appended to its
        durable log first (→ the returned id is the run's ``seq``); a failed append
        raises before anything is delivered.
        """
        durable = _persist(topic, event, data, run_id=run_id, trace_id=trace_id,
                           tenant=tenant)
        event_id = self._publish_local(
            topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant
        )
        self._transport.publish(
            topic, event, data, run_id=run_id, trace_id=trace_id, tenant=tenant
        )
        return event_id if durable is None else durable

    # ── Cross-pod fan-out (Redis) — delegated to RedisSSETransport ──────────
    async def start_redis_bridge(self) -> bool:
        """Wire cross-pod fan-out per ``settings.sse_bus_mode``. Idempotent.

        Returns True when the Redis listener is active. ``memory`` / an
        unreachable Redis in ``auto`` mode ⇒ single-process in-memory bus (caller
        must keep replicaCount=1 for correct cross-pod delivery). ``redis`` mode
        raises :class:`~services.api.sse_bus_redis.SSEBusRedisUnavailable` when
        Redis is unreachable (fail loud at startup)."""
        return await self._transport.start()

    async def stop_redis_bridge(self) -> None:
        """Cancel the listener + close clients. Safe to call when never started."""
        await self._transport.stop()

    def _deliver(self, topic: str, event_id: int, envelope: dict) -> None:
        """Push the envelope to every live subscriber queue for ``topic``."""
        subs = list(self._subscribers.get(topic, ()))
        if not subs:
            return
        item = (event_id, envelope)
        delivered = 0
        for queue, loop in subs:
            try:
                if loop.is_running():
                    loop.call_soon_threadsafe(self._try_put_nowait, queue, item)
                else:
                    self._try_put_nowait(queue, item)
                delivered += 1
            except RuntimeError:
                # Loop closed between subscribe and publish — ignore.
                continue
        count_delivered(delivered)

    @staticmethod
    def _try_put_nowait(queue: asyncio.Queue, item: tuple[int, dict]) -> None:
        """Non-blocking put; drops oldest on overflow."""
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()  # drop oldest
                queue.put_nowait(item)
            except Exception:  # pragma: no cover — race on overflow
                logger.warning("sse_bus: dropped event for full queue on topic")

    # ── Subscription ──────────────────────────────────────────────────────
    @asynccontextmanager
    async def subscribe(
        self, topic: str, *, last_event_id: int | None = None
    ) -> AsyncIterator[asyncio.Queue]:
        """Async context manager — yields the subscriber's bounded queue.

        Optional ``last_event_id`` triggers a synchronous replay of buffered
        events with ``event_id > last_event_id`` BEFORE the queue is exposed to
        live publishers (replay-then-tail semantics).
        """
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_MAXSIZE)

        # Replay first (drops events that arrived BEFORE we registered).
        if last_event_id is not None:
            for eid, env in list(self._replay.get(topic, ())):
                if eid > last_event_id:
                    queue.put_nowait((eid, env))

        entry = (queue, loop)
        self._subscribers[topic].append(entry)
        try:
            yield queue
        finally:
            try:
                self._subscribers[topic].remove(entry)
            except ValueError:  # pragma: no cover
                pass
            if not self._subscribers[topic]:
                # Clean up empty topic keys to bound memory.
                self._subscribers.pop(topic, None)

    # ── Test helpers (NOT for production code paths) ─────────────────────
    def _reset_for_tests(self) -> None:
        """Wipe subscribers + replay buffers. Tests only."""
        self._subscribers.clear()
        self._replay.clear()
        self._event_seq.clear()


# Module-level singleton — import this everywhere.
sse_bus = SSEBus()


# Topic constants — single source of truth (no string typos at call sites).
TOPIC_RUNS_GLOBAL = "runs:global"
TOPIC_APPROVALS_GLOBAL = "approvals:global"


def topic_run_events(run_id: str) -> str:
    """Canonical topic name for run-scoped lifecycle events."""
    return f"runs:{run_id}"


async def start_sse_bridge(logger: logging.Logger) -> None:
    """Wire the SSE bus to Redis for cross-pod fan-out (replicas>1), owning the
    fail-loud policy so app startup only has to call this.

    ``mode=redis`` REQUIRES a reachable Redis: degrading to the in-process bus
    would SILENTLY drop every event published on another pod (a silent-wrong the
    harness forbids), so we fail LOUD and let the pod crash-loop visibly.
    ``auto``/``memory`` never raise — they degrade to the single-process bus by
    design. No-op bus when REDIS_URL is unset."""
    try:
        await sse_bus.start_redis_bridge()
    except SSEBusRedisUnavailable:
        logger.critical(
            "sse_bus: mode=redis but Redis unreachable at startup — failing loud "
            "(cross-pod SSE fan-out is required for multi-replica)")
        raise
    except Exception as exc:  # auto/memory: never block startup on the bus bridge
        logger.warning("sse_bus redis bridge start failed (in-memory fallback): %s", exc)


async def stop_sse_bridge(logger: logging.Logger) -> None:
    """Best-effort teardown of the Redis bridge; teardown must never raise."""
    try:
        await sse_bus.stop_redis_bridge()
    except Exception as exc:  # never let teardown raise
        logger.warning("sse_bus redis bridge shutdown error: %s", exc)
