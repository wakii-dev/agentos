"""PolicyEngine phantom-scan / registry-fallback tests (SoT-migration B6).

Before B6, ``_load_policy_for_action`` raised ``FileNotFoundError`` when the
``policies/`` directory was absent (the API container runs from a different cwd
than the repo root, so the relative ``"policies"`` path resolves to nothing).
B6 makes the scan robust: a missing dir falls back to the in-memory
``policy_registry`` and only a genuine no-match raises (a clear
``PolicyNotFoundError``, not a phantom FS error).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from services.runtime.workers.policy_engine import (PolicyEngine,
                                                   PolicyNotFoundError)


def test_missing_dir_no_filenotfound(tmp_path):
    """A non-existent policies dir must NOT raise FileNotFoundError; an unknown
    action surfaces a clear PolicyNotFoundError instead."""
    missing = tmp_path / "does_not_exist"
    assert not missing.exists()
    engine = PolicyEngine(policies_dir=missing)
    with pytest.raises(PolicyNotFoundError):
        engine.evaluate("totally_unknown_action")


def test_missing_dir_resolves_via_registry(tmp_path):
    """When the dir is absent, a registry policy (STARTER_POLICIES) still resolves."""
    engine = PolicyEngine(policies_dir=tmp_path / "absent")
    decision = engine.evaluate("high_value_approval_v1")
    assert decision.policy_name == "high_value_approval_v1"
    assert decision.effect == "deny"
    assert decision.accountable_role == "finance.tax_lead"


def test_require_human_effect_maps_to_escalate(tmp_path):
    """A registry policy with effect 'require_human' surfaces as 'escalate'
    (fail-toward-human) through the legacy file-shaped path."""
    engine = PolicyEngine(policies_dir=tmp_path / "absent")
    decision = engine.evaluate("risky_worker_human_review_v1")
    assert decision.effect == "escalate"
    assert decision.policy_name == "risky_worker_human_review_v1"


def test_empty_existing_dir_falls_back(tmp_path):
    """An existing but empty dir (no *.json) also falls back to the registry."""
    empty = tmp_path / "policies"
    empty.mkdir()
    engine = PolicyEngine(policies_dir=empty)
    decision = engine.evaluate("high_value_approval_v1")
    assert decision.policy_name == "high_value_approval_v1"


def test_file_policy_still_wins(tmp_path):
    """File policies still resolve normally (the shipped policies/ dir path)."""
    repo_policies = (Path(__file__).resolve().parent.parent.parent / "policies")
    engine = PolicyEngine(policies_dir=repo_policies)
    decision = engine.evaluate("resubmit_invoices")
    assert decision.policy_name == "finance_resubmit_v1"
    assert decision.effect == "escalate"
