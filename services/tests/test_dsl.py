"""Tests for the DSL loader."""
from __future__ import annotations

from pathlib import Path

from services.runtime import load_workflow

ROOT = Path(__file__).resolve().parents[2]


def test_load_tax_template():
    wf = load_workflow(ROOT / "templates" / "finance.tax_reconciliation.v1.json")
    assert wf.id == "finance.tax_reconciliation.v1"
    step_ids = [s.id for s in wf.steps]
    assert "transform_cqt" in step_ids
    assert "reconcile" in step_ids
    assert "resubmit_approval" in step_ids
    approval = next(s for s in wf.steps if s.type == "approval")
    assert approval.approver_role == "finance.approver"
    assert approval.on_approve is not None
    assert approval.on_approve.activity == "resubmit_invoices"
