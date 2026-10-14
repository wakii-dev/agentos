"""Process-wide bounded concurrency for blocking LLM calls (TD-0313).

Root cause this closes (golden full guard v6, 2026-10-11): under a slow self-hosted
model + concurrent load, every KB turn now fans out to 1–3 blocking LLM calls
(input guard + composed answer + output guard). Each call is SYNC (anthropic/httpx
+ ``time.sleep`` retry) and dispatched to a worker thread (``asyncio.to_thread`` /
``run_in_threadpool``). Unbounded, they saturate the request threadpool and contend
the GIL/CPU with the SINGLE uvicorn event loop, so even the ``async`` ``/health``
liveness probe could not be served within its timeout → the kubelet SIGKILLed the
pod (exit 137) → a 503 storm.

The fix is a HARNESS-level bound (Orchestration tier), not a per-feature tweak: a
single :class:`threading.BoundedSemaphore` caps how many blocking LLM calls run at
once per process. Excess callers wait up to ``settings.llm_concurrency_wait_s`` and
then fail as :class:`LLMUnavailableError` — the SAME error an outage / open breaker
already raises, so every call site degrades/fail-closes EXACTLY as it does today
(guard → fail-closed ``block`` R-11; KB answer → ``LLM_UNAVAILABLE`` refusal).
Applied once in the gateway (``LLMService.complete`` + the streaming path), so it
covers every feature — the guard included — without touching per-feature code.

Mirrors the module shape of :mod:`llm_breaker` (process-global state behind a lock,
re-exported helpers). Metrics are defined HERE (TD-0313 asks for it + keeps
``metrics.py`` untouched).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import Counter, Gauge, Histogram

from .llm_errors import LLMUnavailableError

# ── Metrics (defined in THIS module per TD-0313) ─────────────────────────────
#: Label cardinality is bounded by construction: ``feature`` ∈ the fixed set of
#: LLM call sites (kb_answer | guard.input | guard.output | explain | …). Never a
#: tenant id or free text.
LLM_INFLIGHT = Gauge(
    "agentops_llm_inflight_calls",
    "Blocking LLM calls currently holding a concurrency slot (per process)",
)
LLM_CONCURRENCY_REJECTED = Counter(
    "agentops_llm_concurrency_rejected_total",
    "Blocking LLM calls rejected after waiting for a concurrency slot (fail as unavailable)",
    ["feature"],
)
LLM_CONCURRENCY_LIMIT = Gauge(
    "agentops_llm_concurrency_limit",
    "Configured max simultaneous blocking LLM calls (per process)",
)
#: How long a call waited for a slot — observed on EVERY attempt (success AND
#: rejection), so the SLO dashboard shows the inner bound's queueing delay. This is
#: the LLM-CALL wait; the admission controller observes the TURN wait separately
#: (``agentops_admission_wait_seconds``). TD-0313 asked for this observability.
LLM_CONCURRENCY_WAIT_SECONDS = Histogram(
    "agentops_llm_concurrency_wait_seconds",
    "Time a blocking LLM call waited for a concurrency slot (per feature)",
    ["feature"],
    buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0),
)

# ── Capacity math — the two-layer bound (enterprise-scale-25k R-13) ──────────
# This semaphore is the INNER bound: ``settings.llm_max_concurrency`` (default 8)
# caps concurrent blocking LLM *calls* per process; a slot is held only for the
# few seconds of ONE guard / compose / output-guard call.
#
# The OUTER bound lives in ``services/api/admission.py``:
# ``settings.admission_max_inflight`` (default 64) caps concurrent *turns*, each
# holding its slot for the WHOLE SSE stream. ``admission_max_inflight ≥
# llm_max_concurrency`` by design (64 ≥ 8): a turn makes its ≤3 LLM calls
# SEQUENTIALLY, so N admitted turns demand ≤ N concurrent LLM calls, throttled
# here to ``llm_max_concurrency``. Turns beyond that simply WAIT on this semaphore
# (bounded by ``llm_concurrency_wait_s``, then degrading to ``LLMUnavailableError``
# → a refusal) — they are not rejected at the door. Process LLM-call throughput ≈
# ``llm_max_concurrency`` × (1 / mean_blocking_call_s); total process throughput is
# multiplied by cache + singleflight hit-rate upstream of both bounds.

# Fail-safe defaults, used only if Settings cannot be read (import/config fault).
_DEFAULT_MAX_CONCURRENCY = 8
_DEFAULT_WAIT_S = 30.0

_lock = threading.Lock()
_sema: threading.BoundedSemaphore | None = None
_inflight_lock = threading.Lock()
_inflight = 0

# Test-only overrides. Production leaves these None → values come from Settings.
_override_max: int | None = None
_override_wait_s: float | None = None


def _max_concurrency() -> int:
    if _override_max is not None:
        return max(1, int(_override_max))
    try:
        from services.api.config import settings
        return max(1, int(getattr(settings, "llm_max_concurrency", _DEFAULT_MAX_CONCURRENCY)))
    except Exception:  # noqa: BLE001 - config read error → safe default (never crash a call)
        return _DEFAULT_MAX_CONCURRENCY


def _wait_s() -> float:
    if _override_wait_s is not None:
        return max(0.0, float(_override_wait_s))
    try:
        from services.api.config import settings
        return max(0.0, float(getattr(settings, "llm_concurrency_wait_s", _DEFAULT_WAIT_S)))
    except Exception:  # noqa: BLE001 - config read error → safe default
        return _DEFAULT_WAIT_S


def _get_sema() -> threading.BoundedSemaphore:
    """The process-wide semaphore, built lazily from Settings on first use."""
    global _sema
    with _lock:
        if _sema is None:
            size = _max_concurrency()
            _sema = threading.BoundedSemaphore(size)
            LLM_CONCURRENCY_LIMIT.set(size)
        return _sema


@contextmanager
def llm_slot(feature: str) -> Iterator[None]:
    """Hold one process-wide LLM concurrency slot for the duration of a blocking
    call. Waits up to ``settings.llm_concurrency_wait_s`` for a slot; on timeout
    raises :class:`LLMUnavailableError` (callers already degrade on it) and counts
    the rejection. The slot is released on exit — a normal return, an exception,
    or (for a streamed generator) ``GeneratorExit`` when the caller stops reading.
    """
    sema = _get_sema()
    wait_s = _wait_s()
    start = time.monotonic()
    acquired = sema.acquire(timeout=wait_s) if wait_s > 0 else sema.acquire(blocking=False)
    LLM_CONCURRENCY_WAIT_SECONDS.labels(feature=feature).observe(time.monotonic() - start)
    if not acquired:
        LLM_CONCURRENCY_REJECTED.labels(feature=feature).inc()
        raise LLMUnavailableError(
            f"LLM concurrency limit reached ({_max_concurrency()} in flight); "
            f"waited {wait_s:g}s for a slot"
        )
    global _inflight
    with _inflight_lock:
        _inflight += 1
    LLM_INFLIGHT.inc()
    try:
        yield
    finally:
        with _inflight_lock:
            _inflight -= 1
        LLM_INFLIGHT.dec()
        sema.release()


def current_inflight() -> int:
    """Slots currently held — introspection for tests / diagnostics."""
    with _inflight_lock:
        return _inflight


def reset(*, max_concurrency: int | None = None, wait_s: float | None = None) -> None:
    """TEST SEAM — rebuild the process-wide semaphore (optionally with an explicit
    size / wait) and zero the in-flight counter. Called with NO args in teardown to
    restore Settings-driven behaviour. Production never calls this.
    """
    global _sema, _inflight, _override_max, _override_wait_s
    _override_max = max_concurrency
    _override_wait_s = wait_s
    with _lock:
        size = _max_concurrency()
        _sema = threading.BoundedSemaphore(size)
        LLM_CONCURRENCY_LIMIT.set(size)
    with _inflight_lock:
        _inflight = 0
    LLM_INFLIGHT.set(0)


__all__ = [
    "llm_slot", "current_inflight", "reset",
    "LLM_INFLIGHT", "LLM_CONCURRENCY_REJECTED", "LLM_CONCURRENCY_LIMIT",
    "LLM_CONCURRENCY_WAIT_SECONDS",
]
