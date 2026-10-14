"""Package 3B — latest-start-wins, proved with REAL concurrent PostgreSQL connections.

MR394 Stage 18. Nothing here is mocked or simulated: every case runs two (or more)
live psycopg connections against the isolated per-test database, in threads, so the
row lock, the blocking behaviour and the compare-and-set are exercised as production
would exercise them.

What is proved
--------------
  * two competing starts SERIALISE on ``SELECT … FOR UPDATE`` and take distinct,
    consecutive generations — the later start owns the authority (latest-start-wins);
  * a completion from the earlier run, arriving after the later start, is rejected as
    stale and writes NOTHING;
  * an invalidation that lands mid-run clears the prior verdict and defeats the
    in-flight completion the same way;
  * the lock genuinely blocks (a waiter observes the holder's COMMITTED value, which
    is what makes the generation sequence gap-free) — plain ``FOR UPDATE``, not
    ``SKIP LOCKED``, is required for that.
"""
from __future__ import annotations

import threading
import time

import pytest

from services.api.teams_session_store import TeamsSessionStore
from services.api.teams_trial_state import StaleTrialError

TENANT = "fptshop"
OWNER = "finance.lead"

GREEN = {"overall_status": "pass", "mode": "real_end_to_end",
         "real_pass": True, "any_simulated": False, "agents": []}
ROWS_OLD = [{"agent_id": "old", "agent_name": "An Cũ", "status": "pass",
             "duration_ms": 1, "output_summary": "old"}]
ROWS_NEW = [{"agent_id": "new", "agent_name": "An Mới", "status": "pass",
             "duration_ms": 1, "output_summary": "new"}]


def _dsn() -> str:
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.fail("PG-only suite: AGENTOPS_DB_URL must be a postgresql:// DSN")
    return dsn


def _run_all(targets: list) -> list:
    """Run every callable in its own thread; re-raise the first failure.

    Each callable builds its own ``TeamsSessionStore``, and the store opens a fresh
    connection per operation, so the threads hold genuinely separate PostgreSQL
    sessions — the only way a row lock can be observed at all.
    """
    results: list = [None] * len(targets)
    errors: list = [None] * len(targets)

    def _wrap(index: int, fn) -> None:
        try:
            results[index] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised on the main thread below
            errors[index] = exc

    threads = [threading.Thread(target=_wrap, args=(i, fn)) for i, fn in enumerate(targets)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    for thread in threads:
        assert not thread.is_alive(), "a concurrent transaction never finished (deadlock?)"
    for error in errors:
        if error is not None:
            raise error
    return results


def _contended_starts(dsn: str, sid: str, count: int) -> list:
    """``count`` starts that converge on a barrier before touching the row.

    Each thread pre-warms a real connection FIRST (``get``), so TCP/auth latency is
    paid before the barrier and the actual ``begin_trial`` calls overlap as tightly as
    the driver allows.
    """
    barrier = threading.Barrier(count)

    def _start():
        store = TeamsSessionStore(dsn)
        store.get(sid)  # pay the connect cost before synchronising
        barrier.wait(timeout=20)
        return store.begin_trial(sid, TENANT)

    return _run_all([_start] * count)


class TestCompetingStarts:
    def test_two_concurrent_starts_take_distinct_consecutive_generations(self):
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")

        tokens = _contended_starts(dsn, sid, 2)
        generations = sorted(t.generation for t in tokens)
        assert generations == [1, 2], (
            f"the starts did not serialise on the row lock: {generations}"
        )
        assert tokens[0].run_id != tokens[1].run_id
        winner = max(tokens, key=lambda t: t.generation)
        assert seed.get(sid)["active_trial_run_id"] == winner.run_id, "latest start must win"

    def test_eight_concurrent_starts_produce_a_gap_free_sequence(self):
        """Consistency under contention: N starts yield exactly 1..N with no duplicate
        and no gap, and N distinct run ids.

        This is an outcome invariant, not by itself a proof that the lock is
        load-bearing — thread scheduling decides how much the calls actually overlap.
        The deterministic proof that ``FOR UPDATE`` is required is
        :meth:`test_a_waiter_blocks_until_the_holder_commits` below, which fails if the
        lock is removed.
        """
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")

        tokens = _contended_starts(dsn, sid, 8)
        assert sorted(t.generation for t in tokens) == list(range(1, 9))
        assert len({t.run_id for t in tokens}) == 8
        assert seed.get(sid)["trial_generation"] == 8

    def test_a_waiter_blocks_until_the_holder_commits(self):
        """The lock is real AND load-bearing.

        While one transaction holds the row a second start cannot proceed; when it does,
        it sees the holder's COMMITTED generation and builds on it. Remove ``FOR UPDATE``
        from ``locked_session`` and this fails: the waiter reads the pre-commit row,
        computes a generation from stale state and clobbers the holder's write.
        """
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")
        holder_committed = threading.Event()
        holder_entered = threading.Event()

        def _holder():
            store = TeamsSessionStore(dsn)
            with store.locked_session(sid, TENANT) as locked:
                holder_entered.set()
                locked.merge({"trial_generation": 41, "active_trial_run_id": "trun_holder"})
                time.sleep(1.0)
            holder_committed.set()

        def _waiter():
            assert holder_entered.wait(timeout=10)
            time.sleep(0.1)  # ensure the waiter really queues behind the holder
            token = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
            return token, holder_committed.is_set()

        _, (token, saw_commit) = _run_all([_holder, _waiter])
        assert saw_commit, "the waiter was not blocked by the row lock"
        assert token.generation == 42, (
            "the waiter did not re-read the holder's committed generation"
        )
        assert seed.get(sid)["trial_generation"] == 42, "the holder's write was clobbered"


class TestStaleCompletionWritesNothing:
    def test_an_older_completion_after_a_newer_start_is_refused(self):
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")

        older = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
        newer = TeamsSessionStore(dsn).begin_trial(sid, TENANT)

        # The newer run finishes first and legitimately writes its verdict…
        TeamsSessionStore(dsn).complete_trial(
            sid, TENANT, generation=newer.generation, run_id=newer.run_id,
            summary=GREEN, mode_key="mode_b", results=ROWS_NEW,
        )
        after_newer = seed.get(sid)

        # …then the older, superseded run tries to write its own.
        with pytest.raises(StaleTrialError):
            TeamsSessionStore(dsn).complete_trial(
                sid, TENANT, generation=older.generation, run_id=older.run_id,
                summary={**GREEN, "overall_status": "fail", "real_pass": False},
                mode_key="mode_b", results=ROWS_OLD,
            )
        assert seed.get(sid) == after_newer, "the stale completion wrote authority"

    def test_a_completion_racing_a_concurrent_start_loses(self):
        """Truly concurrent, not sequenced: whichever start wins the lock owns the
        authority, and the run that started earlier cannot persist a verdict."""
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")
        older = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
        start_done = threading.Event()

        def _newer_start():
            token = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
            start_done.set()
            return token

        def _older_completion():
            assert start_done.wait(timeout=10)
            with pytest.raises(StaleTrialError):
                TeamsSessionStore(dsn).complete_trial(
                    sid, TENANT, generation=older.generation, run_id=older.run_id,
                    summary=GREEN, mode_key="mode_b", results=ROWS_OLD,
                )
            return "refused"

        newer, verdict = _run_all([_newer_start, _older_completion])
        assert verdict == "refused"
        blob = seed.get(sid)
        assert "trial_status" not in blob, "a superseded run persisted a verdict"
        assert blob["active_trial_run_id"] == newer.run_id


class TestInvalidationClearsPriorVerdict:
    def test_invalidation_clears_the_prior_verdict_and_defeats_the_run(self):
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")

        # A prior green verdict with real rows…
        first = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
        TeamsSessionStore(dsn).complete_trial(
            sid, TENANT, generation=first.generation, run_id=first.run_id,
            summary=GREEN, mode_key="mode_b", results=ROWS_OLD,
        )
        assert seed.get(sid)["trial_status"]["mode_b"]["real_pass"] is True

        # …a second run starts, then the user edits a spec (invalidation)…
        second = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
        TeamsSessionStore(dsn).update(sid, expect_tenant=TENANT, trial_status={})

        cleared = seed.get(sid)
        assert cleared["trial_status"] == {}, "the prior verdict survived invalidation"
        assert cleared["trial_results"] == []
        assert cleared["active_trial_run_id"] is None
        assert cleared["trial_generation"] == 3

        # …so the in-flight run may not resurrect it.
        with pytest.raises(StaleTrialError):
            TeamsSessionStore(dsn).complete_trial(
                sid, TENANT, generation=second.generation, run_id=second.run_id,
                summary=GREEN, mode_key="mode_b", results=ROWS_OLD,
            )
        assert seed.get(sid) == cleared

    def test_a_concurrent_invalidation_beats_an_in_flight_completion(self):
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")
        token = TeamsSessionStore(dsn).begin_trial(sid, TENANT)
        invalidated = threading.Event()

        def _invalidate():
            generation = TeamsSessionStore(dsn).invalidate_trial(
                sid, TENANT, current_graph={"nodes": ["edited"]}
            )
            invalidated.set()
            return generation

        def _complete():
            assert invalidated.wait(timeout=10)
            with pytest.raises(StaleTrialError):
                TeamsSessionStore(dsn).complete_trial(
                    sid, TENANT, generation=token.generation, run_id=token.run_id,
                    summary=GREEN, mode_key="mode_b", results=ROWS_OLD,
                )
            return "refused"

        generation, verdict = _run_all([_invalidate, _complete])
        assert (generation, verdict) == (2, "refused")
        blob = seed.get(sid)
        assert blob["current_graph"] == {"nodes": ["edited"]}
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []

    def test_two_concurrent_invalidations_cannot_duplicate_a_generation(self):
        """The TENANTLESS lock path (``update`` without ``expect_tenant`` — how ≈35
        existing wizard-reset call sites reach the store) must serialise too. Without the
        row lock both resets would read the same generation and write the same N+1,
        leaving two different revisions indistinguishable.
        """
        dsn = _dsn()
        seed = TeamsSessionStore(dsn)
        sid = seed.create_session(TENANT, owner=OWNER, name="n")
        barrier = threading.Barrier(2)

        def _reset():
            store = TeamsSessionStore(dsn)
            store.get(sid)  # pay the connect cost before synchronising
            barrier.wait(timeout=20)
            return store.invalidate_trial(sid)  # no tenant → lock on id alone

        generations = _run_all([_reset, _reset])
        assert sorted(generations) == [1, 2], (
            f"the tenantless resets did not serialise on the row lock: {generations}"
        )
        assert seed.get(sid)["trial_generation"] == 2
