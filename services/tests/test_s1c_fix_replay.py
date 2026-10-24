"""S1c-fix D-1 — list-index paths and step ``for_each`` are replay-safe on Temporal.

S1c-data changed what the ``RunWorkflow`` body DOES: ``${s1.items.0.x}`` on a list now
resolves to the item (it was ``None``, so a guard on it was False and the step was
SKIPPED), and a step's ``for_each`` now runs the step once per item (the key used to be
ignored: one run). A run in flight across the deploy would replay different commands —
a non-determinism error. Both changes are gated with ``workflow.patched``
(``refs.LIST_INDEX_PATCH`` / ``step_for_each.FOR_EACH_PATCH``); an un-patched history
keeps the old path.

The list-index decision is asked ONCE per run and carried as a private blackboard flag
(``refs.NO_LIST_INDEX_KEY``, only on a pre-change run): the guard is passed through the
sandbox, the resolver is not, so module state would not reach both.

``fixtures/run_workflow_index_foreach_prepatch_history.json`` was recorded ONCE with
:func:`_record` against the pre-change body (detached worktree at ``78d3366c``, the
branch base before S1c-data); ``…_patched_history.json`` against the current body.
temporalio 1.30.0 installed (Context7 ``/temporalio/sdk-python``: ``workflow.patched(id)``
is the current versioning API; latest listed 1.34.0, same signature).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

_FIXTURES = Path(__file__).parent / "fixtures"
PREPATCH = _FIXTURES / "run_workflow_index_foreach_prepatch_history.json"
PATCHED = _FIXTURES / "run_workflow_index_foreach_patched_history.json"
WF_ID = "wf_index_foreach"


def _definition() -> dict:
    return {"id": WF_ID, "steps": [
        {"id": "s1", "type": "transform", "activity": "stub_list", "inputs": {}},
        {"id": "s2", "type": "transform", "activity": "stub_echo", "inputs": {},
         "guard": "s1.items.0.x == 'y'", "depends_on": ["s1"]},
        {"id": "s3", "type": "transform", "activity": "stub_echo",
         "inputs": {"x": "${item.x}"}, "for_each": {"over": "${s1.items}"},
         "depends_on": ["s2"]},
    ]}


def _replay(path: Path, workflow_id: str) -> None:
    from temporalio.client import WorkflowHistory
    from temporalio.worker import Replayer

    from services.runtime.workflow import RunWorkflow

    hist = json.loads(path.read_text(encoding="utf-8"))
    asyncio.run(Replayer(workflows=[RunWorkflow]).replay_workflow(
        WorkflowHistory.from_json(workflow_id, hist)))


def test_a_run_recorded_before_the_change_replays():
    """Pre-change: the guard on ``s1.items.0.x`` was False (s2 skipped), s3 ran ONCE.
    Without the two gates this replay raises a non-determinism error."""
    _replay(PREPATCH, "run-index-foreach-prepatch")


def test_a_run_recorded_after_the_change_replays():
    _replay(PATCHED, "run-index-foreach-patched")


def _activity_names(path: Path) -> list[str]:
    hist = json.loads(path.read_text(encoding="utf-8"))
    return [e["activityTaskScheduledEventAttributes"]["activityType"]["name"]
            for e in hist["events"] if "activityTaskScheduledEventAttributes" in e]


def test_the_fixtures_pin_the_two_behaviours():
    """Old: s2 skipped + s3 once. New: s2 runs + s3 once per item (2)."""
    assert _activity_names(PREPATCH).count("stub_echo") == 1
    assert _activity_names(PATCHED).count("stub_echo") == 3


def test_both_resolvers_index_a_list_only_on_a_patched_run():
    """The resolver (``workflow_resolve``) and the guard (``specs.guard``) read the SAME
    per-run flag from the blackboard; the dev executor never sets it."""
    from services.runtime.refs import NO_LIST_INDEX_KEY
    from services.runtime.specs.guard import eval_guard
    from services.runtime.workflow_resolve import _resolve

    new = {"a": {"items": [{"x": "y"}]}}
    old = {**new, NO_LIST_INDEX_KEY: True}  # an un-patched (pre-change) Temporal run
    assert _resolve("${a.items.0.x}", new) == "y"
    assert _resolve("${a.items.0.x?}", old) is None
    assert eval_guard("a.items.0.x == 'y'", new, default=False) is True
    assert eval_guard("a.items.0.x == 'y'", old, default=False) is False


@pytest.mark.skip(reason="fixture recorder, run by hand (see module doc)")
def test_record():  # pragma: no cover
    asyncio.run(_record(PATCHED, "run-index-foreach-patched"))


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

    @activity.defn(name="stub_echo")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _list, _echo, _srs]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[workflow_id, WF_ID, {}], id=workflow_id,
                task_queue="tq")
            hist = await env.client.get_workflow_handle(workflow_id).fetch_history()
            path.write_text(json.dumps(hist.to_json_dict(), indent=2), encoding="utf-8")
