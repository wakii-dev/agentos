"""Gating MR2 item C — RunWorkflow determinism / replay-safety regression test.

This is the FORCING FUNCTION that catches future non-determinism breaks in
``services/runtime/workflow.py::RunWorkflow``. A recorded workflow history
(``fixtures/run_workflow_history.json``) is replayed against the CURRENT workflow
code with ``temporalio.worker.Replayer`` — if a future edit to the workflow body
changes the command sequence in a way that breaks replay of in-flight workflows,
``replay_workflow`` raises a non-determinism error and this test fails.

The versioning policy (any RunWorkflow body change must go through
``workflow.patched(...)``) is documented in
``docs/conventions/backend-architecture.md``.

API verified via Context7 against temporalio python SDK 1.27.2:
  * ``temporalio.worker.Replayer(workflows=[...])`` + ``replay_workflow(history)``
  * ``temporalio.client.WorkflowHistory.from_json(workflow_id, json_dict)``
None of these are deprecated in 1.27.2.

The fixture is replayed OFFLINE (no Temporal server needed at test time). It was
recorded once from a real time-skipping ``WorkflowEnvironment`` execution; see
``_regenerate_fixture`` for how to re-record it if RunWorkflow changes
intentionally (after adding the appropriate ``workflow.patched`` guard).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer

from services.runtime.workflow import RunWorkflow

_FIXTURE = Path(__file__).parent / "fixtures" / "run_workflow_history.json"
_WORKFLOW_ID = "run-1"

# MR-N / P1-3: a SECOND fixture recorded with the parallel-frontier gate ACTIVE
# (a fan-out graph: two independent producers + a fan-in sink). Proves a NEW run
# that takes the asyncio.gather frontier path replays deterministically — the
# gather command-issue order is stable, so Replayer reproduces it without a
# non-determinism error.
_FRONTIER_FIXTURE = Path(__file__).parent / "fixtures" / "run_workflow_frontier_history.json"
_FRONTIER_WORKFLOW_ID = "run-frontier-1"


def test_run_workflow_history_replays_deterministically():
    """The recorded RunWorkflow history must replay against current code.

    A non-determinism error here means a change to RunWorkflow broke replay of
    in-flight workflows — guard the change with ``workflow.patched(...)`` (see
    docs/conventions/backend-architecture.md §Workflow versioning policy) and
    re-record the fixture.
    """
    assert _FIXTURE.exists(), (
        f"replay fixture missing: {_FIXTURE} — regenerate via _regenerate_fixture()"
    )
    hist_json = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    replayer = Replayer(workflows=[RunWorkflow])

    async def _replay() -> None:
        # replay_workflow raises on a non-determinism / replay error.
        await replayer.replay_workflow(
            WorkflowHistory.from_json(_WORKFLOW_ID, hist_json)
        )

    asyncio.run(_replay())


def test_frontier_history_replays_deterministically():
    """MR-N / P1-3: the fan-out history recorded with the parallel-frontier gate
    ACTIVE must replay against current code. A non-determinism error here means the
    parallel scheduler's command stream is not replay-stable (e.g. the gather batch
    order or the post-gather merge order drifted).
    """
    assert _FRONTIER_FIXTURE.exists(), (
        f"frontier replay fixture missing: {_FRONTIER_FIXTURE} — regenerate via "
        "_regenerate_frontier_fixture()"
    )
    hist_json = json.loads(_FRONTIER_FIXTURE.read_text(encoding="utf-8"))
    replayer = Replayer(workflows=[RunWorkflow])

    async def _replay() -> None:
        await replayer.replay_workflow(
            WorkflowHistory.from_json(_FRONTIER_WORKFLOW_ID, hist_json)
        )

    asyncio.run(_replay())


def test_run_workflow_body_uses_only_deterministic_apis():
    """Defense-in-depth (works even without the fixture): AST-scan the workflow
    module to assert the workflow body does not call known non-deterministic APIs
    (``datetime.now/utcnow/today``, ``time.time/sleep``, ``random.*``,
    ``uuid.uuid4``) directly — these must go through ``workflow.*`` equivalents.
    """
    import ast

    src = (Path(__file__).resolve().parents[1] / "runtime" / "workflow.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(src)

    # Locate the RunWorkflow class body.
    run_cls = next(
        (n for n in ast.walk(tree)
         if isinstance(n, ast.ClassDef) and n.name == "RunWorkflow"),
        None,
    )
    assert run_cls is not None, "RunWorkflow class not found"

    banned = {
        ("datetime", "now"), ("datetime", "utcnow"), ("datetime", "today"),
        ("time", "time"), ("time", "sleep"),
        ("random", "random"), ("random", "randint"), ("random", "choice"),
        ("uuid", "uuid4"), ("uuid", "uuid1"),
    }
    violations: list[str] = []
    for node in ast.walk(run_cls):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            base = node.func.value
            base_name = base.id if isinstance(base, ast.Name) else (
                base.attr if isinstance(base, ast.Attribute) else "")
            if (base_name, attr) in banned:
                violations.append(f"{base_name}.{attr} (line {node.lineno})")

    assert not violations, (
        "RunWorkflow body uses non-deterministic API(s): "
        + ", ".join(violations)
        + " — use the workflow.* deterministic equivalent."
    )


# ── Fixture re-recording helper (NOT a test) ─────────────────────────────────
# Run manually after an INTENTIONAL, patched change to RunWorkflow:
#   PYTHONPATH=. python -c "import asyncio; \
#     from services.tests.test_run_workflow_replay import _regenerate_fixture; \
#     asyncio.run(_regenerate_fixture())"
# Requires network on first run (downloads the time-skipping test server binary).
async def _regenerate_fixture() -> None:  # pragma: no cover - tooling, not a test
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id,
                "steps": [{"id": "echo", "type": "transform",
                           "activity": "echo_activity", "inputs": {}}]}

    @activity.defn(name="echo_activity")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _echo, _srs]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[_WORKFLOW_ID, "wf-1", {}],
                id=_WORKFLOW_ID, task_queue="tq")
            hist = await env.client.get_workflow_handle(
                _WORKFLOW_ID).fetch_history()
            _FIXTURE.parent.mkdir(parents=True, exist_ok=True)
            _FIXTURE.write_text(
                json.dumps(hist.to_json_dict(), indent=2), encoding="utf-8")


# ── Frontier (parallel) fixture re-recording helper (NOT a test) ─────────────
# Run manually after an INTENTIONAL change to the parallel-frontier scheduler:
#   PYTHONPATH=. python -c "import asyncio; \
#     from services.tests.test_run_workflow_replay import _regenerate_frontier_fixture; \
#     asyncio.run(_regenerate_frontier_fixture())"
# Records a fan-out graph (two independent producers + a fan-in sink) WITH the
# 'intra-run-parallel-frontier-v1' gate active (the default for a fresh run), so
# the recorded history exercises the asyncio.gather batch + the stable post-gather
# merge — proving the NEW path is replay-deterministic.
async def _regenerate_frontier_fixture() -> None:  # pragma: no cover - tooling
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    def _steps() -> list[dict]:
        return [
            {"id": "prod_a", "type": "transform", "activity": "echo_activity",
             "depends_on": [], "inputs": {}},
            {"id": "prod_b", "type": "transform", "activity": "echo_activity",
             "depends_on": [], "inputs": {}},
            {"id": "sink", "type": "transform", "activity": "echo_activity",
             "depends_on": ["prod_a", "prod_b"],
             "inputs": {"a": "${prod_a.ok}", "b": "${prod_b.ok}"}},
        ]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": _steps()}

    @activity.defn(name="echo_activity")
    async def _echo(payload: dict) -> dict:
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq-frontier",
                          workflows=[RunWorkflow],
                          activities=[_load, _echo, _srs]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[_FRONTIER_WORKFLOW_ID, "wf-frontier", {}],
                id=_FRONTIER_WORKFLOW_ID, task_queue="tq-frontier")
            hist = await env.client.get_workflow_handle(
                _FRONTIER_WORKFLOW_ID).fetch_history()
            _FRONTIER_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
            _FRONTIER_FIXTURE.write_text(
                json.dumps(hist.to_json_dict(), indent=2), encoding="utf-8")
