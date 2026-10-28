"""Review P1-1 — on Temporal a ``for_each`` step writes its OWN ``run_steps`` row.

The dev executor and the golden fake engine wrote the parent row (the collected result,
incl. ``gather``); Temporal wrote only the children ``<id>[i]``. Every reader that rebuilds
a run from rows — ``chat_run_followup.skip_notice`` (R-8 "báo ngay") and
``approval_amendments.suggested_values`` (R-11) — then never saw ``${<id>.groups}``.

Real time-skipping ``WorkflowEnvironment`` + the real ``RunWorkflow`` + the REAL
``record_step_row`` activity on the PG test store; the step activities are stubs (they
are plain ``@activity.defn`` here, so no child rows — only the parent row is under test).
RED when ``step_for_each._record_parent_row`` is removed: no parent row, ``skip_notice``
is ``None`` and ``suggested_values`` is ``[]``.
"""
from __future__ import annotations

import asyncio

import pytest

WF_ID = "wf_for_each_parent_row"
PARENT = "s02_role_groups"
REASON = "Không có nhóm quản trị — em dừng ở đây."
DEFINITION = {
    "id": WF_ID,
    "steps": [
        {"id": "s01_roles", "type": "transform", "activity": "stub_roles", "inputs": {}},
        {"id": PARENT, "type": "transform", "activity": "stub_role_groups",
         "inputs": {"key": "${item.key}"}, "depends_on": ["s01_roles"],
         "for_each": {"over": "${s01_roles.roles}",
                      "gather": {"groups": "actors.*.group"}}},
        {"id": "s03_grant", "type": "transform", "activity": "stub_echo", "inputs": {},
         "depends_on": [PARENT], "guard": f"'g-admin' in {PARENT}.groups",
         "degrade_when_skipped": {"reason": REASON}},
    ],
}


async def _run_on_temporal(run_id: str) -> None:
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.activities.step_row import record_step_row_activity
    from services.runtime.workflow import RunWorkflow

    try:
        from temporalio.testing import WorkflowEnvironment
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return DEFINITION

    @activity.defn(name="stub_roles")
    async def _roles(payload: dict) -> dict:
        return {"roles": [{"key": "r1"}, {"key": "r2"}]}

    @activity.defn(name="stub_role_groups")
    async def _groups(payload: dict) -> dict:
        return {"actors": [{"group": f"g-{payload['key']}"}]}

    @activity.defn(name="stub_echo")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(rid, status, outputs=None, error=None):
        return {"run_id": rid, "status": status}

    async with env:
        async with Worker(env.client, task_queue="tq-fe-row", workflows=[RunWorkflow],
                          activities=[_load, _roles, _groups, _echo, _srs,
                                      record_step_row_activity]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[run_id, WF_ID, {}], id=run_id, task_queue="tq-fe-row")


def _new_run(tmp_path):
    from services.runtime.store import Store

    store = Store()  # the same DB the activity's Store() opens (conftest per-worker PG)
    with store._conn() as c:  # noqa: SLF001
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (WF_ID, "For-each row", "published"))
    run_id = store.create_run(workflow_id=WF_ID, workflow_version="1.0.0", inputs={},
                              workspace=str(tmp_path / "ws"), initiator="test")
    return store, run_id


def test_the_activity_name_is_the_one_the_workflow_schedules():
    from services.runtime import step_for_each as fe
    from services.runtime.activities import step_row

    assert fe.PARENT_ROW_ACTIVITY == step_row.ACTIVITY_NAME


def test_a_for_each_step_on_temporal_writes_its_row_and_the_readers_see_the_gather(tmp_path):
    from services.runtime.ai.chat_run_followup import blackboard, skip_notice
    from services.runtime.approval_amendments import suggested_values

    store, run_id = _new_run(tmp_path)
    asyncio.run(_run_on_temporal(run_id))

    rows = store.list_steps(run_id)
    parent = [r for r in rows if r["step_id"] == PARENT]
    run = {"inputs_json": {}, "status": "running"}
    vars_, _ = blackboard(DEFINITION, run, rows)
    got = {
        "parent_rows": [(r["status"], r["step_type"]) for r in parent],
        # R-8: s03's guard mentions the parent ⇒ decidable from the rows ⇒ the reason now
        "skip_notice": skip_notice(DEFINITION, run, rows),
        # R-11: ``suggested`` is read on the blackboard rebuilt from the rows
        "suggested": suggested_values({"suggested": f"${{{PARENT}.groups}}"}, vars_),
    }
    assert got == {"parent_rows": [("succeeded", "transform")], "skip_notice": REASON,
                   "suggested": ["g-r1", "g-r2"]}, [r["step_id"] for r in rows]
    out = parent[0]["outputs_json"]  # the collected result incl. gather (dev shape)
    assert out["count"] == 2 and out["succeeded"] == 2 and out["groups"] == ["g-r1", "g-r2"]
