"""Issue #8 Defect A — the worker must NOT swallow a failed AgentResult.

``worker._finalize_agent_result`` is the seam that converts an AgentResult into
the activity's return value. The AgentRuntime contract NEVER raises — a thrown
adapter becomes ``AgentResult(status="failed", error=...)``. The worker used to
``return result.output or {}`` unconditionally, so a failed result made the
Temporal activity SUCCEED with ``{}`` — the workflow then proceeded with empty
vars and the run finished succeeded-with-garbage (silent failure).

These tests assert the post-fix behaviour:
  (a) a failed/blocked result → raises ``ApplicationError`` (activity genuinely
      fails);
  (b) the ``error_code`` becomes the ``ApplicationError.type`` so the existing
      RetryPolicy (non_retryable ValueError/PermissionError) still applies;
  (c) a succeeded result returns its output unchanged (no behaviour change).

MR-M / P3-2: the failed ``run_steps`` row is no longer written by
``_finalize_agent_result`` — the worker's ``_wrapped`` now owns the SINGLE
per-outcome run_steps write (succeeded XOR failed). ``_finalize`` is therefore a
pure raise-on-failure / return-output converter; the single-write contract is
covered end-to-end in ``test_worker_run_steps_single_write.py``.

Also covers the END-TO-END path: an activity whose underlying fn RAISES, run via
``AgentRuntime.invoke`` then ``_finalize_agent_result``, must raise (not return {}).
"""
from __future__ import annotations

import asyncio

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime import worker
from services.runtime.agents.runtime import AgentResult, AgentRuntime, AgentContext


def _seed_wf(store, wf_id="wf"):
    """Seed the workflows FK parent (runs.workflow_id → workflows.id on real PG)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_agent(store, agent_id, archetype="fetch"):
    """Seed the agents FK parent (agent_invocations.agent_id → agents.agent_id
    RESTRICT on real PG)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
                    "ON CONFLICT (agent_id) DO NOTHING", (agent_id, archetype))


def _run_steps(store, run_id: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT step_id, status, error FROM run_steps WHERE run_id=%s ORDER BY id",
            (run_id,))
    return [dict(r) for r in rows]


# ── (a)+(b) _finalize_agent_result on a failed result ────────────────────────

def test_failed_result_raises_application_error(pg_store):
    store = pg_store
    _seed_wf(store)
    store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                     workspace="/tmp", initiator="u")
    # create_run returns the run_id
    run_id = store.list_runs()[0][0]["run_id"]

    result = AgentResult(status="failed", error_code="ValueError",
                         error_detail="boom", invocation_id="inv1")

    with pytest.raises(ApplicationError) as ei:
        worker._finalize_agent_result(
            result, store, run_id=run_id, task_id="fetch_cqt",
            activity_name="fetch_cqt_sources")

    # error_code → ApplicationError.type (so RetryPolicy.non_retryable applies).
    assert ei.value.type == "ValueError"
    assert "boom" in str(ei.value)

    # MR-M / P3-2: _finalize no longer writes the run_steps row (the caller owns
    # the single per-outcome write); the row write is asserted end-to-end in
    # test_worker_run_steps_single_write.py.
    assert _run_steps(store, run_id) == []


def test_blocked_result_also_raises(pg_store):
    store = pg_store
    _seed_wf(store)
    store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                     workspace="/tmp", initiator="u")
    run_id = store.list_runs()[0][0]["run_id"]

    result = AgentResult(status="blocked", error_code="precondition_missing",
                         error_detail="policy denied", invocation_id="inv2")
    with pytest.raises(ApplicationError) as ei:
        worker._finalize_agent_result(
            result, store, run_id=run_id, task_id="gate", activity_name="policy_evaluate")
    assert ei.value.type == "precondition_missing"
    # MR-M / P3-2: no run_steps row written here.
    assert _run_steps(store, run_id) == []


def test_failed_result_default_type_when_no_error_code(pg_store):
    store = pg_store
    _seed_wf(store)
    store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                     workspace="/tmp", initiator="u")
    run_id = store.list_runs()[0][0]["run_id"]
    result = AgentResult(status="failed", error_detail="opaque", invocation_id="inv3")
    with pytest.raises(ApplicationError) as ei:
        worker._finalize_agent_result(result, store, run_id=run_id,
                                      task_id="t", activity_name="a")
    assert ei.value.type == "AgentFailed"


# ── (c) succeeded result returns output unchanged ────────────────────────────

def test_succeeded_result_returns_output(pg_store):
    store = pg_store
    result = AgentResult(status="succeeded", output={"cqt_files": ["a.xlsx"]},
                         invocation_id="inv4")
    out = worker._finalize_agent_result(result, store, run_id="r", task_id="t",
                                        activity_name="a")
    assert out == {"cqt_files": ["a.xlsx"]}


def test_succeeded_empty_output_returns_empty_dict():
    out = worker._finalize_agent_result(
        AgentResult(status="succeeded", invocation_id="x"),
        store=None, run_id=None, task_id="t", activity_name="a")
    assert out == {}


# ── END-TO-END: a raising activity, via AgentRuntime.invoke, must surface ─────

def _invoke_raising_activity(store, run_id, fn):
    """Register ``fn`` as a throwaway activity, drive it through AgentRuntime.invoke,
    and return the resulting (never-raised) AgentResult."""
    from services.runtime.activities import REGISTRY
    from services.runtime.agents.registry import AgentSpec, Capability

    REGISTRY["_test_boom"] = fn
    # AgentRuntime.invoke INSERTs an agent_invocations row for this agent_id; on a
    # fresh PG DB that FK (→ agents.agent_id, RESTRICT) is enforced, so seed parent.
    _seed_agent(store, "automation_cqt_browser")
    try:
        spec = AgentSpec(agent_id="automation_cqt_browser", display_name="An Quang",
                         capabilities=[Capability(name="fetch.cqt")])
        ctx = AgentContext(run_id=run_id, task_id="fetch_cqt", capability="fetch.cqt")
        runtime = AgentRuntime(store=store)
        inputs = {"_adapter_type": "activity", "_activity_name": "_test_boom"}
        return asyncio.run(runtime.invoke(spec, ctx, inputs))
    finally:
        REGISTRY.pop("_test_boom", None)


def test_invoke_of_raising_activity_then_finalize_raises(pg_store):
    """A fetch activity whose underlying fn RAISES becomes a failed AgentResult
    (invoke swallows the raise by contract); _finalize then turns it back into a
    real activity failure — the full Defect-A chain."""
    store = pg_store
    _seed_wf(store)
    store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                     workspace="/tmp", initiator="u")
    run_id = store.list_runs()[0][0]["run_id"]

    async def _boom(ctx, **kw):
        raise RuntimeError("portal session unavailable: AUTH_FAILED")

    result = _invoke_raising_activity(store, run_id, _boom)
    # invoke itself does NOT raise — it returns a failed result (the contract).
    assert result.status == "failed"
    # P1: the raising exception's CLASS NAME is preserved as error_code so the
    # ApplicationError.type below reflects the real exception, not "AgentFailed".
    assert result.error_code == "RuntimeError"
    # _finalize converts that into a real activity failure.
    with pytest.raises(ApplicationError) as ei:
        worker._finalize_agent_result(result, store, run_id=run_id,
                                      task_id="fetch_cqt",
                                      activity_name="fetch_cqt_sources")
    assert ei.value.type == "RuntimeError"


@pytest.mark.parametrize("exc_factory,expected_type", [
    (lambda: ValueError("session expired"), "ValueError"),
    (lambda: PermissionError("access denied"), "PermissionError"),
])
def test_non_retryable_exc_surfaces_as_non_retryable_type(pg_store, exc_factory, expected_type):
    """P1 (the core gap): a ValueError-/PermissionError-throwing fetch activity,
    via the REAL AgentRuntime path, must yield ApplicationError.type in
    {"ValueError","PermissionError"} — the exact strings in the fetch RetryPolicy's
    non_retryable_error_types — so a deterministic session-expired / access-denied
    error FAILS FAST instead of being retried 3x (initial 2min, up to 15min).
    Before the fix, error_code stayed None → type "AgentFailed" → retried."""
    store = pg_store
    _seed_wf(store)
    store.create_run(workflow_id="wf", workflow_version="1.0.0", inputs={},
                     workspace="/tmp", initiator="u")
    run_id = store.list_runs()[0][0]["run_id"]

    async def _boom(ctx, **kw):
        raise exc_factory()

    result = _invoke_raising_activity(store, run_id, _boom)
    assert result.status == "failed"
    assert result.error_code == expected_type
    with pytest.raises(ApplicationError) as ei:
        worker._finalize_agent_result(result, store, run_id=run_id,
                                      task_id="fetch_cqt",
                                      activity_name="fetch_cqt_sources")
    # The type is what the RetryPolicy gate matches on.
    assert ei.value.type == expected_type
    # Lockstep guard: the emitted type must be one the fetch RetryPolicy treats as
    # non-retryable, otherwise this deterministic failure would be retried.
    from services.runtime.workflow import _retry_policy_for
    policy = _retry_policy_for("fetch_cqt_sources")
    assert expected_type in (policy.non_retryable_error_types or [])
