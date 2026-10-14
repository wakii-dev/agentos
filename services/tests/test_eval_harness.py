"""Tests for eval harness, grounding verifier, and finance validators."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.grounding import (
    Claim,
    ClaimVerificationResult,
    extract_atomic_claims,
    verify_against_fact_pack,
)
from services.runtime.ai.eval.harness import EvalCase, EvalHarness, EvalResult
from services.runtime.ai.eval.finance_validators import finance_narrative_validator

CORPUS_DIR = Path(__file__).resolve().parent / "eval_corpus" / "finance"


# ── 1. Harness basic flow ───────────────────────────────────────────────────


class TestHarnessBasicFlow:
    def test_add_run_summary(self):
        harness = EvalHarness(domain="test")
        case = EvalCase(
            case_id="t1", domain="test", feature="echo",
            input_payload={"msg": "hi"}, expected={"echo": "hi"},
        )
        harness.add_case(case)
        harness.add_validator("echo", lambda c, out: EvalResult(
            case_id=c.case_id, passed=(out == c.expected["echo"]), score=1.0 if out == c.expected["echo"] else 0.0,
        ))
        results = harness.run(lambda c: c.expected["echo"])
        assert len(results) == 1
        assert results[0].passed is True
        summary = harness.summary(results)
        assert summary["total"] == 1
        assert summary["passed"] == 1
        assert summary["grounding_violation_rate"] == 0.0

    def test_missing_validator(self):
        harness = EvalHarness(domain="test")
        case = EvalCase(case_id="t2", domain="test", feature="unknown", input_payload={}, expected={})
        harness.add_case(case)
        results = harness.run(lambda c: "x")
        assert results[0].passed is False
        assert "no validator" in results[0].errors[0]

    def test_domain_filter(self):
        harness = EvalHarness(domain="finance")
        case_other = EvalCase(case_id="t3", domain="other", feature="x", input_payload={}, expected={})
        case_fin = EvalCase(case_id="t4", domain="finance", feature="x", input_payload={}, expected={})
        harness.add_case(case_other)
        harness.add_case(case_fin)
        harness.add_validator("x", lambda c, o: EvalResult(case_id=c.case_id, passed=True, score=1.0))
        results = harness.run(lambda c: "")
        assert len(results) == 1
        assert results[0].case_id == "t4"

    def test_exception_in_llm_caller(self):
        harness = EvalHarness(domain="test")
        case = EvalCase(case_id="t5", domain="test", feature="x", input_payload={}, expected={})
        harness.add_case(case)
        harness.add_validator("x", lambda c, o: EvalResult(case_id=c.case_id, passed=True, score=1.0))
        results = harness.run(lambda c: (_ for _ in ()).throw(RuntimeError("boom")))
        assert results[0].passed is False
        assert "boom" in results[0].errors[0]


# ── 2. Atomic claims extraction ─────────────────────────────────────────────


class TestAtomicClaims:
    def test_vietnamese_number_format(self):
        text = "Tổng chênh lệch 1.500.000 đ tại 3 cửa hàng"
        claims = extract_atomic_claims(text)
        values = [c.value for c in claims]
        assert "1.500.000" in values
        assert "3" in values

    def test_percentage(self):
        text = "Tỷ lệ sai lệch 5% so với kỳ trước"
        claims = extract_atomic_claims(text)
        values = [c.value for c in claims]
        assert "5%" in values

    def test_rank_pattern(self):
        text = "Đứng top-3 về mức chênh lệch"
        claims = extract_atomic_claims(text)
        values = [c.value for c in claims]
        assert "top-3" in values

    def test_multiple_numbers(self):
        text = "Phát hiện 17 bất thường, tổng 8.750.000 đ, lớn nhất 4.200.000 đ"
        claims = extract_atomic_claims(text)
        values = [c.value for c in claims]
        assert "17" in values
        assert "8.750.000" in values
        assert "4.200.000" in values

    def test_no_duplicates(self):
        text = "Số 1.500.000 xuất hiện 2 lần: 1.500.000 đ"
        claims = extract_atomic_claims(text)
        values = [c.value for c in claims]
        assert values.count("1.500.000") == 1


# ── 3. Verify against fact_pack ──────────────────────────────────────────────


class TestFactPackVerification:
    def test_grounded_narrative_passes(self):
        fact_pack = {"totals": {"delta_amount": 1500000, "anomaly_count": 5}}
        claims = [
            Claim(kind="numeric", value="1.500.000"),
            Claim(kind="numeric", value="5"),
        ]
        result = verify_against_fact_pack(claims, fact_pack)
        assert result.grounded_count == 2
        assert len(result.ungrounded) == 0
        assert result.violation_rate == 0.0

    def test_ungrounded_fails(self):
        fact_pack = {"totals": {"delta_amount": 1500000}}
        claims = [
            Claim(kind="numeric", value="1.500.000"),
            Claim(kind="numeric", value="9.999.999"),  # fabricated
        ]
        result = verify_against_fact_pack(claims, fact_pack)
        assert result.grounded_count == 1
        assert len(result.ungrounded) == 1
        assert result.ungrounded[0].value == "9.999.999"
        assert result.violation_rate == 0.5

    def test_nested_fact_pack(self):
        fact_pack = {
            "top_items": [
                {"category": "revenue_gap", "amount": 800000},
                {"category": "cost_mismatch", "amount": 400000},
            ]
        }
        claims = [Claim(kind="numeric", value="800.000"), Claim(kind="numeric", value="400.000")]
        result = verify_against_fact_pack(claims, fact_pack)
        assert result.grounded_count == 2


# ── 4. Finance R5 validator ──────────────────────────────────────────────────


class TestFinanceValidator:
    def _make_case(self, fact_pack: dict, expected: dict) -> EvalCase:
        return EvalCase(
            case_id="test_val", domain="finance", feature="r5_summary",
            input_payload={}, expected=expected, fact_pack=fact_pack,
        )

    def test_golden_case_passes(self):
        fact_pack = {"totals": {"delta_amount": 1250000, "anomaly_count": 17}, "thresholds": {"critical": 1000000}}
        expected = {"min_word_count": 5, "max_word_count": 200, "must_mention": ["1.250.000", "17"], "must_recommend_from": ["review_gap_items"]}
        narrative = "Tổng hợp: 17 chênh lệch, tổng 1.250.000 đ vượt critical 1.000.000. Đề xuất review_gap_items."
        case = self._make_case(fact_pack, expected)
        result = finance_narrative_validator(case, narrative)
        assert result.passed is True
        assert result.grounding_violation is False

    def test_fabricated_number_fails(self):
        fact_pack = {"totals": {"delta_amount": 750000, "anomaly_count": 9}}
        expected = {"min_word_count": 5, "max_word_count": 200, "must_mention": ["750.000", "9"], "must_recommend_from": ["review_gap_items"]}
        # LLM fabricates 3.200.000 and 5.600.000 which are NOT in fact_pack
        narrative = "Phát hiện 9 chênh lệch, tổng 750.000 đ. Thêm khoản 3.200.000 đ và 5.600.000 đ chưa giải trình. Cần review_gap_items."
        case = self._make_case(fact_pack, expected)
        result = finance_narrative_validator(case, narrative)
        assert result.grounding_violation is True
        assert result.passed is False

    def test_missing_must_mention(self):
        fact_pack = {"totals": {"delta_amount": 500000}}
        expected = {"min_word_count": 5, "max_word_count": 200, "must_mention": ["500.000", "10"], "must_recommend_from": []}
        narrative = "Tổng chênh lệch 500.000 đ. Không có vấn đề nghiêm trọng."
        case = self._make_case(fact_pack, expected)
        result = finance_narrative_validator(case, narrative)
        assert result.passed is False
        assert any("must_mention: 10" in e for e in result.errors)

    def test_word_count_too_short(self):
        fact_pack = {"totals": {"delta_amount": 100000}}
        expected = {"min_word_count": 50, "max_word_count": 200, "must_mention": [], "must_recommend_from": []}
        narrative = "OK."
        case = self._make_case(fact_pack, expected)
        result = finance_narrative_validator(case, narrative)
        assert result.passed is False
        assert any("word_count" in e for e in result.errors)


# ── 5. End-to-end corpus run with mock LLM ──────────────────────────────────


class TestCorpusEndToEnd:
    @pytest.fixture
    def r4_cases(self) -> list[dict]:
        with open(CORPUS_DIR / "r4_anomaly_cases.json") as f:
            return json.load(f)

    @pytest.fixture
    def r5_cases(self) -> list[dict]:
        with open(CORPUS_DIR / "r5_summary_cases.json") as f:
            return json.load(f)

    def _run_corpus(self, raw_cases: list[dict]) -> dict:
        harness = EvalHarness(domain="finance")
        harness.add_validator("r4_anomaly", finance_narrative_validator)
        harness.add_validator("r5_summary", finance_narrative_validator)

        mock_responses: dict[str, str] = {}
        for raw in raw_cases:
            case = EvalCase(
                case_id=raw["case_id"], domain=raw["domain"], feature=raw["feature"],
                input_payload=raw["input_payload"], expected=raw["expected"],
                fact_pack=raw.get("fact_pack"), description=raw.get("description", ""),
            )
            harness.add_case(case)
            if "mock_response" in raw:
                mock_responses[raw["case_id"]] = raw["mock_response"]

        results = harness.run(lambda c: mock_responses.get(c.case_id, ""))
        return harness.summary(results)

    def test_r4_corpus(self, r4_cases):
        summary = self._run_corpus(r4_cases)
        assert summary["total"] == 5
        # 4 golden pass, 1 fabricated fails
        assert summary["passed"] >= 4
        assert summary["grounding_violation_rate"] > 0  # fabricated case triggers violation

    def test_r5_corpus(self, r5_cases):
        summary = self._run_corpus(r5_cases)
        assert summary["total"] == 6
        # 5 golden pass, 1 fabricated fails
        assert summary["passed"] >= 5
        assert summary["grounding_violation_rate"] > 0

    def test_combined_corpus(self, r4_cases, r5_cases):
        all_cases = r4_cases + r5_cases
        summary = self._run_corpus(all_cases)
        assert summary["total"] == 11
        assert summary["passed"] >= 9
        # Grounding violation rate should be > 0 (2 fabricated cases out of 11)
        assert summary["grounding_violation_rate"] > 0
        assert summary["avg_score"] > 0.5
