"""Responsible AI Checklist validator (CASAN §14.4, ISO 42001 A.6).

Validates that all 10 mandatory checklist items are present and True
before L3+ workflows can be deployed to production.
"""
from __future__ import annotations

REQUIRED_ITEMS = (
    "data_privacy_verified",
    "security_threats_assessed",
    "human_oversight_defined",
    "bias_fairness_evaluated",
    "transparency_documented",
    "error_handling_tested",
    "performance_baselined",
    "data_quality_validated",
    "rollback_plan_ready",
    "stakeholder_approval_obtained",
)


def validate_checklist(checklist: dict) -> tuple[bool, list[str]]:
    """Validate responsible AI checklist.

    Returns (passed, errors) where errors lists human-readable failure reasons.
    """
    errors: list[str] = []
    for item in REQUIRED_ITEMS:
        if item not in checklist:
            errors.append(f"Missing required item: {item}")
        elif checklist[item] is not True:
            errors.append(f"Item not satisfied: {item}")
    return (len(errors) == 0, errors)
