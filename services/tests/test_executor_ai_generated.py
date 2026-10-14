"""Executor `ai_generated` step-type wiring (agent-fidelity spec, R-03 / P1).

Verifies the executor branch runs an agent_spec through the interpreter and
exposes its outputs to ctx.vars, and that it fails-closed. Calls the method on a
bare Executor instance with stub step/ctx (the method only touches
step.config/inputs/id and ctx.vars/workspace/run_id), so no Store is needed.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from services.runtime.executor import Executor

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_agent_spec.json"


def _spec() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _files() -> list[pd.DataFrame]:
    return [
        pd.DataFrame(
            {
                "txn_id": [f"T{i}a", f"T{i}b"],
                "amount": ["10.00", "20.00"],
                "status": ["OK", "OK"],
                "Ngày": ["01/02/2026", "02/02/2026"],
            }
        )
        for i in range(6)
    ]


def _bare_executor() -> Executor:
    return Executor.__new__(Executor)  # skip __init__ (no Store needed)


def test_ai_generated_step_runs_spec():
    ex = _bare_executor()
    step = SimpleNamespace(
        id="an_khoa", config={"agent_spec": _spec()},
        inputs={"cqt_files": "${cqt_files}"},
    )
    ctx = SimpleNamespace(vars={"cqt_files": _files()}, workspace=None, run_id="r1")
    outputs = asyncio.run(ex._run_ai_generated_step(step, ctx))
    out = outputs["cqt_clean"]
    assert isinstance(out, pd.DataFrame)
    assert set(out.columns) == {"txn_id", "amount", "txn_date", "status"}
    assert len(out) == 12  # 6 files x 2 clean rows


def test_ai_generated_missing_spec_raises():
    ex = _bare_executor()
    step = SimpleNamespace(id="bad", config={}, inputs={})
    ctx = SimpleNamespace(vars={}, workspace=None, run_id="r1")
    with pytest.raises(ValueError):
        asyncio.run(ex._run_ai_generated_step(step, ctx))


def test_ai_generated_invalid_spec_fails_closed():
    ex = _bare_executor()
    spec = _spec()
    spec["operations"][0]["kind"] = "frobnicate"  # invalid -> validator rejects
    step = SimpleNamespace(id="an_khoa", config={"agent_spec": spec},
                           inputs={"cqt_files": "${cqt_files}"})
    ctx = SimpleNamespace(vars={"cqt_files": _files()}, workspace=None, run_id="r1")
    with pytest.raises(Exception):
        asyncio.run(ex._run_ai_generated_step(step, ctx))
