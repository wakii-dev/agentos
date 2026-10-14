"""MR-N / P1-9 — fetch-queue routing in the Temporal workflow body.

Contracts under test:
  1. ``config.get_effective_fetch_task_queue`` returns '' when fetch-split is OFF
     (route to default queue) and the queue name when it is ON.
  2. ``workflow._is_fetch_step`` classifies a fetch step by registered fetch
     activity name / config.fetch / canonical stepType — PURE, no I/O.
  3. UNIT: with ``_fetch_task_queue`` empty/absent, ``_execute_step`` dispatches with
     ``task_queue=None`` (default queue) — captured by stubbing execute_activity.
  4. UNIT: with routing ON + a non-empty queue, a FETCH step dispatches with
     ``task_queue=<queue>`` and a NON-fetch step with ``task_queue=None``.
  5. INTEGRATION (real WorkflowEnvironment, two task-queued workers): the fetch step
     actually RUNS on the fetch queue.

Deterministic offline unit subset; the integration test marks @pytest.mark.integration.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.workflow import _is_fetch_step, _FETCH_ACTIVITIES


class TestEffectiveFetchTaskQueue:
    def test_empty_when_split_off(self, monkeypatch):
        from services.api import config
        for v in ("AGENTOPS_WORKER_FETCH_QUEUE_ENABLED",
                  "AGENTOPS_WORKER_FETCH_TASK_QUEUE"):
            monkeypatch.delenv(v, raising=False)
        # Default: fetch-split OFF → '' (route to default queue).
        assert config.get_worker_fetch_queue_enabled() is False
        assert config.get_effective_fetch_task_queue() == ""

    def test_queue_name_when_split_on(self, monkeypatch):
        from services.api import config
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_QUEUE_ENABLED", "true")
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_TASK_QUEUE", "agentops-fetch")
        assert config.get_effective_fetch_task_queue() == "agentops-fetch"

    def test_custom_queue_name_when_split_on(self, monkeypatch):
        from services.api import config
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_QUEUE_ENABLED", "true")
        monkeypatch.setenv("AGENTOPS_WORKER_FETCH_TASK_QUEUE", "q-fetch-x")
        assert config.get_effective_fetch_task_queue() == "q-fetch-x"


class TestIsFetchStep:
    def test_registered_fetch_activity_name(self):
        for name in _FETCH_ACTIVITIES:
            assert _is_fetch_step({"id": "s", "type": "ai_generated"}, name) is True

    def test_step_activity_field_is_a_fetch_activity(self):
        assert _is_fetch_step(
            {"id": "s", "type": "transform", "activity": "fetch_cqt_sources"}) is True

    def test_config_fetch_block(self):
        assert _is_fetch_step(
            {"id": "s", "type": "ai_generated", "config": {"fetch": {"data": []}}}) is True

    def test_top_level_fetch_block(self):
        assert _is_fetch_step({"id": "s", "type": "transform", "fetch": {"x": 1}}) is True

    def test_canonical_step_type_fetch(self):
        assert _is_fetch_step({"id": "s", "type": "transform", "stepType": "fetch"}) is True
        assert _is_fetch_step(
            {"id": "s", "type": "transform", "data": {"stepType": "fetch"}}) is True

    def test_non_fetch_step(self):
        assert _is_fetch_step(
            {"id": "s", "type": "transform", "activity": "transform_x"}) is False
        assert _is_fetch_step({"id": "s", "type": "ai_generated"}) is False
        # The EXECUTABLE type ai_generated is NOT itself a fetch signal.
        assert _is_fetch_step({"id": "s", "type": "ai_generated", "config": {}}) is False


# ── UNIT: _execute_step passes the right task_queue ──────────────────────────
class _Recorder:
    """Captures every workflow.execute_activity call's kwargs (esp. task_queue)."""
    def __init__(self):
        self.calls: list[dict] = []

    async def execute_activity(self, name, arg=None, *, args=None, task_queue=None,
                               **kwargs):
        self.calls.append({"name": name, "task_queue": task_queue})
        # Return a plausible activity result so the step's merge logic runs.
        return {"value": "X"}


def _run_step(monkeypatch, step, *, route_fetch, fetch_task_queue):
    """Drive RunWorkflow._execute_step with workflow.execute_activity stubbed."""
    from services.runtime import workflow as wf_mod

    rec = _Recorder()
    monkeypatch.setattr(wf_mod.workflow, "execute_activity", rec.execute_activity)
    # patched() must be deterministic for the generic-branch per-node-id gate.
    monkeypatch.setattr(wf_mod.workflow, "patched", lambda name: True)

    inst = wf_mod.RunWorkflow()
    vars_: dict = {"run_id": "r1"}
    outputs: dict = {}
    ctl = asyncio.run(inst._execute_step(
        step, vars_, outputs, run_id="r1", inputs={},
        guard=wf_mod._legacy_eval_guard, fail_loud_refs=False,
        route_fetch=route_fetch, fetch_task_queue=fetch_task_queue,
    ))
    return ctl, rec


class TestExecuteStepTaskQueue:
    def test_generic_fetch_step_routes_to_none_when_queue_empty(self, monkeypatch):
        # routing ON but queue name '' (fetch-split off) → task_queue=None (default).
        step = {"id": "f", "type": "transform", "activity": "fetch_cqt_sources",
                "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=True, fetch_task_queue="")
        assert ctl == "continue"
        assert rec.calls[-1]["name"] == "fetch_cqt_sources"
        assert rec.calls[-1]["task_queue"] is None

    def test_generic_fetch_step_routes_to_fetch_queue_when_on(self, monkeypatch):
        step = {"id": "f", "type": "transform", "activity": "fetch_cqt_sources",
                "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=True,
                             fetch_task_queue="agentops-fetch")
        assert rec.calls[-1]["task_queue"] == "agentops-fetch"

    def test_generic_non_fetch_step_routes_to_none(self, monkeypatch):
        step = {"id": "t", "type": "transform", "activity": "transform_x",
                "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=True,
                             fetch_task_queue="agentops-fetch")
        assert rec.calls[-1]["task_queue"] is None

    def test_route_fetch_off_never_routes_even_for_fetch_step(self, monkeypatch):
        # Pre-patch replay path: route_fetch False → task_queue=None always.
        step = {"id": "f", "type": "transform", "activity": "fetch_cqt_sources",
                "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=False,
                             fetch_task_queue="agentops-fetch")
        assert rec.calls[-1]["task_queue"] is None

    def test_ai_generated_fetch_step_routes_to_fetch_queue(self, monkeypatch):
        step = {"id": "f", "type": "ai_generated",
                "config": {"fetch": {"data": []}}, "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=True,
                             fetch_task_queue="agentops-fetch")
        # The run_agent_spec dispatch must carry the fetch queue.
        run_calls = [c for c in rec.calls if c["name"] == "run_agent_spec"]
        assert run_calls and run_calls[-1]["task_queue"] == "agentops-fetch"

    def test_ai_generated_non_fetch_step_routes_to_none(self, monkeypatch):
        step = {"id": "g", "type": "ai_generated", "config": {}, "inputs": {}}
        ctl, rec = _run_step(monkeypatch, step, route_fetch=True,
                             fetch_task_queue="agentops-fetch")
        run_calls = [c for c in rec.calls if c["name"] == "run_agent_spec"]
        assert run_calls and run_calls[-1]["task_queue"] is None


# ── INTEGRATION: real WorkflowEnvironment with two task-queued workers ───────
def _fetch_routing_steps() -> list[dict]:
    # One fetch step (routed to the fetch queue) + one generic step (default queue).
    return [
        {"id": "f", "type": "transform", "activity": "fetch_cqt_sources",
         "depends_on": [], "inputs": {}},
        {"id": "t", "type": "transform", "activity": "plain_transform",
         "depends_on": ["f"], "inputs": {"x": "${f.queue}"}},
    ]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_fetch_step_runs_on_fetch_queue_two_workers():
    """REAL WorkflowEnvironment with TWO workers on TWO task queues. The default
    worker serves control activities + the generic step; a SECOND worker on the
    fetch queue serves ``fetch_cqt_sources``. With routing ON the workflow body
    dispatches the fetch step to the fetch queue → the per-queue marker proves it
    ran THERE (and the generic step ran on the default queue)."""
    from temporalio import activity
    from temporalio.worker import Worker
    from services.runtime.workflow import RunWorkflow
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"temporalio testing unavailable: {exc}")

    FETCH_Q = "tq-fetch-routing"
    ran_on: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # Stamp the effective fetch queue onto the def, exactly like the real
        # load_workflow_def activity does (so the body routes to it).
        return {"id": workflow_def_id, "steps": _fetch_routing_steps(),
                "_fetch_task_queue": FETCH_Q}

    # The SAME-named fetch activity is registered on BOTH workers but records WHICH
    # queue served it via the activity's own task_queue from activity.info().
    @activity.defn(name="fetch_cqt_sources")
    async def _fetch_default(payload: dict) -> dict:
        ran_on["f"] = "default"
        return {"queue": "default"}

    @activity.defn(name="fetch_cqt_sources")
    async def _fetch_on_fetch_q(payload: dict) -> dict:
        ran_on["f"] = "fetch"
        return {"queue": "fetch"}

    @activity.defn(name="plain_transform")
    async def _plain(payload: dict) -> dict:
        ran_on["t"] = "default"
        return {"ok": True}

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        # Default worker: control activities + generic transform + a default-queue
        # copy of the fetch activity (which must NOT be the one that runs).
        async with Worker(
            env.client, task_queue="agentops-default",
            workflows=[RunWorkflow],
            activities=[_load, _fetch_default, _plain, _srs],
        ), Worker(
            # Fetch worker: ONLY the fetch activity, on the dedicated fetch queue.
            env.client, task_queue=FETCH_Q,
            activities=[_fetch_on_fetch_q],
        ):
            result = await env.client.execute_workflow(
                RunWorkflow.run, args=["run-fq-1", "wf-fq", {}],
                id="run-fq-1", task_queue="agentops-default",
            )

    # The fetch step ran on the FETCH queue (routed there), the generic step on the
    # default queue.
    assert result["f"]["queue"] == "fetch", result
    assert ran_on.get("f") == "fetch", ran_on
    assert ran_on.get("t") == "default", ran_on
