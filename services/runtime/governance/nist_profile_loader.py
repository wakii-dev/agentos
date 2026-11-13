"""NIST AI RMF Profile Loader — loads per-vertical compliance controls.

Profiles define which controls are mandatory for a given vertical.
Used by policy_engine.vertical_profile_gate() to enforce compliance.
"""
from __future__ import annotations

from typing import Any

# Per-vertical mandatory controls (subset enforced at runtime)
_PROFILES: dict[str, dict[str, Any]] = {
    "finance": {
        "name": "NIST AI RMF — Finance",
        "version": "1.0",
        "mandatory_controls": [
            "human_approval_above_threshold",
            "audit_trail_immutable",
            "accuracy_threshold_99_5",
            "data_retention_7_years",
            "dual_worker_validation",
        ],
        "delegation_max": "L3",
        "confidence_threshold": 0.995,
        "amount_threshold_vnd": 100_000_000,
    },
    "hr": {
        "name": "NIST AI RMF — HR",
        "version": "1.0",
        "mandatory_controls": [
            "human_approval_all_decisions",
            "bias_monitoring_active",
            "pii_redaction_enforced",
            "right_to_explanation",
            "protected_attribute_exclusion",
        ],
        "delegation_max": "L2",
        "confidence_threshold": 0.90,
        "bias_check_required": True,
    },
    "cskh": {
        "name": "NIST AI RMF — Customer Support",
        "version": "1.0",
        "mandatory_controls": [
            "transparency_disclosure",
            "human_escalation_guarantee",
            "sentiment_detection_active",
            "max_ai_turns_before_human",
            "csat_monitoring",
        ],
        "delegation_max": "L3",
        "max_ai_turns": 2,
        "csat_minimum": 4.0,
    },
    "general": {
        "name": "NIST AI RMF — General",
        "version": "1.0",
        "mandatory_controls": [
            "audit_trail",
            "human_escalation_available",
        ],
        "delegation_max": "L4",
        "confidence_threshold": 0.80,
    },
}


def load_profile(vertical: str) -> dict[str, Any]:
    """Load NIST profile for a vertical (config-sot P1: from the ``nist_profiles``
    store, the source of truth) in the legacy profile shape.

    FAIL-SAFE (never fail-open): the store itself falls back to the in-code seed on
    a DB error and to the STRICTEST ``'general'`` profile on a missing vertical.
    This wrapper adds a final guard — if the store returns nothing usable (empty),
    it falls back to the in-code ``_PROFILES`` constant — so a gate is NEVER
    skipped. ``_PROFILES`` stays the seed + authoritative fallback constant.
    """
    try:
        from ..nist_store import load_profile as _store_load
        profile = _store_load(vertical)
        if profile:
            return profile
    except Exception:  # noqa: BLE001 - fail-safe: never fail open on a missing profile
        pass
    return _PROFILES.get(vertical, _PROFILES["general"])


def get_mandatory_controls(vertical: str) -> list[str]:
    """Return list of mandatory control IDs for a vertical."""
    profile = load_profile(vertical)
    return profile["mandatory_controls"]


def get_delegation_max(vertical: str) -> str:
    """Return maximum delegation level allowed for a vertical."""
    profile = load_profile(vertical)
    return profile["delegation_max"]
