"""EU AI Act Risk Classification Engine.

Implements the 4-tier risk classification per EU AI Act (Regulation 2024/1689):
- Unacceptable (Article 5): Banned practices
- High-Risk (Annex III): Sectors requiring conformity assessment
- Limited Risk (Article 50): Transparency obligations
- Minimal Risk: No specific obligations beyond voluntary codes
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RiskTier(str, Enum):
    """EU AI Act 4-tier risk classification."""

    UNACCEPTABLE = "unacceptable"
    HIGH_RISK = "high_risk"
    LIMITED_RISK = "limited_risk"
    MINIMAL_RISK = "minimal_risk"


# Article 5 — Prohibited AI practices
_BANNED_PURPOSES = frozenset({
    "social_scoring",
    "real_time_biometric_identification_public",
    "emotion_recognition_workplace",
    "emotion_recognition_education",
    "subliminal_manipulation",
    "exploitation_vulnerabilities",
    "predictive_policing_individual",
    "facial_recognition_scraping",
})

# Annex III — High-risk AI system categories
_HIGH_RISK_SECTORS = frozenset({
    "biometric_identification",
    "critical_infrastructure",
    "education_vocational_training",
    "employment_hr",
    "essential_services_benefits",
    "law_enforcement",
    "migration_asylum_border",
    "justice_democratic_processes",
    "finance_creditworthiness",
    "insurance_risk_assessment",
})

# Article 50 — Transparency obligations
_LIMITED_RISK_INDICATORS = frozenset({
    "chatbot_interaction",
    "deepfake_generation",
    "emotion_recognition",
    "biometric_categorisation",
    "ai_generated_content",
})

# High-risk required controls (Article 9-15)
_HIGH_RISK_CONTROLS = [
    "risk_management_system",
    "data_governance",
    "technical_documentation",
    "record_keeping",
    "transparency_to_deployers",
    "human_oversight",
    "accuracy_robustness_cybersecurity",
]


@dataclass
class ClassificationResult:
    """Result of EU AI Act risk classification."""

    tier: RiskTier
    rationale: str
    required_controls: list[str] = field(default_factory=list)
    matched_indicators: list[str] = field(default_factory=list)


def classify_risk(metadata: dict[str, Any]) -> ClassificationResult:
    """Classify an AI system's risk tier based on workflow/template metadata.

    Args:
        metadata: Dict with keys: purpose, sector, inputs, outputs,
                  autonomy_level, interaction_type, generates_content.

    Returns:
        ClassificationResult with tier, rationale, required controls.
    """
    purpose = metadata.get("purpose", "").lower().replace(" ", "_")
    sector = metadata.get("sector", "").lower().replace(" ", "_")
    interaction_type = metadata.get("interaction_type", "")
    generates_content = metadata.get("generates_content", False)
    autonomy_level = metadata.get("autonomy_level", "supervised")

    # 1. Check Unacceptable (Article 5)
    matched_banned = [p for p in _BANNED_PURPOSES if p in purpose]
    if matched_banned:
        return ClassificationResult(
            tier=RiskTier.UNACCEPTABLE,
            rationale=f"Prohibited practice under Article 5: {', '.join(matched_banned)}",
            required_controls=["system_must_not_be_deployed"],
            matched_indicators=matched_banned,
        )

    # 2. Check High-Risk (Annex III)
    matched_sectors = [s for s in _HIGH_RISK_SECTORS if s in sector or s in purpose]
    if matched_sectors:
        return ClassificationResult(
            tier=RiskTier.HIGH_RISK,
            rationale=f"Annex III high-risk sector: {', '.join(matched_sectors)}",
            required_controls=list(_HIGH_RISK_CONTROLS),
            matched_indicators=matched_sectors,
        )

    # Also high-risk if autonomy_level is "autonomous" in sensitive domain
    if autonomy_level == "autonomous" and sector in (
        "finance",
        "healthcare",
        "education",
        "hr",
    ):
        return ClassificationResult(
            tier=RiskTier.HIGH_RISK,
            rationale=f"Autonomous AI in sensitive domain '{sector}' triggers Annex III",
            required_controls=list(_HIGH_RISK_CONTROLS),
            matched_indicators=[f"autonomous_{sector}"],
        )

    # 3. Check Limited Risk (Article 50)
    matched_limited = [
        i for i in _LIMITED_RISK_INDICATORS if i in interaction_type or i in purpose
    ]
    if generates_content:
        matched_limited.append("ai_generated_content")
    if matched_limited:
        return ClassificationResult(
            tier=RiskTier.LIMITED_RISK,
            rationale=f"Transparency obligations under Article 50: {', '.join(set(matched_limited))}",
            required_controls=["transparency_disclosure", "content_marking"],
            matched_indicators=list(set(matched_limited)),
        )

    # 4. Minimal Risk (default)
    return ClassificationResult(
        tier=RiskTier.MINIMAL_RISK,
        rationale="No specific EU AI Act obligations; voluntary codes of conduct apply",
        required_controls=[],
        matched_indicators=[],
    )
