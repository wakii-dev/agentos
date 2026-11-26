"""#2511 — the two ``drop_settled=workflow.patched(SETTLED_GUARD_PATCH)`` call sites of
``RunWorkflow`` (``services/runtime/workflow.py``), run on the REAL workflow in a Temporal
time-skipping environment (only the activities are fakes).

``test_2511_card_settled_guard.py`` proves the pure function; this proves the glue the unit test
cannot reach: ``egress_candidates`` runs inside the workflow SANDBOX (``settled_false`` imports the
guard evaluator) and the card payload handed to ``record_governed_approval_step`` is the one the
patch promises:

  * a downstream write whose guard is ALREADY false (every step it names ran before the card) is
    left off the card (``_egress_candidates == []``) and is never run;
  * a write whose guard reads true stays on the card, flagged ``conditional``, and runs.

Red when the call site is reverted to ``drop_settled=False``.
"""
from __future__ import annotations

import asyncio

import pytest

_WF_ID = "wf_2511_settled_guard"
_TASK_QUEUE = "tq-2511-settled-guard"


def _definition(guard: str) -> dict:
    return {"id": _WF_ID, "name": "settled guard", "version": "1.0.0", "steps": [
        {"id": "s_check", "type": "transform", "title": "check", "activity": "echo_check",
         "inputs": {}, "depends_on": []},
        {"id": "appr", "type": "approval", "title": "Duyệt?", "approver_role": "ams.approver",
         "depends_on": ["s_check"]},
        {"id": "s_write", "type": "transform", "title": "write", "activity": "mcp_call",
         "inputs": {"server": "jira-write", "tool": "jira_add_comment", "compiled_effects": "write",
                    "arguments": {"issue_key": "TADS-1", "body": "x"}},
         "guard": guard, "depends_on": ["appr", "s_check"]}]}


def _new_run(tmp_path):
    from services.runtime.store import Store

    store = Store()
    with store._conn() as c:  # noqa: SLF001 — seed the runs.workflow_id FK parent
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (_WF_ID, "2511 settled guard", "published"))
    run_id = store.create_run(workflow_id=_WF_ID, workflow_version="1.0.0", inputs={},
                              workspace=str(tmp_path / "ws"), initiator="test")
    return store, run_id


async def _run(store, run_id: str, guard: str) -> dict:
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    seen: dict = {"payloads": [], "write_ran": False}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition(guard)

    @activity.defn(name="set_run_status")
    async def _status(rid: str, status: str, outputs=None, error=None) -> dict:
        store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    @activity.defn(name="echo_check")
    async def _check(payload: dict) -> dict:
        return {"blocked": 0, "ask": ""}

    @activity.defn(name="record_governed_approval_step")
    async def _record(run_id: str, step_id: str, role: str, summary: str, auto_skip: bool,
                      amount, payload=None) -> dict:
        seen["payloads"].append(dict(payload or {}))
        return {"approval_id": "appr-2511", "auto_skip": True}  # no human: the run goes on

    @activity.defn(name="mcp_call")
    async def _write(payload: dict) -> dict:
        seen["write_ran"] = True
        return {"ok": True}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")
    async with env:
        async with Worker(env.client, task_queue=_TASK_QUEUE, workflows=[RunWorkflow],
                          activities=[_load, _status, _check, _record, _write]):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[run_id, _WF_ID, {}], id=run_id, task_queue=_TASK_QUEUE)
            await asyncio.wait_for(handle.result(), timeout=60)
    return seen


@pytest.mark.asyncio
async def test_a_write_whose_guard_is_already_false_is_off_the_card(tmp_path):
    store, run_id = _new_run(tmp_path)
    seen = await _run(store, run_id, "s_check.blocked > 0")
    assert len(seen["payloads"]) == 1
    assert seen["payloads"][0].get("_egress_candidates") == []
    assert seen["write_ran"] is False


@pytest.mark.asyncio
async def test_a_write_whose_guard_is_true_stays_on_the_card(tmp_path):
    store, run_id = _new_run(tmp_path)
    seen = await _run(store, run_id, "s_check.blocked == 0")
    rows = seen["payloads"][0].get("_egress_candidates")
    assert [r["step_id"] for r in rows] == ["s_write"] and rows[0]["conditional"] is True
    assert seen["write_ran"] is True
