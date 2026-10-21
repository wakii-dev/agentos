"""TD-0390 — the spec-run producer threads ``worker_id`` into the op context.

``operations/extract.py::_metadata`` attributes its AI-invocation audit row with
``ctx.extra["worker_id"]``; the only producer (``run_skill_spec_exec``) used to set
``run_id``/``step_id``/``store`` but never ``worker_id``, so the key was always
dropped from the metadata.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.operations import extract
from services.runtime.operations.base import OpContext
from services.runtime.specs import interpreter as interpreter_module
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.run_skill_spec_exec import execute_skill_spec_step


class _Captured(Exception):
    pass


def test_spec_run_extract_metadata_carries_worker_id(monkeypatch):
    seen: dict = {}

    async def capture(self, skill_spec, inputs, *, workspace=None, extra=None):
        seen.update(extra or {})
        raise _Captured

    monkeypatch.setattr(interpreter_module.Interpreter, "run_skill_spec", capture)
    spec = {"skill_id": "doc_reader", "operations": []}
    with pytest.raises(_Captured):
        asyncio.run(execute_skill_spec_step(
            spec, {}, run_id="run-1", step_id="step_extract", store=None,
            persist=False, tenant_id="tenant-a",
        ))

    assert seen["worker_id"] == "doc_reader"
    meta = extract._metadata(
        OpContext(expr=ExprEngine(), extra=seen),
        preflight_tokens=10, limit=100, redaction_report={"skipped": True},
    )
    assert meta["worker_id"] == "doc_reader"
    assert meta["run_id"] == "run-1"
    assert meta["step_id"] == "step_extract"
