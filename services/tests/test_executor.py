"""Executor tests — uses simple in-memory activities, no domain code."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import Executor
from services.runtime.bus import bus
from services.runtime.dsl import WorkflowDefinition
from services.runtime.activities import register


@register("test_double")
async def _act_double(ctx, *, value: int) -> dict:
    return {"out": value * 2}


@register("test_record")
async def _act_record(ctx, *, payload: dict) -> dict:
    return {"recorded": payload}


def _wf(steps):
    return WorkflowDefinition.model_validate({
        "id": "test.wf", "name": "test", "version": "1.0", "steps": steps,
    })


def _seed_wf(store, wf_id: str = "test.wf", name: str = "test") -> None:
    """Seed the ``workflows`` FK parent so ``create_run``'s
    ``runs.workflow_id REFERENCES workflows(id)`` is satisfied on real PG."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, name))


@pytest.mark.asyncio
async def test_simple_run(tmp_path, pg_store):
    store = pg_store
    _seed_wf(store)
    ex = Executor(store, tmp_path / "ws")
    wf = _wf([
        {"id": "s1", "type": "transform", "activity": "test_double", "inputs": {"value": 5}},
    ])
    run_id = await ex.run_sync(wf, inputs={})
    run = store.get_run(run_id)
    assert run["status"] == "succeeded"
    steps = store.list_steps(run_id)
    assert steps[0]["status"] == "succeeded"


@pytest.mark.asyncio
async def test_approval_flow(tmp_path, pg_store):
    store = pg_store
    _seed_wf(store)
    ex = Executor(store, tmp_path / "ws")
    wf = _wf([
        {"id": "s1", "type": "transform", "activity": "test_double", "inputs": {"value": 3}},
        {"id": "appr", "type": "approval", "approver_role": "approver",
         "guard": "out > 0",
         "payload": {"summary": "review"},
         "on_approve": {"activity": "test_record", "inputs": {"payload": {"ok": True}}},
         "on_reject": {"activity": "test_record", "inputs": {"payload": {"ok": False}}}},
    ])
    # Start asynchronously
    run_id = await ex.start(wf, inputs={})
    # Wait for it to reach awaiting_approval
    for _ in range(50):
        await asyncio.sleep(0.05)
        run = store.get_run(run_id)
        if run["status"] == "awaiting_approval":
            break
    appr = store.list_approvals(run_id=run_id, status="pending")
    assert len(appr) == 1
    appr_id = appr[0]["approval_id"]
    # Approve
    store.decide_approval(appr_id, "approved", decided_by="bob")
    await bus.signal(f"approval:{appr_id}", {"status": "approved", "decided_by": "bob"})
    for _ in range(50):
        await asyncio.sleep(0.05)
        run = store.get_run(run_id)
        if run["status"] in ("succeeded", "failed"):
            break
    assert run["status"] == "succeeded"


@pytest.mark.asyncio
async def test_approval_skipped_when_guard_false(tmp_path, pg_store):
    store = pg_store
    _seed_wf(store)
    ex = Executor(store, tmp_path / "ws")
    wf = _wf([
        {"id": "appr", "type": "approval", "approver_role": "approver",
         "guard": "nonexistent_var > 5",
         "payload": {}},
    ])
    run_id = await ex.run_sync(wf, inputs={})
    assert store.get_run(run_id)["status"] == "succeeded"
    # mcp-aegis-jira-confluence R-5: a guard-false approval is NOT a decision — no
    # approvals row ("approved by system" counted as a human approval), the step row is
    # ``skipped`` and the audit trail says ``approval.skipped``.
    assert store.list_approvals(run_id=run_id) == []
    steps = [s for s in store.list_steps(run_id) if s["step_id"] == "appr"]
    assert [s["status"] for s in steps] == ["skipped"]
    events = [e["event_type"] for e in store.list_audit_for_run(run_id)]
    assert "approval.skipped" in events
