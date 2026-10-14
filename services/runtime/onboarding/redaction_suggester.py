"""Redaction policy auto-suggester — proposes redactor policies from DataProfile PII candidates.

Reuses Phase 2 ws-2.1 HRRedactor patterns for HR-flavor packs.
Integrates with the existing redactor pipeline (services/runtime/ai/redactor.py).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.onboarding.redaction_suggester")

# PII type → redaction strategy mapping
PII_STRATEGIES: dict[str, dict[str, Any]] = {
    "email": {
        "strategy": "regex_replace",
        "pattern": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "replacement": "«EMAIL_N»",
        "description": "Mask email addresses",
    },
    "phone": {
        "strategy": "regex_replace",
        "pattern": r"(\+?84|0)[35789]\d{8}",
        "replacement": "«PHONE_N»",
        "description": "Mask Vietnamese phone numbers",
    },
    "national_id": {
        "strategy": "regex_replace",
        "pattern": r"\b\d{12}\b",
        "replacement": "«NATID_N»",
        "description": "Mask CCCD/CMND numbers",
    },
    "tax_id": {
        "strategy": "regex_replace",
        "pattern": r"\b\d{10}(-\d{3})?\b",
        "replacement": "«TAXID_N»",
        "description": "Mask tax identification numbers (MST)",
    },
    "credit_card": {
        "strategy": "regex_replace",
        "pattern": r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
        "replacement": "«CARD_N»",
        "description": "Mask credit card numbers",
    },
    "name": {
        "strategy": "ner_replace",
        "pattern": "",
        "replacement": "«NAME_N»",
        "description": "Mask personal names (NER-based)",
    },
}

# Vertical-specific additional policies
VERTICAL_POLICIES: dict[str, list[dict[str, Any]]] = {
    "hr": [
        {"id": "hr_salary", "feature": "r7_salary_numeric", "description": "Mask salary/compensation values"},
        {"id": "hr_health", "feature": "r8_health_medical", "description": "Mask health/medical information"},
        {"id": "hr_national_id", "feature": "r10_national_id", "description": "Mask national ID numbers"},
        {"id": "hr_address", "feature": "r11_home_address", "description": "Mask home addresses"},
    ],
    "finance": [
        {"id": "finance_identity", "feature": "r1_nl_to_dsl", "description": "Mask identity in NL prompts"},
        {"id": "finance_sample", "feature": "r2_sample", "description": "Mask sample data values"},
    ],
}


@dataclass
class RedactionSuggestion:
    column: str
    pii_type: str
    strategy: str
    pattern: str
    replacement: str
    description: str
    confidence: float = 1.0


@dataclass
class RedactionPolicySuggestion:
    policies: list[RedactionSuggestion] = field(default_factory=list)
    vertical_policies: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "policies": [
                {
                    "column": p.column, "pii_type": p.pii_type,
                    "strategy": p.strategy, "pattern": p.pattern,
                    "replacement": p.replacement, "description": p.description,
                    "confidence": p.confidence,
                }
                for p in self.policies
            ],
            "vertical_policies": self.vertical_policies,
            "summary": self.summary,
        }


def suggest_redaction(
    profile_dict: dict[str, Any],
    vertical: str = "",
) -> RedactionPolicySuggestion:
    """Auto-detect PII fields and propose redactor policies.

    Args:
        profile_dict: DataProfile.to_dict() output
        vertical: Detected vertical for vertical-specific policies

    Returns:
        RedactionPolicySuggestion with per-column policies
    """
    pii_candidates = profile_dict.get("pii_candidates", [])
    policies: list[RedactionSuggestion] = []

    for candidate in pii_candidates:
        col_name = candidate.get("column", "")
        pii_type = candidate.get("pii_type", "")
        strategy_info = PII_STRATEGIES.get(pii_type)
        if strategy_info:
            policies.append(RedactionSuggestion(
                column=col_name,
                pii_type=pii_type,
                strategy=strategy_info["strategy"],
                pattern=strategy_info["pattern"],
                replacement=strategy_info["replacement"],
                description=strategy_info["description"],
            ))

    # Add vertical-specific policies
    vert_policies = VERTICAL_POLICIES.get(vertical, [])

    summary = (
        f"Suggested {len(policies)} column-level redaction policies"
        + (f" + {len(vert_policies)} vertical-specific ({vertical}) policies" if vert_policies else "")
    )

    return RedactionPolicySuggestion(
        policies=policies,
        vertical_policies=vert_policies,
        summary=summary,
    )
