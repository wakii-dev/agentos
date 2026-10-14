"""Tests for EU AI Act risk classification engine."""

import pytest

from services.runtime.eu_ai_act.classifier import (
    ClassificationResult,
    RiskTier,
    classify_risk,
)


class TestUnacceptableRisk:
    """Article 5 — Prohibited practices."""

    def test_social_scoring_banned(self):
        result = classify_risk({"purpose": "social_scoring", "sector": "government"})
        assert result.tier == RiskTier.UNACCEPTABLE
        assert "social_scoring" in result.matched_indicators

    def test_realtime_biometric_public_banned(self):
        result = classify_risk({"purpose": "real_time_biometric_identification_public"})
        assert result.tier == RiskTier.UNACCEPTABLE

    def test_emotion_recognition_workplace_banned(self):
        result = classify_risk({"purpose": "emotion_recognition_workplace"})
        assert result.tier == RiskTier.UNACCEPTABLE

    def test_subliminal_manipulation_banned(self):
        result = classify_risk({"purpose": "subliminal_manipulation"})
        assert result.tier == RiskTier.UNACCEPTABLE

    def test_predictive_policing_individual_banned(self):
        result = classify_risk({"purpose": "predictive_policing_individual"})
        assert result.tier == RiskTier.UNACCEPTABLE

    def test_banned_requires_no_deployment(self):
        result = classify_risk({"purpose": "social_scoring"})
        assert "system_must_not_be_deployed" in result.required_controls


class TestHighRisk:
    """Annex III — High-risk sectors."""

    def test_hr_employment_high_risk(self):
        result = classify_risk({"purpose": "recruitment", "sector": "employment_hr"})
        assert result.tier == RiskTier.HIGH_RISK
        assert "risk_management_system" in result.required_controls

    def test_finance_creditworthiness_high_risk(self):
        result = classify_risk({"purpose": "scoring", "sector": "finance_creditworthiness"})
        assert result.tier == RiskTier.HIGH_RISK

    def test_critical_infrastructure_high_risk(self):
        result = classify_risk({"purpose": "monitoring", "sector": "critical_infrastructure"})
        assert result.tier == RiskTier.HIGH_RISK

    def test_education_high_risk(self):
        result = classify_risk({"purpose": "grading", "sector": "education_vocational_training"})
        assert result.tier == RiskTier.HIGH_RISK

    def test_law_enforcement_high_risk(self):
        result = classify_risk({"purpose": "profiling", "sector": "law_enforcement"})
        assert result.tier == RiskTier.HIGH_RISK

    def test_autonomous_finance_high_risk(self):
        result = classify_risk({
            "purpose": "tax_reconciliation",
            "sector": "finance",
            "autonomy_level": "autonomous",
        })
        assert result.tier == RiskTier.HIGH_RISK

    def test_high_risk_has_all_controls(self):
        result = classify_risk({"purpose": "scoring", "sector": "finance_creditworthiness"})
        assert len(result.required_controls) == 7
        assert "human_oversight" in result.required_controls
        assert "transparency_to_deployers" in result.required_controls


class TestLimitedRisk:
    """Article 50 — Transparency obligations."""

    def test_chatbot_limited_risk(self):
        result = classify_risk({
            "purpose": "customer_support",
            "sector": "retail",
            "interaction_type": "chatbot_interaction",
        })
        assert result.tier == RiskTier.LIMITED_RISK
        assert "transparency_disclosure" in result.required_controls

    def test_deepfake_limited_risk(self):
        result = classify_risk({
            "purpose": "content_creation",
            "sector": "media",
            "interaction_type": "deepfake_generation",
        })
        assert result.tier == RiskTier.LIMITED_RISK

    def test_ai_generated_content_limited_risk(self):
        result = classify_risk({
            "purpose": "report_generation",
            "sector": "retail",
            "generates_content": True,
        })
        assert result.tier == RiskTier.LIMITED_RISK
        assert "content_marking" in result.required_controls


class TestMinimalRisk:
    """Default — no specific obligations."""

    def test_simple_automation_minimal(self):
        result = classify_risk({
            "purpose": "data_formatting",
            "sector": "retail",
            "autonomy_level": "supervised",
        })
        assert result.tier == RiskTier.MINIMAL_RISK
        assert result.required_controls == []

    def test_internal_tool_minimal(self):
        result = classify_risk({"purpose": "file_conversion", "sector": "internal"})
        assert result.tier == RiskTier.MINIMAL_RISK

    def test_empty_metadata_minimal(self):
        result = classify_risk({})
        assert result.tier == RiskTier.MINIMAL_RISK


class TestEdgeCases:
    """Edge cases and priority ordering."""

    def test_unacceptable_takes_priority_over_high_risk(self):
        """If purpose matches both banned and high-risk sector, banned wins."""
        result = classify_risk({
            "purpose": "social_scoring",
            "sector": "law_enforcement",
        })
        assert result.tier == RiskTier.UNACCEPTABLE

    def test_high_risk_takes_priority_over_limited(self):
        """High-risk sector overrides limited-risk indicators."""
        result = classify_risk({
            "purpose": "chatbot_interaction",
            "sector": "employment_hr",
            "interaction_type": "chatbot_interaction",
        })
        assert result.tier == RiskTier.HIGH_RISK

    def test_result_is_dataclass(self):
        result = classify_risk({"purpose": "test"})
        assert isinstance(result, ClassificationResult)
        assert isinstance(result.tier, RiskTier)
