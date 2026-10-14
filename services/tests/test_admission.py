"""T-7 / R-13 — process-level admission control for expensive conversational turns.

Proves the OUTER backpressure bound: concurrent turns are capped at
``admission_max_inflight``; the excess waits a bounded ``admission_queue_wait_s`` in
a FIFO queue and, if still not admitted, gets a typed :class:`TurnRejected` (which a
surface renders as a polite "Em đang bận" frame — NEVER a 503). The async path never
blocks the event loop; a sync variant shares the same bound.

Mirrors the explicit-event-loop style of ``test_llm_concurrency.py`` (one fresh loop
per test via :func:`asyncio.run`) so the suite does not depend on a pytest-asyncio
mode. No DB / no model — pure concurrency primitives.
"""
from __future__ import annotations

import asyncio
import threading
import time

import pytest

from services.api import admission


@pytest.fixture(autouse=True)
def _isolate_admission():
    """Reset the process-wide admission primitives + counters between tests."""
    admission.reset()
    yield
    admission.reset()


def _run(coro):
    """Run one coroutine on a fresh event loop (the whole test lives on it)."""
    return asyncio.run(coro)


def _rejected(surface: str) -> float:
    return admission.ADMISSION_REJECTED.labels(surface=surface)._value.get()


# ── capacity: N held, k queued, beyond-wait rejected ─────────────────────────


def test_admits_up_to_limit_then_queues_the_excess():
    """With limit N, N turns are admitted immediately and the next k WAIT (queue
    depth = k) until a holder frees a slot — then they are admitted, never rejected
    (they fit within the bounded wait)."""

    async def main():
        admission.reset(max_inflight=2, wait_s=5.0)
        held = [await admission.acquire_admission("kb_chat") for _ in range(2)]
        assert admission.current_inflight() == 2
        assert admission.current_queue_depth() == 0

        w1 = asyncio.create_task(admission.acquire_admission("kb_chat"))
        w2 = asyncio.create_task(admission.acquire_admission("kb_chat"))
        await asyncio.sleep(0.05)  # let both reach the semaphore wait
        assert admission.current_queue_depth() == 2, "the 2 excess turns must be queued"
        assert admission.current_inflight() == 2, "no over-admission past the limit"

        held[0].release()
        held[1].release()
        s1 = await asyncio.wait_for(w1, timeout=2)
        s2 = await asyncio.wait_for(w2, timeout=2)
        assert admission.current_inflight() == 2
        assert admission.current_queue_depth() == 0
        s1.release()
        s2.release()
        assert admission.current_inflight() == 0

    _run(main())


def test_beyond_bounded_wait_is_rejected_not_blocked():
    """A turn that cannot get a slot within ``wait_s`` raises TurnRejected (→ busy),
    increments the per-surface rejection counter, and does NOT consume a slot."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.1)
        holder = await admission.acquire_admission("kb_chat")
        before = _rejected("kb_chat")

        t0 = time.perf_counter()
        with pytest.raises(admission.TurnRejected) as ei:
            await admission.acquire_admission("kb_chat")
        waited = time.perf_counter() - t0

        assert 0.1 <= waited < 2.0, f"should wait ~wait_s then reject, waited {waited:.3f}s"
        assert ei.value.surface == "kb_chat"
        assert ei.value.waited_s >= 0.1
        assert _rejected("kb_chat") == before + 1
        assert admission.current_inflight() == 1, "a rejected turn must not take a slot"
        assert admission.current_queue_depth() == 0, "queue drains on rejection"
        holder.release()
        assert admission.current_inflight() == 0

    _run(main())


def test_rejection_counter_is_per_surface():
    """The rejection counter is labelled by surface (bounded cardinality) so a noisy
    surface is attributable without leaking tenant ids."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.05)
        holder = await admission.acquire_admission("kb_chat")
        kb_before = _rejected("kb_chat")
        teams_before = _rejected("teams_chat")

        with pytest.raises(admission.TurnRejected):
            await admission.acquire_admission("teams_chat")

        assert _rejected("teams_chat") == teams_before + 1
        assert _rejected("kb_chat") == kb_before, "the other surface is untouched"
        holder.release()

    _run(main())


# ── FIFO-ish fairness ────────────────────────────────────────────────────────


def test_fifo_fairness_admits_in_arrival_order():
    """Queued turns are admitted in the order they started waiting (asyncio.Semaphore
    wakes waiters FIFO) — no starvation, no barging."""

    async def main():
        admission.reset(max_inflight=1, wait_s=5.0)
        order: list[int] = []
        holder = await admission.acquire_admission("kb_chat")  # occupy the only slot

        async def waiter(i: int):
            slot = await admission.acquire_admission("kb_chat")
            order.append(i)
            await asyncio.sleep(0.01)  # hold briefly so the next waiter is next in line
            slot.release()

        tasks = []
        for i in range(5):
            tasks.append(asyncio.create_task(waiter(i)))
            await asyncio.sleep(0.01)  # stagger → deterministic enqueue order
        assert admission.current_queue_depth() == 5

        holder.release()  # start the cascade
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
        assert order == [0, 1, 2, 3, 4], f"admitted out of order: {order}"

    _run(main())


# ── the whole point: the event loop is never blocked while turns queue ───────


def test_event_loop_stays_live_while_turns_are_queued_and_rejected():
    """A background 'health ticker' keeps ticking while several turns sit in the
    bounded wait and then reject — proving admission waiting is pure asyncio (it
    yields the loop), so /healthz is never starved (R-13: event loop không đói)."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.4)
        holder = await admission.acquire_admission("kb_chat")

        ticks = 0
        stop = False

        async def ticker():
            nonlocal ticks
            while not stop:
                ticks += 1
                await asyncio.sleep(0.01)

        tk = asyncio.create_task(ticker())
        waiters = [asyncio.create_task(admission.acquire_admission("kb_chat")) for _ in range(3)]
        results = await asyncio.wait_for(asyncio.gather(*waiters, return_exceptions=True), timeout=3)
        assert all(isinstance(r, admission.TurnRejected) for r in results), results

        stop = True
        await tk
        # ~0.4s / 0.01s ≈ 40 ideal ticks; a generous floor proves the loop ran
        # continuously instead of being blocked by the queued acquires.
        assert ticks >= 20, f"event loop was starved while turns queued: only {ticks} ticks"
        holder.release()

    _run(main())


# ── slot lifecycle ───────────────────────────────────────────────────────────


def test_slot_release_is_idempotent_and_frees_capacity():
    """Releasing a slot twice is a no-op the second time (no double-decrement), and
    a freed slot is immediately reusable."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.1)
        s = await admission.acquire_admission("kb_chat")
        assert admission.current_inflight() == 1
        s.release()
        assert admission.current_inflight() == 0
        s.release()  # idempotent
        assert admission.current_inflight() == 0

        s2 = await admission.acquire_admission("kb_chat")  # capacity returned
        assert admission.current_inflight() == 1
        s2.release()

    _run(main())


def test_async_context_manager_holds_then_frees():
    """``async with admit_turn`` holds a slot for the block and frees it on exit."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.1)
        async with admission.admit_turn("kb_chat") as slot:
            assert isinstance(slot, admission.AdmissionSlot)
            assert admission.current_inflight() == 1
        assert admission.current_inflight() == 0

    _run(main())


def test_zero_wait_rejects_immediately_when_full():
    """``wait_s == 0`` → a full queue rejects without waiting (fast fail)."""

    async def main():
        admission.reset(max_inflight=1, wait_s=0.0)
        holder = await admission.acquire_admission("kb_chat")
        t0 = time.perf_counter()
        with pytest.raises(admission.TurnRejected):
            await admission.acquire_admission("kb_chat")
        assert time.perf_counter() - t0 < 0.1, "wait_s=0 must not block"
        holder.release()
        # a free slot is still grantable with wait_s=0
        s = await admission.acquire_admission("kb_chat")
        s.release()

    _run(main())


# ── busy frame (surface owns the copy; this module owns the shape) ───────────


def test_busy_event_shape_matches_the_contract():
    """The busy frame is a terminal ``done`` event, verdict ``abstained`` (the
    canonical constant), tier ``busy``, carrying the surface's own copy verbatim."""
    from services.runtime.ai.kb_answer_frames import VERDICT_ABSTAINED

    ev = admission.busy_event("Em đang bận xíu, anh chị thử lại sau một chút nha 🥲",
                              turn_id="kbt_abc")
    assert ev["event"] == "done"
    data = ev["data"]
    assert data["reply"].startswith("Em đang bận")
    assert data["verdict"] == "abstained" == VERDICT_ABSTAINED
    assert data["tier"] == "busy"
    assert data["turn_id"] == "kbt_abc"


def test_busy_event_uses_the_surface_persona_copy():
    """Stage-2 wiring passes ``kb_persona.GUARD_BUSY_REPLY`` — the generic controller
    does not hardcode KB copy (spec: câu chữ là thuộc tính của bề mặt)."""
    from services.runtime.ai import kb_persona

    ev = admission.busy_event(kb_persona.GUARD_BUSY_REPLY, turn_id="kbt_1")
    assert ev["data"]["reply"] == kb_persona.GUARD_BUSY_REPLY
    assert "{contact}" not in ev["data"]["reply"]  # no unresolved placeholder


# ── capacity math vs the inner LLM bound ─────────────────────────────────────


def test_capacity_defaults_track_settings_and_exceed_llm_bound():
    """With no overrides the limits come from Settings, and the documented invariant
    holds: admission (turns) ≥ llm_max_concurrency (LLM calls)."""
    admission.reset()  # settings-driven
    from services.api.config import settings

    assert admission.max_inflight() == settings.admission_max_inflight
    assert admission.queue_wait_s() == settings.admission_queue_wait_s
    assert admission.max_inflight() >= settings.llm_max_concurrency, (
        "admission bounds TURNS and must be ≥ the inner LLM-CALL bound by design")


# ── sync variant ─────────────────────────────────────────────────────────────


def test_sync_variant_standalone_bounds_turns_without_a_loop():
    """With no running event loop the sync variant bounds turns via a standalone
    threading semaphore: one slot held → a second sync admit rejects, and the slot
    frees on release."""
    admission.reset(max_inflight=1, wait_s=0.1)
    entered, release = threading.Event(), threading.Event()

    def _hold():
        with admission.admit_turn_sync("kb_chat"):
            entered.set()
            release.wait(5)

    holder = threading.Thread(target=_hold)
    holder.start()
    try:
        assert entered.wait(2), "holder never acquired the slot"
        assert admission.current_inflight() == 1
        with pytest.raises(admission.TurnRejected):
            admission.acquire_admission_sync("kb_chat")
    finally:
        release.set()
        holder.join(2)
    assert admission.current_inflight() == 0


def test_sync_variant_bridges_to_running_loop_as_one_shared_bound():
    """When the API event loop is running, a SYNC admit bridges to the SAME
    process-wide semaphore (single source of truth): a slot held by an ASYNC admit
    on the loop causes a sync admit from another thread to reject — not a second,
    independent cap. Releasing the async holder frees the shared slot."""
    admission.reset(max_inflight=1, wait_s=0.2)
    loop = asyncio.new_event_loop()
    th = threading.Thread(target=loop.run_forever, daemon=True)
    th.start()
    try:
        # Acquire the ONLY slot via the async path on the loop (binds the loop).
        fut = asyncio.run_coroutine_threadsafe(admission.acquire_admission("kb_chat"), loop)
        holder = fut.result(timeout=2)
        assert admission.current_inflight() == 1

        # A sync admit from THIS thread sees the loop running, bridges, and rejects
        # because the single shared slot is taken.
        t0 = time.perf_counter()
        with pytest.raises(admission.TurnRejected):
            admission.acquire_admission_sync("kb_chat")
        assert time.perf_counter() - t0 >= 0.2, "sync bridge must honour the bounded wait"

        # Free the async holder (released from this thread → scheduled onto the loop),
        # then a sync admit succeeds on the now-free shared slot.
        holder.release()
        time.sleep(0.1)  # let the loop run the scheduled semaphore release
        slot = admission.acquire_admission_sync("kb_chat")
        assert admission.current_inflight() == 1
        slot.release()
        time.sleep(0.05)
        assert admission.current_inflight() == 0
    finally:
        loop.call_soon_threadsafe(loop.stop)
        th.join(2)
        loop.close()
