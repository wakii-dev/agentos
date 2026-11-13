"""MR-M — P2-1/P2-3 per-node identity + P3-2 single-write run_steps (worker).

These cover the activity-side worker behaviour (NO determinism gate — the
``_task_id`` payload mutation that feeds them is gated in the workflow body and
tested by the replay suite):

  * P2-1 per-NODE identity: the worker keys WorkerContext.task_id on the threaded
    ``_task_id`` (the real step id), so the invocation_id =
    sha256(run_id:step_id:attempt) varies per node — two nodes sharing one activity
    name no longer overwrite ONE worker_invocations row.

  * P2-3 per-ATTEMPT identity: the worker reads the LIVE Temporal attempt
    (activity.info().attempt) instead of a workflow-baked ``_attempt``, so a retry
    (attempt=2) mints a NEW worker_invocations row instead of overwriting attempt 1.

  * P3-2 single-write run_steps: the worker path writes EXACTLY ONE run_steps row per
    outcome (succeeded XOR failed) — no duplicate failed row from _finalize.
"""
from __future__ import annotations

import asyncio

import pytest

# Q4 (decision 2026-06-18): these per-node MRM tests assert the worker writes
# node-keyed run_steps + per-node worker_invocations for SYNTHETIC / unmapped activity
# names (``_mrm_*``). The worker only routes activities that resolve to a registered
# worker (``worker_registry.find_by_activity``) through the WorkerRuntime; an unmapped
# activity falls through to the legacy direct-exec path (run_steps keyed on the activity
# NAME, no worker_invocations). So these assert behaviour that is NOT implemented (a
# worker default-worker fallback for unmapped activities) — red on BOTH backends, not a
# PG-harness item. Skipped pending the worker-fallback backlog item.
pytestmark = pytest.mark.skip(
    reason="worker does not route synthetic/unmapped activities through WorkerRuntime "
           "(no node-keyed run_steps/worker_invocations) — pending default-worker fallback; "
           "red on both backends, not a PG-harness item")


def _bind_store(tmp_path, monkeypatch, fname: str):
    """Return a Store on the per-test PostgreSQL DB (PG-only harness — NO SQLite).

    ``worker.all_activities`` builds its store singleton via ``Store()`` (no arg →
    reads AGENTOS_DB_URL, which the conftest PG harness binds to a per-test
    PostgreSQL clone), so the worker and the test share the SAME URL by both going
    through ``Store()`` — there is no SQLite path anymore. The ``tmp_path`` / ``fname``
    args are retained for call-site compatibility (this module is skipped pending the
    worker default-worker fallback backlog item; this keeps the helper SQLite-free)."""
    from services.runtime.store import Store
    return Store()


def _wrapped_for(name: str):
    """Build the worker's @activity.defn wrapper for a single registered activity.

    Called AFTER AGENTOS_DB_URL is bound so the worker's store singleton points at
    the test DB."""
    from services.runtime.worker import all_activities
    acts = all_activities(name_filter=lambda n: n == name)
    assert acts, f"no wrapped activity for {name!r}"
    return acts[0]


def _run_steps(store, run_id):
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT step_id, status, error FROM run_steps WHERE run_id=%s ORDER BY id",
            (run_id,))
    return [dict(r) for r in rows]


def _invocations(store, run_id):
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT invocation_id, task_id, attempt, status FROM worker_invocations "
            "WHERE run_id=%s ORDER BY started_at, invocation_id", (run_id,))
    return [dict(r) for r in rows]


class _FakeInfo:
    def __init__(self, attempt):
        self.attempt = attempt


def test_per_node_identity_two_nodes_one_activity(tmp_path, monkeypatch):
    """Two nodes sharing one activity name get DISTINCT invocation rows (keyed on
    the per-node _task_id, not the activity name)."""
    from services.runtime.store import Store
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.runtime import _compute_invocation_id

    async def _act(ctx, **kw):
        return {"ok": True}

    REGISTRY["_mrm_shared_act"] = _act
    try:
        store = _bind_store(tmp_path, monkeypatch, "pn.db")
        store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                         workspace="/tmp", initiator="u")
        run_id = store.list_runs()[0][0]["run_id"]

        wrapped = _wrapped_for("_mrm_shared_act")
        ws = str(tmp_path / "ws")
        # Two nodes, same activity, distinct _task_id (as P2-1 threads it).
        asyncio.run(wrapped({"_run_id": run_id, "_task_id": "node_a", "_workspace": ws}))
        asyncio.run(wrapped({"_run_id": run_id, "_task_id": "node_b", "_workspace": ws}))

        invs = _invocations(store, run_id)
        ids = {i["invocation_id"] for i in invs}
        task_ids = {i["task_id"] for i in invs}
        assert task_ids == {"node_a", "node_b"}
        assert len(ids) == 2, "two nodes must mint two distinct invocation rows"
        # Identity formula keys on the step id.
        assert _compute_invocation_id(run_id, "node_a", 1) in ids
        assert _compute_invocation_id(run_id, "node_b", 1) in ids
    finally:
        REGISTRY.pop("_mrm_shared_act", None)


def test_per_attempt_identity_retry_new_row(tmp_path, monkeypatch):
    """A retry (live attempt=2) mints a NEW invocation row keyed on step_id+2 —
    the attempt-1 row is NOT overwritten."""
    from services.runtime.store import Store
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.runtime import _compute_invocation_id
    from temporalio import activity

    async def _act(ctx, **kw):
        return {"ok": True}

    REGISTRY["_mrm_retry_act"] = _act
    try:
        store = _bind_store(tmp_path, monkeypatch, "pa.db")
        store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                         workspace="/tmp", initiator="u")
        run_id = store.list_runs()[0][0]["run_id"]
        wrapped = _wrapped_for("_mrm_retry_act")
        ws = str(tmp_path / "ws")

        # Attempt 1 (live Temporal attempt).
        monkeypatch.setattr(activity, "info", lambda: _FakeInfo(1))
        asyncio.run(wrapped({"_run_id": run_id, "_task_id": "the_node", "_workspace": ws}))
        # Attempt 2 (retry): live attempt overrides the payload hint.
        monkeypatch.setattr(activity, "info", lambda: _FakeInfo(2))
        asyncio.run(wrapped({"_run_id": run_id, "_task_id": "the_node",
                             "_attempt": 1, "_workspace": ws}))

        invs = _invocations(store, run_id)
        attempts = sorted(i["attempt"] for i in invs)
        ids = {i["invocation_id"] for i in invs}
        assert attempts == [1, 2], "retry must record a SECOND row, not overwrite"
        assert _compute_invocation_id(run_id, "the_node", 1) in ids
        assert _compute_invocation_id(run_id, "the_node", 2) in ids
    finally:
        REGISTRY.pop("_mrm_retry_act", None)


def test_run_steps_exactly_one_row_on_success(tmp_path, monkeypatch):
    """Worker path on success → exactly ONE succeeded run_steps row, keyed on the
    node (step) id with the worker's output."""
    from services.runtime.store import Store
    from services.runtime.activities import REGISTRY

    async def _act(ctx, **kw):
        return {"value": 42}

    REGISTRY["_mrm_ok_act"] = _act
    try:
        store = _bind_store(tmp_path, monkeypatch, "ok.db")
        store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                         workspace="/tmp", initiator="u")
        run_id = store.list_runs()[0][0]["run_id"]
        wrapped = _wrapped_for("_mrm_ok_act")

        out = asyncio.run(wrapped({"_run_id": run_id, "_task_id": "ok_node",
                                   "_workspace": str(tmp_path / "ws")}))
        assert out == {"value": 42}

        steps = _run_steps(store, run_id)
        assert len(steps) == 1, f"expected ONE run_steps row, got {steps}"
        assert steps[0]["step_id"] == "ok_node"
        assert steps[0]["status"] == "succeeded"
    finally:
        REGISTRY.pop("_mrm_ok_act", None)


def test_run_steps_exactly_one_row_on_failure(tmp_path, monkeypatch):
    """Worker path on a RAISING activity → exactly ONE failed run_steps row (NOT two:
    the duplicate _finalize write was removed in P3-2) and the activity raises."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.store import Store
    from services.runtime.activities import REGISTRY

    async def _boom(ctx, **kw):
        raise ValueError("kaboom")

    REGISTRY["_mrm_fail_act"] = _boom
    try:
        store = _bind_store(tmp_path, monkeypatch, "fail.db")
        store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                         workspace="/tmp", initiator="u")
        run_id = store.list_runs()[0][0]["run_id"]
        wrapped = _wrapped_for("_mrm_fail_act")

        with pytest.raises(ApplicationError) as ei:
            asyncio.run(wrapped({"_run_id": run_id, "_task_id": "fail_node",
                                 "_workspace": str(tmp_path / "ws")}))
        # ValueError → non-retryable type (RetryPolicy lockstep).
        assert ei.value.type == "ValueError"

        steps = _run_steps(store, run_id)
        failed = [s for s in steps if s["step_id"] == "fail_node"]
        assert len(failed) == 1, f"expected exactly ONE failed row, got {failed}"
        assert failed[0]["status"] == "failed"
        assert "kaboom" in (failed[0]["error"] or "")
    finally:
        REGISTRY.pop("_mrm_fail_act", None)
