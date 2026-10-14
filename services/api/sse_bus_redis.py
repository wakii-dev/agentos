"""Redis pub/sub transport for the SSE bus — cross-replica fan-out (R-7, R-17).

The in-process SSE bus (:mod:`services.api.sse_bus`) only reaches subscribers in
the SAME process. With >1 API replica, an event published on pod A never reaches
an SSE client connected to pod B. This module is the deterministic transport that
closes that gap (spec ``enterprise-scale-25k``, T-1): every published envelope is
mirrored onto a per-stream Redis pub/sub channel, and each API pod runs a listener
that re-delivers remote envelopes to its own local subscribers.

Design (harness-first — reliability is engineered into the transport, not the
model):

* **Per-stream channels (R-17):** ``sse:v1:<tenant>:<stream_id>`` — namespace +
  version + tenant + id. Publishers use the exact channel (so ``PUBSUB CHANNELS
  sse:v1:*`` shows live streams and a future dashboard pod could subscribe to one
  tenant). The listener holds a STANDING ``PSUBSCRIBE sse:v1:*`` so there is **no
  per-subscriber subscribe window** — a connected subscriber's pod is already
  listening, so no cross-pod event is lost between "subscriber appears" and
  "subscribed". Tenant isolation stays a DRAIN-time concern (``sse_drain.py``,
  unchanged): the pod re-delivers locally and the per-subscriber drain filter
  drops other tenants' envelopes.
* **Origin skip:** each pod tags messages with a per-process :data:`ORIGIN` and
  drops its own echo (it already delivered locally at publish time) — so a
  publisher never double-delivers to its own subscribers.
* **Modes (``settings.sse_bus_mode``):** ``memory`` (never use Redis — single
  replica), ``redis`` (required — raise at bridge start if unreachable), ``auto``
  (Redis when reachable, else in-process + ``agentops_sse_bus_fallback_total``).
* **ONE Redis gateway (TD-0344):** both clients come from
  :mod:`services.runtime.cache` — ``get_pubsub_client()`` (sync, publish side,
  process-singleton with the gateway's failed-connect cooldown) and
  ``make_async_pubsub_client()`` (async, a DEDICATED connection for the listener).
  This transport never dials Redis itself, so it inherits the gateway's logical
  DB separation (``redis_pubsub_url`` → ``REDIS_URL`` fallback, R-17), its
  fail-fast socket budget, its ``agentops_redis_errors_total{purpose}`` signal
  and — the reason this moved — its **Sentinel awareness**: under
  ``redis_sentinels`` the client is re-resolved via ``master_for``, so a failover
  no longer pins cross-pod fan-out to a dead node (R-11).
* **Reconnect:** the async listener reconnects with backoff on transient errors
  (redis-py PubSub re-subscribes to its prior patterns on reconnect — verified
  Context7 ``/redis/redis-py``); each reconnect increments a counter.

Injection seams (``sync_client`` / ``async_client``) let tests simulate two pods
sharing one broker with no real Redis — see ``test_sse_bus_multipod.py``.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Callable, Optional
from uuid import uuid4

from prometheus_client import Counter

logger = logging.getLogger("agentops.sse_bus.redis")

# ── R-17 channel naming: sse:v1:<tenant>:<stream_id> ─────────────────────────
CHANNEL_NS = "sse"
CHANNEL_VERSION = "v1"
_CHANNEL_PREFIX = f"{CHANNEL_NS}:{CHANNEL_VERSION}"
#: Publish-side segment for an untagged / legacy / system envelope (no tenant).
#: Chosen so the subscribe-side wildcard still matches (parity with the drain's
#: "untagged envelope visible to all" rule).
_TENANT_UNTAGGED = "_all"
#: Standing subscribe pattern — every tenant's SSE channels on this pod.
_SUBSCRIBE_PATTERN = f"{_CHANNEL_PREFIX}:*"

#: Per-process origin — a pod skips its own echo (already delivered locally).
ORIGIN = uuid4().hex

_RECONNECT_BACKOFF_S = 2.0

VALID_MODES = ("auto", "redis", "memory")

# ── metrics (default REGISTRY → scraped by the API /metrics endpoint) ────────
SSE_BUS_PUBLISHED = Counter(
    "agentops_sse_bus_published_total",
    "SSE envelopes published, by transport (redis = mirrored cross-pod, memory = local only)",
    ["transport"],
)
SSE_BUS_DELIVERED = Counter(
    "agentops_sse_bus_delivered_total",
    "SSE envelopes delivered to a local subscriber queue",
)
SSE_BUS_RECONNECT = Counter(
    "agentops_sse_bus_reconnect_total",
    "Redis SSE listener reconnects after a transient error",
)
SSE_BUS_FALLBACK = Counter(
    "agentops_sse_bus_fallback_total",
    "SSE bus degraded to the in-process transport (auto: Redis unreachable; redis: required but down)",
    ["mode"],
)


def channel_for(tenant: Optional[str], stream_id: str) -> str:
    """R-17 per-stream publish channel ``sse:v1:<tenant>:<stream_id>``.

    A blank/``None`` tenant maps to the ``_all`` segment so every subscriber's
    standing wildcard still matches it (untagged events stay visible to all,
    exactly like the in-process + drain behaviour)."""
    seg = (tenant or "").strip() or _TENANT_UNTAGGED
    return f"{_CHANNEL_PREFIX}:{seg}:{stream_id}"


def subscribe_pattern() -> str:
    """Standing ``PSUBSCRIBE`` pattern covering every tenant's SSE channels."""
    return _SUBSCRIBE_PATTERN


def resolve_mode() -> str:
    """SSE bus transport mode from settings (``auto`` default; unknown ⇒ auto)."""
    try:
        from .config import settings
        mode = (getattr(settings, "sse_bus_mode", "auto") or "auto").strip().lower()
    except Exception:  # noqa: BLE001 — settings import must never break the bus
        return "auto"
    return mode if mode in VALID_MODES else "auto"


class RedisSSETransport:
    """Cross-pod fan-out transport bound to one :class:`~services.api.sse_bus.SSEBus`.

    ``deliver_local`` is the bus's ``_publish_local`` — remote envelopes are
    delivered through it exactly like a local publish (allocating a local event
    id + replay entry), so same-pod reconnect replay is unchanged.
    """

    def __init__(
        self,
        deliver_local: Callable[..., Any],
        *,
        sync_client: Any = None,
        async_client: Any = None,
        origin: Optional[str] = None,
    ) -> None:
        self._deliver_local = deliver_local
        # Per-process origin so a pod skips its own echo. Per-INSTANCE (not the
        # module default) so a test can stand up two buses in one process and have
        # them behave like two distinct pods.
        self._origin = origin or ORIGIN
        # Publish client (sync): injected (tests) or, in production, fetched from
        # the Redis gateway on first publish (so the worker publishes without
        # starting the async listener). ``self._pub`` therefore only ever holds an
        # INJECTED client — the gateway memoizes the real one.
        self._pub: Any = sync_client
        self._pub_injected = sync_client is not None
        # Listener (async): started by start() on API replicas only.
        self._async_client: Any = async_client
        self._async_injected = async_client is not None
        self._listen_task: Optional[asyncio.Task] = None
        self._stop = False
        self._active = False  # True once a Redis listener is wired

    # ── Publish (sync; called from both async + sync bus publishers) ─────────
    def publish(
        self,
        topic: str,
        event: str,
        data: dict,
        *,
        run_id: Optional[str],
        trace_id: Optional[str],
        tenant: Optional[str],
    ) -> None:
        """Best-effort mirror of one envelope onto its per-stream Redis channel.

        Local delivery already happened in the bus, so a Redis hiccup never costs
        same-pod subscribers their event — only cross-pod fan-out (covered by the
        FE safety-net re-fetch). Increments ``published_total{transport}``."""
        client = self._publish_client()
        if client is None:
            _count_published("memory")
            return
        channel = channel_for(tenant, topic)
        message = json.dumps({
            "origin": self._origin, "topic": topic, "event": event, "data": data,
            "run_id": run_id, "trace_id": trace_id, "tenant": tenant,
        }, default=str)
        try:
            client.publish(channel, message)
            _count_published("redis")
        except Exception as exc:  # degrade loud, never raise into the caller
            logger.warning("sse_bus: redis publish failed (local delivery unaffected): %s", exc)
            _count_published("memory")

    def _publish_client(self) -> Any:
        """The sync publish client — from the ONE Redis gateway (TD-0344).

        ``memory`` ⇒ ``None`` (no mirror). ``auto``/``redis`` ⇒
        ``cache.get_pubsub_client()``, whose process-singleton already provides
        everything this method used to hand-roll: one connection per pod, a
        cooldown before a FAILED connect is re-dialled (so a down Redis is not
        hammered once per publish) and Sentinel master re-discovery. Not cached on
        ``self`` — the gateway owns the memoization, and caching it here would pin a
        client the gateway has since re-dialled after a failover.

        Publish stays best-effort in EVERY mode (local delivery already happened);
        only :meth:`start` fails loud, and only for ``mode=redis``."""
        if self._pub_injected:
            return self._pub
        if resolve_mode() == "memory":
            return None
        from services.runtime import cache

        return cache.get_pubsub_client()

    # ── Listener (async; API replicas) ───────────────────────────────────────
    async def start(self) -> bool:
        """Wire the cross-pod listener. Idempotent. Returns True when active.

        ``memory`` ⇒ no listener (single replica). ``auto`` ⇒ listener when Redis
        is reachable, else in-process fallback + a warning metric. ``redis`` ⇒
        required: raises :class:`SSEBusRedisUnavailable` when unreachable (fail
        loud at startup)."""
        if self._listen_task is not None:
            return True
        self._stop = False
        mode = resolve_mode()
        if mode == "memory":
            logger.info("sse_bus: mode=memory — in-process bus only (single replica).")
            self._active = False
            return False

        client = self._async_client
        if client is None:
            from services.runtime import cache

            # The gateway owns URL/Sentinel resolution AND the health ping; it is
            # fail-SAFE (``None`` on any fault, unconfigured included), so the
            # mode-specific loudness stays here in ``_degrade``.
            client = await cache.make_async_pubsub_client()
            if client is None:
                return self._degrade(
                    mode, "no reachable pub/sub Redis from the cache gateway "
                          "(see agentops_redis_errors_total{purpose=\"pubsub\"})")
            self._async_client = client
        else:
            # Injected client (tests): still honour a redis-required ping if present.
            try:
                ping = getattr(client, "ping", None)
                if ping is not None:
                    res = ping()
                    if asyncio.iscoroutine(res):
                        await res
            except Exception as exc:  # noqa: BLE001
                return self._degrade(mode, str(exc))

        self._listen_task = asyncio.create_task(self._listen_loop(client))
        self._active = True
        logger.info(
            "sse_bus: Redis fan-out ACTIVE (pattern=%s origin=%s mode=%s)",
            _SUBSCRIBE_PATTERN, self._origin[:8], mode,
        )
        return True

    def _degrade(self, mode: str, reason: str) -> bool:
        """Fall back to the in-process bus; loud per mode. Raises in ``redis``."""
        SSE_BUS_FALLBACK.labels(mode=mode).inc()
        self._active = False
        if mode == "redis":
            logger.critical("sse_bus: mode=redis but Redis is unavailable (%s) — fan-out REQUIRED.", reason)
            raise SSEBusRedisUnavailable(reason)
        logger.warning("sse_bus: Redis unavailable (%s) — degrading to in-process bus (mode=%s).", reason, mode)
        return False

    async def _listen_loop(self, client: Any) -> None:
        """Re-deliver remote envelopes to local subscribers; reconnect on error."""
        attempt = 0
        while not self._stop:
            if attempt > 0:
                SSE_BUS_RECONNECT.inc()
            attempt += 1
            pubsub = None
            try:
                pubsub = client.pubsub()
                await pubsub.psubscribe(_SUBSCRIBE_PATTERN)
                self._active = True
                async for msg in pubsub.listen():
                    if self._stop:
                        break
                    if msg.get("type") != "pmessage":
                        continue  # subscribe-confirmation / non-pattern frames
                    self._handle_remote(msg.get("data"))
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001 — reconnect with backoff
                logger.warning(
                    "sse_bus: redis listener error, reconnecting in %.0fs: %s",
                    _RECONNECT_BACKOFF_S, exc,
                )
                try:
                    await asyncio.sleep(_RECONNECT_BACKOFF_S)
                except asyncio.CancelledError:
                    break
            finally:
                if pubsub is not None:
                    await _close_quietly(pubsub)

    def _handle_remote(self, raw: Any) -> None:
        """Decode + locally re-deliver one Redis envelope. Skips our own echo.

        Extracted so it is unit-testable without Redis. Never raises — one torn
        message must not kill the listener loop."""
        try:
            payload = json.loads(raw)
        except Exception:  # noqa: BLE001 — non-JSON / bytes-less frame
            return
        if not isinstance(payload, dict) or payload.get("origin") == self._origin:
            return
        try:
            self._deliver_local(
                payload["topic"], payload["event"], payload.get("data") or {},
                run_id=payload.get("run_id"), trace_id=payload.get("trace_id"),
                tenant=payload.get("tenant"),
            )
        except Exception as exc:  # noqa: BLE001 — one bad message never kills the loop
            logger.warning("sse_bus: remote deliver failed: %s", exc)

    async def stop(self) -> None:
        """Cancel the listener + close clients. Safe when never started."""
        self._stop = True
        task, self._listen_task = self._listen_task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # pragma: no cover — teardown
                pass
        if not self._async_injected:
            await _close_quietly(self._async_client)
            self._async_client = None
        # The publish client is NOT ours to close: it is the gateway's process
        # singleton, shared with every other pub/sub caller in this pod. Only an
        # INJECTED client is owned by whoever injected it (tests close their own).
        self._active = False

    @property
    def active(self) -> bool:
        return self._active


class SSEBusRedisUnavailable(RuntimeError):
    """Raised at bridge start when ``sse_bus_mode=redis`` but Redis is unreachable."""


def _count_published(transport: str) -> None:
    try:
        SSE_BUS_PUBLISHED.labels(transport=transport).inc()
    except Exception:  # noqa: BLE001 — metrics are best-effort
        logger.debug("sse_bus: published metric emit failed", exc_info=True)


def count_delivered(n: int = 1) -> None:
    """Increment the local-delivery counter (called by the bus ``_deliver``)."""
    if n <= 0:
        return
    try:
        SSE_BUS_DELIVERED.inc(n)
    except Exception:  # noqa: BLE001
        logger.debug("sse_bus: delivered metric emit failed", exc_info=True)


async def _close_quietly(client: Any) -> None:
    """Best-effort close of a sync or async redis client / pubsub."""
    if client is None:
        return
    closer = getattr(client, "aclose", None) or getattr(client, "close", None)
    if closer is None:
        return
    try:
        res = closer()
        if asyncio.iscoroutine(res):
            await res
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass
