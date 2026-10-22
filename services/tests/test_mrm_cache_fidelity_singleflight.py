"""MR-M — cache fidelity + PostgreSQL single-flight regressions.

These activity-side contracts run inside ``@activity.defn`` /
``WorkerRuntime.invoke``:

* A cache hit restores the full ``WorkerResult`` from the handoff-event source of
  truth and never re-executes the adapter.
* Concurrent invocations with one invocation ID serialize on PostgreSQL's
  per-invocation advisory lock. The regression seeds every FK parent that the
  production write path requires before it starts the competing invocations.

All persistence coverage in this module uses the real, isolated ``pg_store``
fixture. There is no SQLite, mock database, or file-state fallback.
"""
from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock


def _seed_workflow(store, wf_id="wf"):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_worker(store, worker_id="test_worker", skill_type="action"):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))


def _seed_run(store, run_id, wf_id="wf"):
    """Seed workflows + a run with the GIVEN run_id so worker_invocations.run_id →
    runs (SET NULL) is satisfied — the ctx uses a fixed run_id, not the random one
    create_run would mint."""
    _seed_workflow(store, wf_id)
    with store._conn() as c:
        store._exec(c, "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
                       "started_at, inputs_json, workspace) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                       "ON CONFLICT (run_id) DO NOTHING",
                    (run_id, wf_id, "1.0.0", "running", store._now(), store._json({}), "/tmp"))


def _make_spec(**overrides):
    from services.runtime.workers.registry import Worker, Capability
    defaults = {
        "worker_id": "test_worker",
        "kind": "transform",
        "capabilities": [Capability(name="transform", description="t")],
        "risk_level": "normal",
    }
    defaults.update(overrides)
    return Worker(**defaults)


def _make_ctx(**overrides):
    from services.runtime.workers.runtime import WorkerContext
    defaults = {"run_id": "run_mrm", "task_id": "task_mrm", "attempt": 1, "workspace": "/tmp"}
    defaults.update(overrides)
    return WorkerContext(**defaults)


# ── Cache fidelity ───────────────────────────────────────────────────────────

def test_cache_hit_restores_handoff_message_and_evidence_refs(pg_store):
    """A cache hit restores handoff_message + evidence_refs from handoff_events."""
    from services.runtime.workers.runtime import (
        WorkerRuntime, _compute_invocation_id,
    )
    from services.runtime.activities import REGISTRY

    calls = [0]

    async def _act(ctx, **kw):
        calls[0] += 1
        return {"data": [1, 2, 3]}

    REGISTRY["_mrm_fidelity"] = _act
    try:
        store = pg_store
        _seed_worker(store)
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = _make_ctx()
        _seed_run(store, ctx.run_id)
        inputs = {"_adapter_type": "activity", "_activity_name": "_mrm_fidelity"}

        # First invocation runs + persists the invocation row.
        r1 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r1.status == "succeeded"
        assert calls[0] == 1

        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        # Seed a handoff_events row with a message + evidence refs (the runtime's
        # async handoff write may or may not have flushed; we assert the RESTORE
        # path deterministically by writing the SoT row explicitly).
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO handoff_events "
                "(invocation_id, from_worker_id, to_worker_id, to_capability, message, "
                "output_refs, status, created_at, tenant_id) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (inv_id, "test_worker", None, None, "handed off to reviewer",
                 json.dumps(["s3://evidence/a.csv", "s3://evidence/b.csv"]),
                 "succeeded", store._now(), None),
            )

        # Second invocation → cache hit. Adapter NOT re-run; handoff fields restored.
        r2 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r2.status == "succeeded"
        assert calls[0] == 1  # adapter not re-executed
        assert r2.output == {"data": [1, 2, 3]}
        assert r2.handoff_message == "handed off to reviewer"
        assert r2.evidence_refs == ["s3://evidence/a.csv", "s3://evidence/b.csv"]
    finally:
        REGISTRY.pop("_mrm_fidelity", None)


def test_cache_hit_no_handoff_row_falls_back_to_empty(pg_store):
    """No handoff_events row → evidence_refs=[] / handoff_message=None (today's
    behaviour); the cache hit still returns the real output and never re-runs."""
    from services.runtime.workers.runtime import WorkerRuntime
    from services.runtime.activities import REGISTRY

    calls = [0]

    async def _act(ctx, **kw):
        calls[0] += 1
        return {"v": 1}

    REGISTRY["_mrm_norow"] = _act
    try:
        store = pg_store
        _seed_worker(store)
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = _make_ctx(run_id="run_norow", task_id="task_norow")
        _seed_run(store, ctx.run_id)
        inputs = {"_adapter_type": "activity", "_activity_name": "_mrm_norow"}

        r1 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert r1.status == "succeeded"

        # Wipe any async-written handoff row so the fallback path is exercised.
        from services.runtime.workers.runtime import _compute_invocation_id
        inv_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
        with store._conn() as c:
            store._exec(c, "DELETE FROM handoff_events WHERE invocation_id=?", (inv_id,))

        r2 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert calls[0] == 1
        assert r2.output == {"v": 1}
        assert r2.handoff_message is None
        assert r2.evidence_refs == []
    finally:
        REGISTRY.pop("_mrm_norow", None)


def test_decode_output_refs_dialect_defensive():
    """output_refs accepts legacy JSON TEXT or native PostgreSQL JSONB lists."""
    from services.runtime.workers.runtime import _decode_output_refs
    assert _decode_output_refs(json.dumps(["a", "b"])) == ["a", "b"]   # TEXT
    assert _decode_output_refs(["a", "b"]) == ["a", "b"]               # JSONB list
    assert _decode_output_refs(None) == []
    assert _decode_output_refs("not json") == []
    assert _decode_output_refs(123) == []
    assert _decode_output_refs(json.dumps({"k": "v"})) == []           # not a list


# ── Single-flight ─────────────────────────────────────────────────────────────

def test_singleflight_repeat_uses_postgres_cache(pg_store):
    """A repeated invocation executes once and reuses the PostgreSQL cache."""
    from services.runtime.workers.runtime import WorkerRuntime
    from services.runtime.activities import REGISTRY

    calls = [0]

    async def _act(ctx, **kw):
        calls[0] += 1
        return {"n": calls[0]}

    REGISTRY["_mrm_sf"] = _act
    try:
        store = pg_store
        _seed_worker(store)
        runtime = WorkerRuntime(store=store)
        spec = _make_spec()
        ctx = _make_ctx(run_id="run_sf", task_id="task_sf")
        _seed_run(store, ctx.run_id)
        inputs = {"_adapter_type": "activity", "_activity_name": "_mrm_sf"}

        r1 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        r2 = asyncio.run(runtime.invoke(spec, ctx, inputs))
        assert calls[0] == 1                  # second is a cache hit, not a re-run
        assert r1.output == r2.output == {"n": 1}
    finally:
        REGISTRY.pop("_mrm_sf", None)


def test_singleflight_contextmanager_yields_and_releases(pg_store):
    """Distinct PostgreSQL advisory-lock IDs can be nested and are released."""
    store = pg_store
    entered = []
    with store.invocation_singleflight("inv-a"):
        entered.append("a")
        with store.invocation_singleflight("inv-b"):
            entered.append("b")
    assert entered == ["a", "b"]


def test_singleflight_real_pg_runs_adapter_once(pg_store):
    """Two worker loops serialize on one observed PostgreSQL advisory-lock key."""
    from services.runtime.workers.runtime import WorkerRuntime
    from services.runtime.activities import REGISTRY

    calls = [0]
    state_guard = Lock()
    waiter_seen = Event()
    store = pg_store

    async def _slow(ctx, **kw):
        with state_guard:
            calls[0] += 1
            call_number = calls[0]

        # The winner holds the transaction-scoped advisory lock while its adapter
        # runs. Do not let it finish until PostgreSQL itself reports a waiter in
        # this isolated clone. A no-op, wrong-key, or prematurely released lock can
        # no longer pass merely because the loser reaches its cache re-check late.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5
        while loop.time() < deadline:
            with store._conn() as c:
                row = store._fetchone(
                    c,
                    "SELECT count(*) AS waiters FROM pg_locks "
                    "WHERE locktype = 'advisory' AND NOT granted "
                    "AND database = (SELECT oid FROM pg_database "
                    "WHERE datname = current_database())",
                )
            if int(row["waiters"]) >= 1:
                waiter_seen.set()
                break
            await asyncio.sleep(0.01)
        else:
            raise AssertionError("PostgreSQL never reported an advisory-lock waiter")
        return {"once": call_number}

    REGISTRY["_mrm_pg_sf"] = _slow
    try:
        _seed_workflow(store, "wf")
        _seed_worker(store)
        run_id = store.create_run(
            workflow_id="wf",
            workflow_version="1.0.0",
            inputs={},
            workspace="/tmp",
            initiator="u",
        )
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT workflow_id FROM runs WHERE run_id = ?",
                (run_id,),
            )
        assert row["workflow_id"] == "wf"

        spec = _make_spec()

        from services.runtime.workers.runtime import WorkerContext
        ctx = WorkerContext(run_id=run_id, task_id="pg_sf", attempt=1, workspace="/tmp")
        inputs = {"_adapter_type": "activity", "_activity_name": "_mrm_pg_sf"}

        start = Barrier(2)

        def _worker_invoke():
            # Temporal duplicates execute on independent worker threads/processes.
            # Giving each simulated worker its own runtime and event loop lets the
            # advisory-lock loser block while the winner's adapter can finish.
            start.wait(timeout=5)
            runtime = WorkerRuntime(store=store)
            return asyncio.run(runtime.invoke(spec, ctx, inputs))

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(_worker_invoke)
            second = pool.submit(_worker_invoke)
            r1, r2 = first.result(timeout=10), second.result(timeout=10)

        assert waiter_seen.is_set(), "the regression must observe real lock contention"
        assert r1.status == r2.status == "succeeded"
        assert calls[0] == 1, "adapter must run ONCE under the single-flight lock"
        assert r1.output == r2.output == {"once": 1}
    finally:
        REGISTRY.pop("_mrm_pg_sf", None)
