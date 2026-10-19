from __future__ import annotations

import asyncio
from types import SimpleNamespace

from services.runtime.specs.run_skill_spec_exec import (
    WorkerStepExecution,
    execute_skill_spec_step,
    execute_skill_spec_step_detailed,
)


def _install_interpreter_result(monkeypatch):
    live_frame = object()

    async def run(self, spec, inputs, **kwargs):
        return SimpleNamespace(
            outputs={"rows": [1]}, warnings=[], trace=[],
            op_outputs={"reconcile_1": live_frame},
        )

    monkeypatch.setattr(
        "services.runtime.specs.interpreter.Interpreter.run_skill_spec", run
    )
    return live_frame


def test_existing_entrypoint_keeps_public_dict_contract(monkeypatch):
    _install_interpreter_result(monkeypatch)
    output = asyncio.run(execute_skill_spec_step(
        {"skill_id": "skill", "operations": []}, {},
        run_id="run", step_id="step", store=None, persist=False,
    ))
    assert output == {"rows": [1]}
    assert isinstance(output, dict)


def test_detailed_entrypoint_exposes_live_op_outputs_without_second_execution(monkeypatch):
    live_frame = _install_interpreter_result(monkeypatch)
    operations = [{"id": "reconcile_1", "kind": "reconcile"}]
    result = asyncio.run(execute_skill_spec_step_detailed(
        {"skill_id": "skill", "operations": operations}, {},
        run_id="run", step_id="step", store=None, persist=False,
    ))
    assert isinstance(result, WorkerStepExecution)
    assert result.outputs == {"rows": [1]}
    assert result.operations == tuple(operations)
    assert result.op_outputs["reconcile_1"] is live_frame
