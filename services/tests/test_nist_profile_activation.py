"""NIST AI RMF Profile activation tests (CASAN WS 3.8).

Tests vertical detection, profile loading, and policy gate enforcement.
"""
from __future__ import annotations

import pytest

from services.runtime.workers.policy_engine import vertical_profile_gate
from services.runtime.governance.nist_profile_loader import get_delegation_max, get_mandatory_controls, load_profile
from services.runtime.governance.vertical_detector import detect_vertical


class TestVerticalDetection:
    """Test auto-detection of industry vertical."""

    def test_detect_finance_from_metadata(self):
        assert detect_vertical({"vertical": "finance"}) == "finance"

    def test_detect_hr_from_metadata(self):
        assert detect_vertical({"vertical": "hr"}) == "hr"

    def test_detect_cskh_from_metadata(self):
        assert detect_vertical({"vertical": "cskh"}) == "cskh"

    def test_detect_finance_from_template_name(self):
        assert detect_vertical(template_name="finance.tax_reconciliation.v2") == "finance"

    def test_detect_hr_from_template_keywords(self):
        assert detect_vertical(template_name="recruitment_screening_workflow") == "hr"

    def test_detect_cskh_from_template_keywords(self):
        assert detect_vertical(template_name="customer_complaint_handler") == "cskh"

    def test_fallback_to_general(self):
        assert detect_vertical({"vertical": ""}, template_name="generic_workflow") == "general"

    def test_tenant_config_override(self):
        assert detect_vertical(
            workflow_metadata={},
            tenant_config={"default_vertical": "finance"},
        ) == "finance"


class TestProfileLoading:
    """Test NIST profile loading."""

    def test_load_finance_profile(self):
        profile = load_profile("finance")
        assert profile["name"] == "NIST AI RMF — Finance"
        assert "human_approval_above_threshold" in profile["mandatory_controls"]

    def test_load_hr_profile(self):
        profile = load_profile("hr")
        assert profile["delegation_max"] == "L2"
        assert profile["bias_check_required"] is True

    def test_load_cskh_profile(self):
        profile = load_profile("cskh")
        assert profile["max_ai_turns"] == 2

    def test_unknown_vertical_falls_back(self):
        profile = load_profile("unknown_vertical")
        assert profile["name"] == "NIST AI RMF — General"

    def test_get_mandatory_controls_finance(self):
        controls = get_mandatory_controls("finance")
        assert len(controls) >= 4
        assert "audit_trail_immutable" in controls


class TestVerticalProfileGate:
    """Test policy engine vertical_profile_gate enforcement."""

    def test_finance_allows_l3(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "finance"},
            delegation_level="L3",
        )
        assert decision.effect == "allow"

    def test_finance_denies_l4(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "finance"},
            delegation_level="L4",
        )
        assert decision.effect == "deny"
        assert "limits delegation" in decision.reason

    def test_hr_denies_l3(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "hr"},
            delegation_level="L3",
        )
        assert decision.effect == "deny"

    def test_hr_allows_l2(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "hr"},
            delegation_level="L2",
        )
        assert decision.effect == "allow"

    def test_general_fallback_allows_l4(self):
        decision = vertical_profile_gate(
            workflow_metadata={},
            template_name="generic_task",
            delegation_level="L4",
        )
        assert decision.effect == "allow"

    def test_cskh_allows_l3(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "cskh"},
            delegation_level="L3",
        )
        assert decision.effect == "allow"

    def test_cskh_denies_l4(self):
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "cskh"},
            delegation_level="L4",
        )
        assert decision.effect == "deny"

    def test_multi_vertical_conflict_uses_metadata(self):
        """When metadata says finance but template says hr, metadata wins."""
        decision = vertical_profile_gate(
            workflow_metadata={"vertical": "finance"},
            template_name="hr_recruitment",
            delegation_level="L3",
        )
        assert decision.effect == "allow"
        assert "finance" in decision.policy_name
