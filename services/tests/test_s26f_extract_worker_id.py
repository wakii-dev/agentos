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


def test_extract_metadata_passes_the_m1_dataset_gate():
    """E2E-3 on kind: ticket-poll runs of W1-01 failed in ``extract_fields`` with
    ``M1 synthetic-only mode: dataset_kind=None`` — the op called LLMService directly
    without the dataset kind the gateway stamps."""
    from services.runtime.ai.dataset_gate import verify_synthetic_dataset

    meta = extract._metadata(OpContext(expr=ExprEngine(), extra={"tenant_id": "t"}),
                             preflight_tokens=1, limit=10, redaction_report={})
    assert meta["dataset_kind"] == "synthetic"
    verify_synthetic_dataset(meta, tenant_id=None)  # does not raise
    demo = extract._metadata(OpContext(expr=ExprEngine(), extra={"dataset_kind": "demo"}),
                             preflight_tokens=1, limit=10, redaction_report={})
    assert demo["dataset_kind"] == "demo"
