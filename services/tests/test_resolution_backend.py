from __future__ import annotations

import asyncio

from services.runtime.resolution_backend import CanonicalResolutionBackend


class _Repository:
    def __init__(self):
        self.completed = []
        self.failed = []

    def load_plan_seed(self, resolution_id):
        assert resolution_id == "res-1"
        return {
            "workflow_definition": {"steps": [
                {"id": "source", "type": "ai_generated", "depends_on": []},
                {"id": "producer", "type": "ai_generated", "depends_on": ["source"]},
                {"id": "sink", "type": "ai_generated", "depends_on": ["producer"]},
            ]},
            "producing_step_ids": ["producer"],
            "snapshot_variables": {
                "source": {"rows": [1]},
                "_unverified_corrections": [{"payload": {"value": "secret"}}],
            },
            "max_attempts": 4,
            "max_concurrency": 2,
        }

    def start_attempt(self, resolution_id, step_id):
        return {"attempt": 2, "run_id": "run-1", "workspace": ".", "tenant_id": "t-1"}

    def complete_attempt(self, resolution_id, step_id, attempt, outputs):
        self.completed.append((resolution_id, step_id, attempt, outputs))

    def fail_attempt(self, resolution_id, step_id, attempt, error_code):
        self.failed.append((resolution_id, step_id, attempt, error_code))

    def stage_step_projection(self, resolution_id, step_id, attempt,
                              operations, op_outputs):
        self.staged = (resolution_id, step_id, attempt, operations, op_outputs)

    def load_step_corrections(self, resolution_id, step_id):
        return []

    def publish(self, resolution_id, outputs):
        pass

    def fail_resolution(self, resolution_id, error_code):
        pass


def test_load_plan_freezes_only_closure_and_preserves_bounds():
    backend = CanonicalResolutionBackend(_Repository(), object())
    plan = backend.load_plan("res-1")
    assert [step["id"] for step in plan["steps"]] == ["producer", "sink"]
    assert plan["dependencies"] == {"producer": [], "sink": ["producer"]}
    assert plan["snapshot_variables"] == {"source": {"rows": [1]}}
    assert (plan["max_attempts"], plan["max_concurrency"]) == (4, 2)


def test_execute_uses_canonical_interpreter_without_original_row_persistence(monkeypatch):
    repository = _Repository()
    backend = CanonicalResolutionBackend(repository, object())
    calls = []

    async def fake_execute(spec, inputs, **kwargs):
        from services.runtime.specs.run_skill_spec_exec import WorkerStepExecution
        calls.append((spec, inputs, kwargs))
        return WorkerStepExecution(
            outputs={"result": 7, "_trace": [{"private": True}]},
            operations=({"id": "reconcile", "kind": "reconcile"},),
            op_outputs={"reconcile": "live-frame"},
        )

    monkeypatch.setattr(
        "services.runtime.specs.run_skill_spec_exec.execute_skill_spec_step_detailed", fake_execute
    )
    step = {
        "id": "producer", "type": "ai_generated", "inputs": {"rows": "${source.rows}"},
        "config": {"skill_spec": {"skill_id": "skill-1"}},
    }
    result = asyncio.run(backend.execute_step(
        "res-1", step, {"source": {"rows": [1]}}
    ))
    assert result == {"result": 7}
    assert calls[0][1] == {"rows": [1]}
    assert calls[0][2]["persist"] is False
    assert calls[0][2]["step_id"] == "res-1:producer"
    assert repository.completed == [("res-1", "producer", 2, {"result": 7})]
    assert repository.staged == (
        "res-1", "producer", 2,
        ({"id": "reconcile", "kind": "reconcile"},),
        {"reconcile": "live-frame"},
    )
    assert repository.failed == []


def test_execute_records_immutable_attempt_failure(monkeypatch):
    repository = _Repository()
    backend = CanonicalResolutionBackend(repository, object())

    async def fail(*args, **kwargs):
        raise ValueError("bad input")

    monkeypatch.setattr(
        "services.runtime.specs.run_skill_spec_exec.execute_skill_spec_step_detailed", fail
    )
    step = {"id": "producer", "type": "ai_generated", "config": {"skill_spec": {}}}
    try:
        asyncio.run(backend.execute_step("res-1", step, {}))
    except ValueError:
        pass
    else:
        raise AssertionError("execution failure must propagate")
    assert repository.completed == []
    assert repository.failed == [("res-1", "producer", 2, "ValueError")]
