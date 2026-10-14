"""TD-0313 — process-wide bounded concurrency for blocking LLM calls.

Proves the harness-level fix: a single semaphore caps simultaneous blocking LLM
calls per process; excess callers wait a bounded time then fail as the EXISTING
``LLMUnavailableError`` (so callers degrade/fail-closed unchanged), and the async
``/health`` liveness probe stays responsive while N slow calls hold the pool.

No real API calls — a fake slow client holds the slot; threads + asyncio model the
request threadpool + the single event loop.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai import LLMService, LLMUnavailableError
from services.runtime.ai import llm_concurrency
from services.runtime.ai.llm_service import _breaker_lock, _breakers


@pytest.fixture(autouse=True)
def _isolate_concurrency():
    """Reset the process-wide semaphore + breaker between tests (global state)."""
    with _breaker_lock:
        _breakers.clear()
    llm_concurrency.reset()
    yield
    llm_concurrency.reset()
    with _breaker_lock:
        _breakers.clear()


def _fake_response(text: str = "ok"):
    return SimpleNamespace(
        content=[SimpleNamespace(text=text)],
        model="claude-haiku-4-5-20251001",
        usage=SimpleNamespace(
            input_tokens=10, output_tokens=5,
            cache_read_input_tokens=0, cache_creation_input_tokens=0,
        ),
    )


def _blocking_svc(release: threading.Event, *, entered: threading.Event | None = None) -> LLMService:
    """An LLMService whose model call blocks on ``release`` — so it HOLDS a slot
    for as long as the test wants (models a slow self-hosted model)."""
    svc = LLMService(api_key="test-key")

    def _create(**_kw):
        if entered is not None:
            entered.set()
        release.wait(5)
        return _fake_response()

    client = MagicMock()
    client.messages.create = _create
    svc._client = lambda: client  # type: ignore[method-assign]
    return svc


def _rejected(feature: str) -> float:
    return llm_concurrency.LLM_CONCURRENCY_REJECTED.labels(feature=feature)._value.get()


# ── the slot itself ──────────────────────────────────────────────────────────


def test_slot_limits_concurrency_times_out_and_counts_rejection():
    """One slot held → a second acquire waits ``wait_s`` then raises
    LLMUnavailableError and increments the rejected counter."""
    llm_concurrency.reset(max_concurrency=1, wait_s=0.05)
    before = _rejected("kb_answer")
    release, entered = threading.Event(), threading.Event()

    def _hold():
        with llm_concurrency.llm_slot("kb_answer"):
            entered.set()
            release.wait(5)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert entered.wait(2), "holder never acquired the slot"
        assert llm_concurrency.current_inflight() == 1

        t0 = time.perf_counter()
        with pytest.raises(LLMUnavailableError):
            with llm_concurrency.llm_slot("kb_answer"):
                pass
        waited = time.perf_counter() - t0
        assert 0.05 <= waited < 2.0, f"should wait ~wait_s then fail, waited {waited:.3f}s"
        assert _rejected("kb_answer") == before + 1
    finally:
        release.set()
        holder.join(2)
    assert llm_concurrency.current_inflight() == 0


def test_slot_releases_on_exception_and_on_success():
    """A slot is released whether the body returns or raises (no leak)."""
    llm_concurrency.reset(max_concurrency=1, wait_s=0.05)

    with pytest.raises(ValueError):
        with llm_concurrency.llm_slot("explain"):
            assert llm_concurrency.current_inflight() == 1
            raise ValueError("boom")
    assert llm_concurrency.current_inflight() == 0

    with llm_concurrency.llm_slot("explain"):  # free again
        assert llm_concurrency.current_inflight() == 1
    assert llm_concurrency.current_inflight() == 0


# ── the gateway paths (complete + stream) ─────────────────────────────────────


def test_complete_rejects_when_pool_full():
    """``LLMService.complete`` fails as LLMUnavailableError when the pool is full —
    the SAME error type the guard already treats as fail-closed and kb_answer maps
    to ``LLM_UNAVAILABLE`` (so no caller contract changes)."""
    llm_concurrency.reset(max_concurrency=1, wait_s=0.1)
    release, entered = threading.Event(), threading.Event()
    holder_svc = _blocking_svc(release, entered=entered)

    def _hold():
        holder_svc.complete(feature="explain", system_prompt="s", user_prompt="hi")

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert entered.wait(2), "holder's complete() never entered the model call"
        assert llm_concurrency.current_inflight() == 1
        with pytest.raises(LLMUnavailableError):
            LLMService(api_key="test-key").complete(
                feature="explain", system_prompt="s", user_prompt="hi")
    finally:
        release.set()
        holder.join(5)
    assert llm_concurrency.current_inflight() == 0


def test_stream_rejects_when_pool_full_before_first_event():
    """The streaming door holds a slot for the whole stream; a full pool raises
    LLMUnavailableError before any event is yielded (retry-before-first-token)."""
    llm_concurrency.reset(max_concurrency=1, wait_s=0.1)
    release = threading.Event()

    def _hold():
        with llm_concurrency.llm_slot("kb_answer"):  # occupy the only slot
            release.wait(5)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        # wait until the slot is actually held
        for _ in range(200):
            if llm_concurrency.current_inflight() == 1:
                break
            time.sleep(0.01)
        assert llm_concurrency.current_inflight() == 1
        svc = LLMService(api_key="test-key")
        with pytest.raises(LLMUnavailableError):
            list(svc.complete_stream(feature="kb_answer", system_prompt="s", user_prompt="hi"))
    finally:
        release.set()
        holder.join(2)
    assert llm_concurrency.current_inflight() == 0


# ── the whole point: /health stays responsive under a saturated pool ──────────


def test_health_async_stays_responsive_while_slow_calls_hold_the_pool():
    """N slow blocking LLM calls (dispatched to worker threads, as the app does via
    ``asyncio.to_thread``) hold the bounded pool; meanwhile the async ``/health``
    coroutine — no I/O, like ``services/api/app.py`` — must still answer promptly,
    and in-flight LLM work never exceeds the configured bound."""
    bound, n = 2, 4
    llm_concurrency.reset(max_concurrency=bound, wait_s=5.0)  # queue the excess, don't reject
    release = threading.Event()

    async def health():  # mirrors app.py:/health — async def, no I/O → runs on the loop
        return {"status": "ok"}

    def _slow_llm_call():
        return _blocking_svc(release).complete(
            feature="explain", system_prompt="s", user_prompt="hi")

    async def _run():
        tasks = [asyncio.create_task(asyncio.to_thread(_slow_llm_call)) for _ in range(n)]
        try:
            # Let the pool saturate: `bound` calls run, the rest wait inside their threads.
            for _ in range(300):
                if llm_concurrency.current_inflight() >= bound:
                    break
                await asyncio.sleep(0.01)
            assert llm_concurrency.current_inflight() == bound, "pool must cap in-flight at the bound"

            # /health answers immediately though `n` slow calls are in flight/queued.
            t0 = time.perf_counter()
            got = await asyncio.wait_for(health(), timeout=1.0)
            elapsed = time.perf_counter() - t0
            assert got == {"status": "ok"}
            assert elapsed < 0.2, f"/health was starved: {elapsed:.3f}s"
            assert llm_concurrency.current_inflight() == bound  # still capped
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)

    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(max_workers=n + 2))
        loop.run_until_complete(_run())
    finally:
        loop.close()
        asyncio.set_event_loop(None)
    assert llm_concurrency.current_inflight() == 0


# ── wait observability (enterprise-scale-25k R-13: make the semaphore wait visible)

def _wait_count(feature: str) -> float:
    """Observation count on the wait histogram for ``feature`` (0 if never seen)."""
    return REGISTRY.get_sample_value(
        "agentops_llm_concurrency_wait_seconds_count", {"feature": feature}) or 0.0


def test_slot_observes_wait_on_the_histogram_on_acquire():
    """Every acquire records one observation on agentops_llm_concurrency_wait_seconds
    — so the SLO dashboard can show how long calls queue for an LLM slot (the
    observability TD-0313 left open)."""
    llm_concurrency.reset(max_concurrency=2, wait_s=1.0)
    before = _wait_count("kb_answer")
    with llm_concurrency.llm_slot("kb_answer"):
        pass
    assert _wait_count("kb_answer") == before + 1


def test_rejection_also_observes_the_wait():
    """A rejected call observes its (full) wait too — the wait distribution includes
    the callers that queued and then failed, not only the admitted ones."""
    llm_concurrency.reset(max_concurrency=1, wait_s=0.05)
    release, entered = threading.Event(), threading.Event()

    def _hold():
        with llm_concurrency.llm_slot("kb_answer"):
            entered.set()
            release.wait(5)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert entered.wait(2), "holder never acquired the slot"
        before = _wait_count("kb_answer")
        with pytest.raises(LLMUnavailableError):
            with llm_concurrency.llm_slot("kb_answer"):
                pass
        assert _wait_count("kb_answer") == before + 1
    finally:
        release.set()
        holder.join(2)
