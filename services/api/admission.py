"""Process-level admission control for expensive conversational turns (T-7, R-13).

Harness framing (rules.md §0 — **Orchestration** tier). This is the OUTER bound of
a two-layer backpressure design that keeps an API pod healthy under a load spike
instead of letting it die with a 503-storm:

    request ──▶ [admission: bounded concurrent TURNS] ──▶ turn body
                     (this module)                         │
                                                           ├─ retrieval / verifier (deterministic)
                                                           └─ [llm_concurrency: bounded LLM CALLS] ──▶ model
                                                                (services/runtime/ai/llm_concurrency.py)

Why two layers (capacity math — the thing TD-0313 alone did not cover):

* ``settings.llm_max_concurrency`` (default **8**) bounds concurrent *blocking LLM
  calls* per process. A slot is held only for the few seconds of ONE guard /
  compose / output-guard call (TD-0313). It protects the model + the request
  threadpool from too many simultaneous blocking calls.
* ``settings.admission_max_inflight`` (default **64**) bounds concurrent *turns*
  per process. A slot is held for the WHOLE turn — admit → SSE stream end — which
  spans retrieval, up to three *sequential* LLM calls, verification and streaming.
  It protects everything a turn holds that the LLM semaphore does not count: an
  open SSE connection, a request-threadpool task, a parked DB connection, the
  event loop's attention.

Relationship: ``admission_max_inflight ≥ llm_max_concurrency`` **by design**
(64 ≥ 8). Within a turn the three LLM calls run one after another, so N admitted
turns demand at most N concurrent LLM calls, throttled down to
``llm_max_concurrency`` — the excess turns simply *wait on the inner LLM
semaphore* (bounded, degrading to ``LLMUnavailableError`` → a refusal), they are
not rejected at the door. The door (this module) only rejects when more than
``admission_max_inflight`` turns are in the building at once: those callers wait a
bounded ``settings.admission_queue_wait_s`` (default **8 s**) in a FIFO queue and,
if still not admitted, get a typed :class:`TurnRejected` — which the surface turns
into a polite "Em đang bận xíu…" SSE frame (verdict ``abstained``, tier ``busy``).
**Never a 503, never a liveness-kill, never a blocked event loop** (R-13).

Degrade-to-resolvable, not silent-wrong (rules.md §0 invariant 4): a rejected turn
is a visible, honest "I'm busy, try again" — the employee can retry, nothing is
answered wrongly, and ``/healthz`` keeps being served because admission waiting is
pure ``asyncio`` (it yields the loop; it never ties up a thread spinning).

Event-loop safety. ``agentops-api`` runs **one uvicorn worker per pod → one event
loop per process** (spec §Context). The primary path is therefore a single
process-wide :class:`asyncio.Semaphore` acquired on that loop with
:func:`asyncio.wait_for` — waiting yields to the loop, so N queued turns never
starve ``/healthz``. A :func:`acquire_admission_sync` variant is provided for a
caller that admits from *inside* a worker thread; when the API loop is running it
**bridges to the very same semaphore** (one source of truth), and only falls back
to a standalone :class:`threading.BoundedSemaphore` when there is no running loop
at all (pure-sync contexts / tests), where no async admit can race it.

Copy belongs to the SURFACE, not here (spec §Design "Câu chữ là thuộc tính của bề
mặt"): this generic controller raises :class:`TurnRejected` and offers
:func:`busy_event` to shape the frame, but the words come from the caller
(``kb_persona.GUARD_BUSY_REPLY`` for the KB assistant). Metrics are defined HERE
(mirrors :mod:`services.runtime.ai.llm_concurrency`), label cardinality bounded by
``surface`` (a fixed small set of conversational surfaces, never free text).
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Callable

from prometheus_client import Counter, Gauge, Histogram

logger = logging.getLogger("agentops.api.admission")

# ── Metrics (defined in THIS module; mirrors llm_concurrency) ────────────────
#: ``surface`` ∈ the fixed set of conversational surfaces (kb_chat | teams_chat |
#: …). Never a tenant id or free text — cardinality is bounded by construction.
ADMISSION_INFLIGHT = Gauge(
    "agentops_admission_inflight",
    "Conversational turns currently holding an admission slot (per process)",
)
ADMISSION_QUEUE_DEPTH = Gauge(
    "agentops_admission_queue_depth",
    "Turns currently waiting for an admission slot (bounded FIFO queue; per process)",
)
ADMISSION_WAIT_SECONDS = Histogram(
    "agentops_admission_wait_seconds",
    "Time a turn waited for an admission slot (observed on admit AND on rejection)",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0),
)
ADMISSION_REJECTED = Counter(
    "agentops_admission_rejected_total",
    "Turns rejected after waiting the bounded time for an admission slot (→ polite 'busy')",
    ["surface"],
)
ADMISSION_LIMIT = Gauge(
    "agentops_admission_max_inflight",
    "Configured max simultaneous admitted turns (per process)",
)

#: Busy-frame contract (spec R-13): a terminal ``done`` frame with the surface's
#: own copy, verdict ``abstained`` (matches ``kb_answer_frames.VERDICT_ABSTAINED``)
#: and a dedicated ``busy`` tier so backpressure is distinguishable in metrics /
#: the transcript from a content-guard abstain.
BUSY_VERDICT = "abstained"
BUSY_TIER = "busy"

# Fail-safe defaults — used only if Settings cannot be read (import/config fault).
# Mirror kb_serving_settings.KbServingSettings defaults.
_DEFAULT_MAX_INFLIGHT = 64
_DEFAULT_WAIT_S = 8.0
#: Wall-clock grace added to the sync bridge's own timeout, so the calling thread
#: never hangs forever if the event loop is wedged (the coroutine enforces the
#: real bounded wait and rejects first in the normal case).
_SYNC_GRACE_S = 1.0

# ── Process-global state (behind locks; mirrors llm_concurrency's shape) ──────
_state_lock = threading.Lock()
_sema: asyncio.Semaphore | None = None
_sema_loop: asyncio.AbstractEventLoop | None = None
_thread_sema: threading.BoundedSemaphore | None = None  # no-running-loop fallback

_inflight_lock = threading.Lock()
_inflight = 0
_queue_lock = threading.Lock()
_queue_depth = 0

# Test-only overrides. Production leaves these None → values come from Settings.
_override_max: int | None = None
_override_wait_s: float | None = None


def _max_inflight() -> int:
    if _override_max is not None:
        return max(1, int(_override_max))
    try:
        from services.api.config import settings
        return max(1, int(getattr(settings, "admission_max_inflight", _DEFAULT_MAX_INFLIGHT)))
    except Exception:  # noqa: BLE001 - config read error → safe default (never crash a turn)
        return _DEFAULT_MAX_INFLIGHT


def _wait_s() -> float:
    if _override_wait_s is not None:
        return max(0.0, float(_override_wait_s))
    try:
        from services.api.config import settings
        return max(0.0, float(getattr(settings, "admission_queue_wait_s", _DEFAULT_WAIT_S)))
    except Exception:  # noqa: BLE001 - config read error → safe default
        return _DEFAULT_WAIT_S


# ── Typed rejection + slot handle ────────────────────────────────────────────


class TurnRejected(Exception):
    """A turn could not be admitted within the bounded wait (the queue is full).

    The surface MUST translate this into a polite "busy" SSE frame (see
    :func:`busy_event`) — never a 503. Carries ``surface`` and the ``waited_s`` it
    spent queued, for logging.
    """

    def __init__(self, surface: str, waited_s: float) -> None:
        self.surface = surface
        self.waited_s = waited_s
        super().__init__(
            f"admission rejected for surface={surface!r}: no slot after {waited_s:.2f}s "
            f"(limit {_max_inflight()} inflight turns)"
        )


class AdmissionSlot:
    """A held admission slot. Release it exactly once — ``release()`` is idempotent
    and may be called from any thread (the underlying primitive is freed on the
    loop it was acquired on). Usable as a plain context manager too.
    """

    __slots__ = ("_releaser", "_released", "surface")

    def __init__(self, surface: str, releaser: Callable[[], None]) -> None:
        self.surface = surface
        self._releaser = releaser
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._releaser()

    def __enter__(self) -> "AdmissionSlot":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.release()


def busy_event(reply: str, *, turn_id: str = "", **extra: Any) -> dict[str, Any]:
    """Build the terminal "busy" frame payload for a rejected turn (spec R-13).

    Generic by design: the SURFACE passes its own copy (e.g.
    ``kb_persona.GUARD_BUSY_REPLY``) — this module owns only the frame *shape*
    (``done`` event, verdict ``abstained``, tier ``busy``) and fills just the keys
    a rejected turn can honestly know: nothing ran, so there is no scope, no
    citation, no persisted message.

    Extra keys (e.g. ``conversation_id``) ride through for a surface that wants
    them. Everything else belongs to the surface's own ``done`` contract, which
    projects this payload with that contract's ZERO VALUES — a collection that ran
    nothing is ``[]``, not ``null`` (``routes_kb_chat.done_payload`` /
    ``_kb_chat_contract.DONE_DEFAULTS``; the earlier ``None`` fill contradicted the
    FE's non-null ``KbDone`` fields, TD-0347).
    """
    data: dict[str, Any] = {
        "reply": reply,
        "verdict": BUSY_VERDICT,
        "tier": BUSY_TIER,
        "turn_id": turn_id or None,
    }
    data.update(extra)
    return {"event": "done", "data": data}


# ── gauge/counter bookkeeping (thread-safe) ──────────────────────────────────


def _inc_inflight() -> None:
    global _inflight
    with _inflight_lock:
        _inflight += 1
    ADMISSION_INFLIGHT.inc()


def _dec_inflight() -> None:
    global _inflight
    with _inflight_lock:
        _inflight -= 1
    ADMISSION_INFLIGHT.dec()


def _inc_queue() -> None:
    global _queue_depth
    with _queue_lock:
        _queue_depth += 1
    ADMISSION_QUEUE_DEPTH.inc()


def _dec_queue() -> None:
    global _queue_depth
    with _queue_lock:
        _queue_depth -= 1
    ADMISSION_QUEUE_DEPTH.dec()


# ── async path (primary) ─────────────────────────────────────────────────────


def _get_async_sema() -> tuple[asyncio.Semaphore, asyncio.AbstractEventLoop]:
    """The process-wide :class:`asyncio.Semaphore`, bound to the running loop.

    Rebuilt if the running loop changed: production has exactly one loop forever
    (one uvicorn worker/pod), but a test harness creates a fresh loop per case, and
    a Semaphore's internal waiter futures are tied to the loop they were awaited
    on. Must be called from within a running loop.
    """
    global _sema, _sema_loop
    running = asyncio.get_running_loop()
    with _state_lock:
        if _sema is None or _sema_loop is not running:
            _sema = asyncio.Semaphore(_max_inflight())
            _sema_loop = running
            ADMISSION_LIMIT.set(_max_inflight())
        return _sema, running


async def acquire_admission(surface: str) -> AdmissionSlot:
    """Admit one turn, or raise :class:`TurnRejected` if no slot frees within the
    bounded wait. Pure ``asyncio`` — waiting yields the loop (``/healthz`` stays
    responsive). The returned slot MUST be released when the turn's stream ends.
    """
    sema, loop = _get_async_sema()
    wait_s = _wait_s()
    start = time.monotonic()
    _inc_queue()
    try:
        if wait_s <= 0:
            if sema.locked():
                raise TimeoutError
            await sema.acquire()
        else:
            await asyncio.wait_for(sema.acquire(), wait_s)
    except (TimeoutError, asyncio.TimeoutError):
        waited = time.monotonic() - start
        ADMISSION_WAIT_SECONDS.observe(waited)
        ADMISSION_REJECTED.labels(surface=surface).inc()
        logger.info("admission: rejected surface=%s after %.2fs (queue full)", surface, waited)
        raise TurnRejected(surface, waited) from None
    finally:
        _dec_queue()

    ADMISSION_WAIT_SECONDS.observe(time.monotonic() - start)
    _inc_inflight()

    def _release() -> None:
        _dec_inflight()
        # Free the semaphore ON ITS LOOP (asyncio.Semaphore is not thread-safe). A
        # same-loop release is direct; a release from another thread (sync bridge)
        # is scheduled onto the loop.
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if here is loop:
            sema.release()
        else:
            try:
                loop.call_soon_threadsafe(sema.release)
            except RuntimeError:  # loop already closed (teardown) → nothing holds it
                pass

    return AdmissionSlot(surface, _release)


@asynccontextmanager
async def admit_turn(surface: str) -> AsyncIterator[AdmissionSlot]:
    """Async context manager wrapping :func:`acquire_admission` — holds a slot for
    the ``async with`` block. Raises :class:`TurnRejected` on entry when the queue
    is full. The primary entry point Stage 2 wires into ``/kb/chat``.
    """
    slot = await acquire_admission(surface)
    try:
        yield slot
    finally:
        slot.release()


# ── sync variant (for a caller that admits from inside a worker thread) ───────


def _acquire_sync_standalone(surface: str) -> AdmissionSlot:
    """No running event loop → bound by a standalone threading semaphore. Safe
    because without a loop there are no async admits to race this counter."""
    global _thread_sema
    with _state_lock:
        if _thread_sema is None:
            _thread_sema = threading.BoundedSemaphore(_max_inflight())
        sema = _thread_sema
    wait_s = _wait_s()
    start = time.monotonic()
    _inc_queue()
    try:
        ok = sema.acquire(timeout=wait_s) if wait_s > 0 else sema.acquire(blocking=False)
    finally:
        _dec_queue()
    waited = time.monotonic() - start
    ADMISSION_WAIT_SECONDS.observe(waited)
    if not ok:
        ADMISSION_REJECTED.labels(surface=surface).inc()
        logger.info("admission: rejected surface=%s after %.2fs (queue full, sync)", surface, waited)
        raise TurnRejected(surface, waited)
    _inc_inflight()

    def _release() -> None:
        _dec_inflight()
        sema.release()

    return AdmissionSlot(surface, _release)


def acquire_admission_sync(surface: str) -> AdmissionSlot:
    """Admit one turn from a synchronous caller. When the API event loop is running
    this bridges to the SAME process-wide semaphore (one source of truth); with no
    loop it uses a standalone threading semaphore. Raises :class:`TurnRejected`.
    """
    with _state_lock:
        loop = _sema_loop
    if loop is not None and loop.is_running():
        fut = asyncio.run_coroutine_threadsafe(acquire_admission(surface), loop)
        try:
            # The coroutine enforces the real bounded wait and raises TurnRejected
            # itself; this outer timeout is only a safety net for a wedged loop.
            return fut.result(timeout=_wait_s() + _SYNC_GRACE_S)
        except concurrent.futures.TimeoutError:
            fut.cancel()
            ADMISSION_REJECTED.labels(surface=surface).inc()
            raise TurnRejected(surface, _wait_s()) from None
    return _acquire_sync_standalone(surface)


@contextmanager
def admit_turn_sync(surface: str) -> Iterator[AdmissionSlot]:
    """Sync context manager wrapping :func:`acquire_admission_sync`."""
    slot = acquire_admission_sync(surface)
    try:
        yield slot
    finally:
        slot.release()


# ── introspection + test seam ────────────────────────────────────────────────


def current_inflight() -> int:
    """Admitted turns currently holding a slot — introspection for tests / diag."""
    with _inflight_lock:
        return _inflight


def current_queue_depth() -> int:
    """Turns currently waiting for a slot — introspection for tests / diag."""
    with _queue_lock:
        return _queue_depth


def max_inflight() -> int:
    """The configured admission limit (turns). Exposed for the capacity model."""
    return _max_inflight()


def queue_wait_s() -> float:
    """The configured bounded wait before a turn is rejected."""
    return _wait_s()


def reset(*, max_inflight: int | None = None, wait_s: float | None = None) -> None:
    """TEST SEAM — drop the process-wide primitives (rebuilt lazily on next
    acquire, binding to the then-running loop / configured size) and zero the
    counters. Called with NO args in teardown to restore Settings-driven behaviour.
    Production never calls this.
    """
    global _sema, _sema_loop, _thread_sema, _inflight, _queue_depth
    global _override_max, _override_wait_s
    _override_max = max_inflight
    _override_wait_s = wait_s
    with _state_lock:
        _sema = None
        _sema_loop = None
        _thread_sema = None
        ADMISSION_LIMIT.set(_max_inflight())
    with _inflight_lock:
        _inflight = 0
    with _queue_lock:
        _queue_depth = 0
    ADMISSION_INFLIGHT.set(0)
    ADMISSION_QUEUE_DEPTH.set(0)


__all__ = [
    "TurnRejected", "AdmissionSlot",
    "acquire_admission", "admit_turn",
    "acquire_admission_sync", "admit_turn_sync",
    "busy_event", "BUSY_VERDICT", "BUSY_TIER",
    "current_inflight", "current_queue_depth", "max_inflight", "queue_wait_s", "reset",
    "ADMISSION_INFLIGHT", "ADMISSION_QUEUE_DEPTH", "ADMISSION_WAIT_SECONDS",
    "ADMISSION_REJECTED", "ADMISSION_LIMIT",
]
