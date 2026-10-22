"""Tests for the GROUNDED analyze-phase confidence (UX-trust fix).

The "Độ tin cậy" badge must reflect the ACTUAL extracted result, not the LLM's
free-floating self-report. ``submit_analysis`` makes the model emit a ``confidence``
gut-feel that read **20%** for uc10 even though the extraction was faithful, and a
sub-0.6 self-score wrongly triggered the "switch to manual mode" recommendation.

These tests pin the contract:
  * a faithful uc10-like analysis (sources detected + buildable op-chain) → HIGH
    (≥0.7), regardless of a low LLM self-score;
  * a genuinely thin analysis (no sources, no concrete ops) → LOW, regardless of a
    high LLM self-score;
  * the analyzer DEMOTES the self-score (``llm_self_confidence``), surfaces the
    grounded number (``grounded_confidence`` AND the canonical ``confidence``), and
    gates the manual-mode fallback on the GROUNDED score.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.analysis_confidence import grounded_analyze_confidence
from services.runtime.ai.job_analyzer import analyze_requirement


def _uc10_like_analysis(self_score: float) -> dict:
    """A faithful, buildable analysis the LLM happens to self-report ``self_score`` on.

    Two named input sources + a concrete 4-op chain (fetch→merge→reconcile→report),
    each op carrying explicit params, plus process structure. This is exactly the
    shape that read 20% from the model yet is completely buildable.
    """
    return {
        "domain_detected": "finance",
        "confidence": self_score,
        "data_sources": [
            {"name": "Portal đối soát", "type": "api", "role": "input", "description": "x"},
            {"name": "File Bravo", "type": "file", "role": "input", "description": "y"},
        ],
        "detailed_operations": [
            {"kind": "fetch", "description": "tải", "params_sketch": {"source": "portal"}},
            {"kind": "merge", "description": "gộp", "params_sketch": {"mode": "concat"}},
            {"kind": "reconcile", "description": "đối soát", "params_sketch": {"key": "id"}},
            {"kind": "report", "description": "báo cáo", "params_sketch": {"format": "xlsx"}},
        ],
        "business_rules": [
            {"id": "BR-01", "condition": "c1", "action": "a1", "priority": 1},
            {"id": "BR-02", "condition": "c2", "action": "a2", "priority": 2},
        ],
        "decision_points": [{"id": "DP-01", "condition": "khớp?", "branches": ["a", "b"]}],
        "human_gates": [
            {"role": "Kế toán trưởng", "trigger": "xong", "required_action": "duyệt"}
        ],
        "summary": "Đối soát.",
    }


# ── Pure formula: faithful reads HIGH, thin reads LOW ────────────────────────


class TestGroundedFormula:
    def test_uc10_faithful_reads_high_despite_low_self_score(self):
        """uc10's self-score was 0.20 — grounded must be HIGH (≥0.7), not 0.20."""
        grounded = grounded_analyze_confidence(_uc10_like_analysis(0.20))
        assert grounded >= 0.7, grounded
        # And specifically NOT the LLM gut-feel.
        assert grounded != pytest.approx(0.20)

    def test_thin_analysis_reads_low_despite_high_self_score(self):
        """No sources, no concrete ops → LOW, even if the model claimed 0.85."""
        thin = {
            "confidence": 0.85,
            "data_sources": [],
            "detailed_operations": [],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
        }
        assert grounded_analyze_confidence(thin) < 0.6

    def test_vague_op_without_registry_kind_is_not_buildable(self):
        """A bare 'normalize' label (not a registry verb) + no source → thin → LOW."""
        vague = {
            "confidence": 0.7,
            "data_sources": [],
            "detailed_operations": [{"kind": "normalize", "description": "làm sạch"}],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
        }
        assert grounded_analyze_confidence(vague) < 0.6

    def test_one_concrete_op_clears_the_go_manual_floor(self):
        """A single concrete op is partially grounded — keep it out of the red tier."""
        one_op = {
            "confidence": 0.2,
            "data_sources": [],
            "detailed_operations": [
                {"kind": "reconcile", "params_sketch": {"key": "id"}}
            ],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
        }
        assert grounded_analyze_confidence(one_op) >= 0.6

    def test_named_sources_without_ops_reads_low_not_floored(self):
        """A source-with-no-op is the START of a chain, not a buildable one. It is NOT
        floored — it computes its natural (lower) score and reads LOW so the manual-mode
        recommendation fires honestly when no executable work was extracted yet."""
        srcs_only = {
            "confidence": 0.95,  # model over-confident
            "data_sources": [
                {"name": "Hệ thống A", "type": "file", "description": "x"},
            ],
            "detailed_operations": [],
            "business_rules": [{"id": "BR-01"}, {"id": "BR-02"}],
            "decision_points": [],
            "human_gates": [{"role": "QL"}],
        }
        g = grounded_analyze_confidence(srcs_only)
        assert g < 0.6, g  # no ops → not buildable yet → low

    def test_buildable_chain_with_ops_is_floored_above_red(self):
        """The op-gated floor: as soon as there is ≥1 concrete op the extraction is
        buildable and reads at least the grounded floor (out of the red tier)."""
        one_op = {
            "confidence": 0.2,
            "data_sources": [],
            "detailed_operations": [{"kind": "merge", "params_sketch": {"mode": "concat"}}],
            "business_rules": [],
            "decision_points": [],
            "human_gates": [],
        }
        assert grounded_analyze_confidence(one_op) >= 0.6

    def test_pure_and_deterministic(self):
        a = _uc10_like_analysis(0.20)
        assert grounded_analyze_confidence(a) == grounded_analyze_confidence(a)

    def test_handles_malformed_input(self):
        assert grounded_analyze_confidence({}) == 0.0
        assert grounded_analyze_confidence(None) == 0.0  # type: ignore[arg-type]
        # ops that aren't dicts must not crash the scorer
        assert grounded_analyze_confidence(
            {"data_sources": ["not-a-dict"], "detailed_operations": ["x", 5]}
        ) == 0.0


# ── Wiring: the analyzer demotes the self-score + drives the fallback off grounded ──


class TestAnalyzerWiring:
    @pytest.fixture(autouse=True)
    def _mock_env(self, monkeypatch):
        monkeypatch.setenv("LLM_MOCK", "0")  # exercise the real (non-mock) path

    def test_faithful_low_self_score_no_longer_offers_manual(self, monkeypatch):
        """The root bug: a faithful analysis the LLM self-scored at 0.20 must NOT
        trip the go-manual fallback, and the headline confidence must read HIGH."""
        import services.runtime.ai.job_analyzer as ja

        # Each op quotes the person's words (op grounding gate: an unquoted op is dropped).
        text = "Tải dữ liệu từ portal, gộp hai nguồn, đối soát theo mã, xuất báo cáo."
        quoted = _uc10_like_analysis(0.20)
        for op, quote in zip(quoted["detailed_operations"], [
                "Tải dữ liệu từ portal", "gộp hai nguồn", "đối soát theo mã", "xuất báo cáo"]):
            op["quote"] = quote
        monkeypatch.setattr(ja, "_call_llm", lambda *a, **k: quoted)
        result = ja.analyze_requirement(text, llm=object(), mock=False)
        assert result["ok"] is True, result.get("error")
        data = result["data"]
        analysis = data["analysis"]
        # Headline now grounded + HIGH.
        assert analysis["confidence"] >= 0.7
        assert analysis["grounded_confidence"] >= 0.7
        # The raw LLM gut-feel is preserved for audit, but DEMOTED.
        assert analysis["llm_self_confidence"] == pytest.approx(0.20)
        # No spurious go-manual recommendation.
        assert data.get("fallback_offered") is not True

    def test_thin_result_still_offers_manual(self, monkeypatch):
        """Honest low end: a genuinely thin extraction (even if the model claimed a
        high self-score) reads low and STILL offers manual mode."""
        import services.runtime.ai.job_analyzer as ja

        monkeypatch.setattr(
            ja, "_call_llm",
            lambda *a, **k: {
                "domain_detected": "unknown",
                "confidence": 0.9,  # model over-confident
                "summary": "x",
            },
        )
        result = ja.analyze_requirement("asdf", llm=object(), mock=False)
        assert result["ok"] is True, result.get("error")
        data = result["data"]
        assert data["analysis"]["confidence"] < 0.6
        assert data["analysis"]["llm_self_confidence"] == pytest.approx(0.9)
        assert data.get("fallback_offered") is True
        assert data.get("fallback_type") == "guided_form"
