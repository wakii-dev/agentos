"""Tests for EU AI Act high-risk controls evaluation."""

import pytest

from services.runtime.eu_ai_act.high_risk_controls import (
    ALL_CONTROLS,
    ControlEvidence,
    evaluate_all_controls,
    evaluate_accuracy_robustness_cybersecurity,
    evaluate_data_governance,
    evaluate_human_oversight,
    evaluate_record_keeping,
    evaluate_risk_management,
    evaluate_technical_documentation,
    evaluate_transparency,
)


class TestRiskManagement:
    """Article 9 — Risk management system."""

    def test_returns_control_evidence(self):
        result = evaluate_risk_management("finance.tax_reconciliation.v2")
        assert isinstance(result, ControlEvidence)
        assert result.control_id == "art9_risk_management"

    def test_conforming_when_docs_exist(self):
        result = evaluate_risk_management("finance.tax_reconciliation.v2")
        # risk-register.md and ai-policy.md exist in this repo
        assert result.status == "conforming"
        assert len(result.evidence_refs) >= 2


class TestDataGovernance:
    """Article 10 — Data and data governance."""

    def test_conforming_for_existing_template(self):
        result = evaluate_data_governance("finance.tax_reconciliation.v2")
        assert result.status in ("conforming", "partial")
        assert result.control_id == "art10_data_governance"

    def test_gap_for_nonexistent_template(self):
        result = evaluate_data_governance("nonexistent.workflow.v1")
        assert result.status in ("partial", "gap")
        assert any("not found" in g for g in result.gaps)


class TestTechnicalDocumentation:
    """Article 11 — Technical documentation."""

    def test_gap_before_generation(self):
        result = evaluate_technical_documentation("finance.tax_reconciliation.v2")
        # Tech doc may not exist yet until generate-tech-doc.py runs
        assert result.control_id == "art11_technical_documentation"
        assert isinstance(result.gaps, list)


class TestRecordKeeping:
    """Article 12 — Record-keeping."""

    def test_conforming_with_observability(self):
        result = evaluate_record_keeping("finance.tax_reconciliation.v2")
        assert result.status == "conforming"
        assert any("worker_observability" in r for r in result.evidence_refs)


class TestTransparency:
    """Article 13 — Transparency to deployers."""

    def test_returns_evidence(self):
        result = evaluate_transparency("finance.tax_reconciliation.v2")
        assert result.control_id == "art13_transparency"


class TestHumanOversight:
    """Article 14 — Human oversight."""

    def test_conforming_with_hitl_bus(self):
        result = evaluate_human_oversight("finance.tax_reconciliation.v2")
        assert result.control_id == "art14_human_oversight"
        # bus.py exists
        assert result.status in ("conforming", "partial")


class TestAccuracyRobustness:
    """Article 15 — Accuracy, robustness and cybersecurity."""

    def test_conforming_with_security_docs(self):
        result = evaluate_accuracy_robustness_cybersecurity("finance.tax_reconciliation.v2")
        assert result.status == "conforming"
        assert len(result.evidence_refs) >= 2


class TestEvaluateAll:
    """Integration: evaluate all controls."""

    def test_returns_7_controls(self):
        results = evaluate_all_controls("finance.tax_reconciliation.v2")
        assert len(results) == 7

    def test_all_have_control_id(self):
        results = evaluate_all_controls("finance.tax_reconciliation.v2")
        for r in results:
            assert r.control_id
            assert r.control_name

    def test_registry_has_7_entries(self):
        assert len(ALL_CONTROLS) == 7
