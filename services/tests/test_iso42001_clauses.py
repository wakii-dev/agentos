"""Tests for ISO 42001 clause evidence collectors."""

from __future__ import annotations

import datetime

from services.iso42001.operations import (
    ALL_CLAUSES,
    collect_all_evidence,
)
from services.iso42001.operations.clause_4_context import collect_evidence as c4
from services.iso42001.operations.clause_5_leadership import collect_evidence as c5
from services.iso42001.operations.clause_6_planning import collect_evidence as c6
from services.iso42001.operations.clause_7_support import collect_evidence as c7
from services.iso42001.operations.clause_8_operation import collect_evidence as c8
from services.iso42001.operations.clause_9_performance import collect_evidence as c9
from services.iso42001.operations.clause_10_improvement import collect_evidence as c10
from services.iso42001.operations.clause_a_controls import collect_evidence as ca
from services.iso42001.operations.clause_b_metadata import collect_evidence as cb


class TestClauseEvidenceStructure:
    """Each clause collector must return a well-formed evidence dict."""

    def _assert_evidence_shape(self, evidence: dict) -> None:
        assert "timestamp" in evidence
        assert "evidence_type" in evidence
        assert "source" in evidence
        assert "status" in evidence
        assert evidence["status"] in ("conforming", "gap")
        assert "details" in evidence
        # Timestamp must be valid ISO format
        datetime.datetime.fromisoformat(evidence["timestamp"])

    def test_clause_4_context(self):
        self._assert_evidence_shape(c4())

    def test_clause_5_leadership(self):
        self._assert_evidence_shape(c5())

    def test_clause_6_planning(self):
        self._assert_evidence_shape(c6())

    def test_clause_7_support(self):
        self._assert_evidence_shape(c7())

    def test_clause_8_operation(self):
        self._assert_evidence_shape(c8())

    def test_clause_9_performance(self):
        self._assert_evidence_shape(c9())

    def test_clause_10_improvement(self):
        self._assert_evidence_shape(c10())

    def test_clause_a_controls(self):
        self._assert_evidence_shape(ca())

    def test_clause_b_metadata(self):
        self._assert_evidence_shape(cb())


class TestCollectAll:
    """Test the aggregate collector."""

    def test_collect_all_returns_9_clauses(self):
        results = collect_all_evidence()
        assert len(results) == 9

    def test_each_result_has_clause_id(self):
        results = collect_all_evidence()
        for r in results:
            assert "clause_id" in r
            assert r["clause_id"].startswith("clause_")

    def test_all_clauses_registered(self):
        assert len(ALL_CLAUSES) == 9


class TestSelfAssessment:
    """Test the self-assessment scoring."""

    def test_phase1_assessment(self):
        from services.iso42001.self_assess import run_assessment

        result = run_assessment(phase=1)
        assert "score_pct" in result
        assert 0 <= result["score_pct"] <= 100
        assert result["phase"] == 1

    def test_phase2_assessment(self):
        from services.iso42001.self_assess import run_assessment

        result = run_assessment(phase=2)
        assert result["phase"] == 2
        assert result["total"] > 9  # 9 clauses + phase 2 checks
