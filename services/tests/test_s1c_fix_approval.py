"""S1c-fix F-1 — an APPROVED ``approval`` step with no ``on_approve`` lets the run go on,
on BOTH engines (one decision: ``approval_decision.approval_branch``).

Root cause: the in-process ``handle_approval`` only had a branch for "approved AND an
``on_approve`` activity"; everything else fell through to the reject tail (``on_reject``
ran, ``_ApprovalRejected`` ended the run). The Temporal governed path continues on any
approved decision, so a dev run stopped at every plain approval — e.g. W1-02 never reached
its Jira writes after the AMS confirmation (handoff stage-1c-data F-1, pre-existing on
clean ``origin/ci``).
"""
from __future__ import annotations

import pytest

from services.runtime.activities import register
from services.runtime.dsl import WorkflowDefinition

_CALLS: list[str] = []


@register("s1c_fix_after")
async def _after(ctx, **_kw) -> dict:
    _CALLS.append("after")
    return {"ran": True}


@register("s1c_fix_on_reject")
async def _on_reject(ctx, **_kw) -> dict:
    _CALLS.append("on_reject")
    return {}


def _wf(*, dag: bool) -> WorkflowDefinition:
    appr = {"id": "appr", "type": "approval", "approver_role": "approver",
            "payload": {"summary": "xác nhận"},
            "on_reject": {"activity": "s1c_fix_on_reject", "inputs": {}}}
    after = {"id": "after", "type": "transform", "activity": "s1c_fix_after", "inputs": {}}
    if dag:
        after["depends_on"] = ["appr"]
    return WorkflowDefinition.model_validate(
        {"id": "s1c.fix.wf", "name": "s1c fix", "version": "1.0", "steps": [appr, after]})


def _run(pg_store, tmp_path, monkeypatch, decision: str, *, dag: bool):
    import asyncio

    from services.runtime import executor_governance
    from services.runtime.executor import Executor

    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                          "ON CONFLICT (id) DO NOTHING", ("s1c.fix.wf", "s1c fix"))

    async def decide(_topic):
        return {"status": decision, "decided_by": "lead.test"}

    monkeypatch.setattr(executor_governance.bus, "wait", decide)
    _CALLS.clear()
    run_id = asyncio.run(Executor(pg_store, tmp_path / "ws").run_sync(_wf(dag=dag), {}))
    return pg_store.get_run(run_id), {s["step_id"]: s for s in pg_store.list_steps(run_id)}


@pytest.mark.parametrize("dag", [False, True], ids=["linear", "dag"])
def test_an_approved_plain_approval_lets_the_run_go_on(pg_store, tmp_path, monkeypatch, dag):
    run, steps = _run(pg_store, tmp_path, monkeypatch, "approved", dag=dag)
    assert run["status"] == "succeeded", run.get("error")
    assert _CALLS == ["after"], _CALLS  # the next step ran; on_reject did NOT
    assert steps["appr"]["status"] == "succeeded"
    assert "rejected_step" not in (run.get("outputs") or {})


@pytest.mark.parametrize("dag", [False, True], ids=["linear", "dag"])
def test_a_rejected_plain_approval_still_stops_the_run(pg_store, tmp_path, monkeypatch, dag):
    run, steps = _run(pg_store, tmp_path, monkeypatch, "rejected", dag=dag)
    assert run["status"] == "succeeded", run.get("error")  # rejected = a business end
    assert _CALLS == ["on_reject"], _CALLS  # the protected next step never ran
    assert "after" not in steps or steps["after"]["status"] != "succeeded"


def test_one_decision_for_both_engines():
    from services.runtime.approval_decision import (
        APPROVAL_DISPATCH, APPROVAL_PROCEED, APPROVAL_REJECT, approval_branch)

    assert approval_branch({"status": "approved"}, has_on_approve=True) == APPROVAL_DISPATCH
    assert approval_branch({"status": "approved"}, has_on_approve=False) == APPROVAL_PROCEED
    for decision in ({"status": "rejected"}, {"status": "pending"}, {}, None):
        for has in (True, False):
            assert approval_branch(decision, has_on_approve=has) == APPROVAL_REJECT


def test_both_engines_ask_the_shared_decision():
    """Structural pin: the dev executor and the Temporal governed path both call it."""
    import inspect

    from services.runtime import executor_governance, workflow

    assert "approval_branch(" in inspect.getsource(executor_governance.handle_approval)
    assert "approval_branch(" in inspect.getsource(workflow.RunWorkflow._execute_step)


# ── the pilot case (handoff stage-1c-data F-1): W1-02 writes to Jira AFTER approval ──
from services.tests.test_s1c_data_pilot import TENANT, W1, _run as _run_pilot  # noqa: E402
from services.tests.test_s1c_data_pilot import db, engine  # noqa: E402,F401 — fixtures


def test_w1_02_jira_writes_run_after_the_ams_approval(db, engine, tmp_path):  # noqa: F811
    from services.runtime.workforce_seed import seed_worker_pack
    from services.tests.test_s1c_data_support import bound_pilot

    from services.tests.test_s1c_data_pilot import W1_02_ISSUE, _tool_key
    from services.tests.test_s1c_data_support import MockMcp

    # an OPEN ticket (the transition runs only from Open / Re-Open — W1-02 1.2.0)
    engine["use"](MockMcp(outputs={_tool_key("wf_ams_w1_02", "jira_get_issue"): W1_02_ISSUE}))
    seed_worker_pack(db, bound_pilot(W1), tenant_id=TENANT)
    run, steps, _ = _run_pilot(db, tmp_path, f"wf_ams_w1_02.{TENANT}", {
        "issue_key": "TADS-9101", "project_key": "TADS", "issue_type": "Incident",
        "pl": "PL1.2", "labels": [], "transition_name": "Chuyển team dự án",
        "duedate": "2026-10-30"})
    assert run["status"] == "succeeded", run.get("error")
    assert engine["approvals"], "the AMS confirmation was asked"
    tools = [c["tool"] for c in engine["mcp"].calls]
    assert "jira_add_comment" in tools and "jira_transition" in tools, tools
    from services.tests.test_s1c_data_support import step_id, workflow_steps

    # writes by ROLE (#1604) on the approved lane: #2149 (41ce07b2) added a reject-lane
    # jira_update_issue (s05r_*, guard "… == 'rejected'") beside the approved one
    w1_02 = [s for s in workflow_steps(bound_pilot(W1), "wf_ams_w1_02")
             if "'rejected'" not in str(s.get("guard") or "")]
    for role in ("jira_add_comment", "jira_update_issue", "jira_transition"):
        sid = step_id(w1_02, role)
        assert steps[sid]["status"] == "succeeded", (sid, steps[sid])
