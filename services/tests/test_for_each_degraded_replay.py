"""#2094 D-1 — the ``degraded`` item status of ``for_each`` is replay-safe on Temporal.

``step_for_each.collect`` now gives a child that ended degraded (an MCP read declaring
``on_tool_error = "degrade"``) its own status and a ``degraded`` count, so a guard on
``<step>.succeeded`` sees a different number than before. A run in flight across the deploy
would then schedule different commands. The change is gated with
``workflow.patched(step_for_each.DEGRADED_PATCH)``: an un-patched history keeps the old shape.

The workflow: ``s3`` runs ``for_each`` over 2 items whose child answers the degraded shape;
``s4`` is guarded on ``s3.succeeded == 2`` (true only in the OLD shape), ``s5`` on
``s3.degraded == 2`` (true only in the NEW shape). ``…_prepatch_history.json`` was recorded
ONCE with :func:`_record` against the pre-change body (``c9360f0c``, the branch base) — it ran
``s4``; ``…_patched_history.json`` against the current body — it ran ``s5``. Both were
recorded in an EKS test Job (``scripts/test-eks.sh``). Replaying the pre-change history
without the gate schedules ``s5`` instead of ``s4``: a non-determinism error.
temporalio 1.34.0 (``workflow.patched(id)`` unchanged).
"""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

import pytest

_FIXTURES = Path(__file__).parent / "fixtures"
PREPATCH = _FIXTURES / "run_workflow_for_each_degraded_prepatch_history.json"
PATCHED = _FIXTURES / "run_workflow_for_each_degraded_patched_history.json"
WF_ID = "wf_for_each_degraded"
DEGRADED = {"tool_error": "sso_required", "degraded": True}


def _definition() -> dict:
    return {"id": WF_ID, "steps": [
        {"id": "s1", "type": "transform", "activity": "stub_list", "inputs": {}},
        {"id": "s3", "type": "transform", "activity": "stub_degraded",
         "inputs": {"x": "${item.x}"},
         "for_each": {"over": "${s1.items}", "on_item_error": "continue"},
         "depends_on": ["s1"]},
        {"id": "s4", "type": "transform", "activity": "stub_echo", "inputs": {},
         "guard": "s3.succeeded == 2", "depends_on": ["s3"]},
        {"id": "s5", "type": "transform", "activity": "stub_echo", "inputs": {},
         "guard": "s3.degraded == 2", "depends_on": ["s4"]},
    ]}


def _replay(path: Path, workflow_id: str) -> None:
    from temporalio.client import WorkflowHistory
    from temporalio.worker import Replayer

    from services.runtime.workflow import RunWorkflow

    hist = json.loads(path.read_text(encoding="utf-8"))
    asyncio.run(Replayer(workflows=[RunWorkflow]).replay_workflow(
        WorkflowHistory.from_json(workflow_id, hist)))


def _echo_steps(path: Path) -> list[str]:
    hist = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for e in hist["events"]:
        a = e.get("activityTaskScheduledEventAttributes")
        if a and a["activityType"]["name"] == "stub_echo":
            payload = json.loads(base64.b64decode(a["input"]["payloads"][0]["data"]))
            out.append(payload["_task_id"])
    return out


def test_the_fixtures_pin_the_two_shapes():
    """Old: 2 degraded items counted as succeeded (s4). New: counted as degraded (s5)."""
    assert _echo_steps(PREPATCH) == ["s4"]
    assert _echo_steps(PATCHED) == ["s5"]


def test_a_run_recorded_before_the_change_replays_with_the_old_shape():
    _replay(PREPATCH, "run-for-each-degraded-prepatch")


def test_a_run_recorded_after_the_change_replays():
    _replay(PATCHED, "run-for-each-degraded-patched")


@pytest.mark.skip(reason="fixture recorder, run by hand in an EKS test Job (see module doc)")
def test_record():  # pragma: no cover
    asyncio.run(_record(PATCHED, "run-for-each-degraded-patched"))


async def _record(path: Path, workflow_id: str) -> None:  # pragma: no cover - tooling
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition()

    @activity.defn(name="stub_list")
    async def _list(payload: dict) -> dict:
        return {"items": [{"x": "y"}, {"x": "z"}]}

    @activity.defn(name="stub_degraded")
    async def _degraded(payload: dict) -> dict:  # the mcp_call result of a degraded read
        return {**DEGRADED, "ok": True, "output": dict(DEGRADED), "server": "s", "tool": "t"}

    @activity.defn(name="stub_echo")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="record_step_row")
    async def _row(*args) -> dict:
        return {"id": 1}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _list, _degraded, _echo, _row, _srs]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[workflow_id, WF_ID, {}], id=workflow_id,
                task_queue="tq")
            hist = await env.client.get_workflow_handle(workflow_id).fetch_history()
            path.write_text(json.dumps(hist.to_json_dict(), indent=2), encoding="utf-8")
