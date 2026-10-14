"""Store + wiring tests for the domain / governance SoT (config-sot P1, §3A).

Covers:
  * domain_registry_store CRUD + seed present + fail-safe list/get
  * nist_store get/update + history row on edit + fail-safe missing → general
  * tenant_domains_store enable/disable + allowed_domains semantics (no rows = any)
  * domain_redaction_store get/update + history + fail-safe (same/stricter, never weaker)
  * runtime wiring: detect_vertical / load_profile read DB then fall back; redactor
    PolicyRegistry.get reads store; cross_domain rbac reads store
"""
from __future__ import annotations

import pytest

from services.runtime import (
    domain_redaction_store,
    domain_registry_store,
    nist_store,
    tenant_domains_store,
)
from services.runtime.governance import nist_profile_loader, vertical_detector
from services.runtime.governance.vertical_detector import detect_vertical


@pytest.fixture(autouse=True)
def _clean_stores():
    domain_registry_store.reset_store()
    nist_store.reset_store()
    tenant_domains_store.reset_store()
    domain_redaction_store.reset_store()
    vertical_detector.reset_cache()
    yield
    domain_registry_store.reset_store()
    nist_store.reset_store()
    tenant_domains_store.reset_store()
    domain_redaction_store.reset_store()
    vertical_detector.reset_cache()


# ── domain_registry_store ─────────────────────────────────────────────────────

class TestDomainStore:
    def test_seed_present(self):
        slugs = {d["slug"] for d in domain_registry_store.list_domains(active_only=False)}
        assert {"finance", "hr", "cskh", "general",
                "tax_reconciliation", "bank_reconciliation", "revenue_aggregation"} <= slugs

    def test_get_roles(self):
        assert domain_registry_store.get_domain_roles("tax_reconciliation") == (
            "finance.tax_lead", "finance.director")
        assert domain_registry_store.get_domain_roles("nope") is None

    def test_keyword_map_matches_seed(self):
        km = domain_registry_store.get_keyword_map()
        assert "tax" in km["finance"]
        assert "recruitment" in km["hr"]
        assert "complaint" in km["cskh"]
        # 'general' carries no keywords (implicit fallback)
        assert "general" not in km

    def test_create_and_conflict(self):
        created = domain_registry_store.create_domain(
            "loss_prevention", "Loss Prevention", vertical="finance",
            owner_role="finance.operator", default_approver_role="finance.approver")
        assert created["slug"] == "loss_prevention"
        with pytest.raises(domain_registry_store.DomainConflictError):
            domain_registry_store.create_domain("loss_prevention", "X")

    def test_update_and_not_found(self):
        domain_registry_store.update_domain("finance", name="Tài chính (edited)")
        assert domain_registry_store.get_domain("finance")["name"] == "Tài chính (edited)"
        with pytest.raises(domain_registry_store.DomainNotFoundError):
            domain_registry_store.update_domain("nope-xyz", name="X")

    def test_invalid_slug(self):
        with pytest.raises(domain_registry_store.DomainValidationError):
            domain_registry_store.create_domain("Bad Slug!", "X")


# ── nist_store ────────────────────────────────────────────────────────────────

class TestNistStore:
    def test_seed_present_and_shape(self):
        prof = nist_store.load_profile("finance")
        assert prof["amount_threshold_vnd"] == 100_000_000
        assert "human_approval_above_threshold" in prof["mandatory_controls"]
        assert nist_store.load_profile("hr")["bias_check_required"] is True
        assert nist_store.load_profile("cskh")["max_ai_turns"] == 2

    def test_missing_vertical_falls_back_to_general_strictest(self):
        # 'unknown' vertical → general profile (fail-safe, never empty/no-gate)
        prof = nist_store.load_profile("unknown_vertical")
        assert prof["name"] == nist_store.load_profile("general")["name"]
        assert prof["mandatory_controls"]  # non-empty → a gate still applies

    def test_update_writes_history_and_bumps_version(self):
        before = nist_store.get_profile_row("finance")
        assert before["version"] == 1
        updated = nist_store.update_profile(
            "finance", updated_by="admin.platform", confidence_threshold=0.999)
        assert updated["version"] == 2
        assert updated["confidence_threshold"] == 0.999
        hist = nist_store.list_history("finance")
        assert len(hist) == 1
        assert hist[0]["version"] == 1  # the prior row is archived

    def test_update_requires_updated_by(self):
        with pytest.raises(nist_store.NistValidationError):
            nist_store.update_profile("finance", updated_by="", confidence_threshold=0.9)

    def test_update_validates_delegation(self):
        with pytest.raises(nist_store.NistValidationError):
            nist_store.update_profile("finance", updated_by="a", delegation_max="L9")


# ── tenant_domains_store ──────────────────────────────────────────────────────

class TestTenantDomainsStore:
    def test_no_rows_means_any(self):
        assert tenant_domains_store.allowed_domains("fptshop") is None

    def test_enable_then_allowed_set(self):
        tenant_domains_store.set_binding("fptshop", "finance", enabled=True)
        tenant_domains_store.set_binding("fptshop", "hr", enabled=False)
        allowed = tenant_domains_store.allowed_domains("fptshop")
        assert allowed == {"finance"}

    def test_upsert_toggles(self):
        tenant_domains_store.set_binding("fptshop", "finance", enabled=True)
        tenant_domains_store.set_binding("fptshop", "finance", enabled=False)
        assert tenant_domains_store.allowed_domains("fptshop") == set()

    def test_default_vertical(self):
        tenant_domains_store.set_binding(
            "fptshop", "hr", enabled=True, default_vertical=True)
        assert tenant_domains_store.get_default_vertical("fptshop") == "hr"


# ── domain_redaction_store ────────────────────────────────────────────────────

class TestRedactionStore:
    def test_seed_present(self):
        pol = domain_redaction_store.get_policy("finance", "r4_anomaly")
        assert pol["preserve_deidentified_amounts"] is True
        assert pol["mask_identity"] is True

    def test_unknown_returns_none(self):
        assert domain_redaction_store.get_policy("finance", "no_such_feature") is None

    def test_update_writes_history(self):
        before = domain_redaction_store.get_policy("hr", "r7_salary_numeric")
        assert before["version"] == 1
        updated = domain_redaction_store.update_policy(
            "hr", "r7_salary_numeric", updated_by="admin.platform",
            mask_sample_values=True)
        assert updated["version"] == 2
        assert updated["mask_sample_values"] is True
        hist = domain_redaction_store.list_history("hr", "r7_salary_numeric")
        assert len(hist) == 1 and hist[0]["version"] == 1

    def test_update_requires_bool(self):
        with pytest.raises(domain_redaction_store.RedactionValidationError):
            domain_redaction_store.update_policy(
                "hr", "r7_salary_numeric", updated_by="a", mask_identity="yes")


# ── runtime wiring (read DB then fall back) ───────────────────────────────────

class TestVerticalWiring:
    def test_detect_reads_store_keywords(self):
        assert detect_vertical(template_name="customer_complaint_handler") == "cskh"
        assert detect_vertical({"vertical": "finance"}) == "finance"

    def test_detect_falls_back_when_store_errors(self, monkeypatch):
        # Simulate a store error → must fall back to in-code _VERTICAL_KEYWORDS.
        def _boom(*a, **k):
            raise RuntimeError("db down")
        monkeypatch.setattr(
            "services.runtime.domain_registry_store.get_keyword_map", _boom)
        vertical_detector.reset_cache()
        assert detect_vertical(template_name="payroll_run") == "hr"
        assert detect_vertical({"vertical": "finance"}) == "finance"

    def test_admin_added_vertical_visible_after_cache_bust(self):
        domain_registry_store.create_domain(
            "logistics", "Logistics", vertical="logistics",
            keywords=["shipment", "warehouse"])
        vertical_detector.reset_cache()
        assert detect_vertical(template_name="shipment_tracking") == "logistics"


class TestNistWiring:
    def test_loader_reads_store(self):
        prof = nist_profile_loader.load_profile("finance")
        assert prof["amount_threshold_vnd"] == 100_000_000

    def test_loader_edit_visible(self):
        nist_store.update_profile("finance", updated_by="a", confidence_threshold=0.111)
        prof = nist_profile_loader.load_profile("finance")
        assert prof["confidence_threshold"] == 0.111

    def test_loader_fail_safe_to_in_code(self, monkeypatch):
        def _boom(*a, **k):
            raise RuntimeError("db down")
        monkeypatch.setattr("services.runtime.nist_store.load_profile", _boom)
        # Must fall back to in-code _PROFILES, never raise / fail open.
        prof = nist_profile_loader.load_profile("finance")
        assert "human_approval_above_threshold" in prof["mandatory_controls"]


class TestRedactorWiring:
    def test_get_reads_store(self):
        from services.runtime.ai.redactor import PolicyRegistry
        pol = PolicyRegistry.get_instance().get("finance", "r4_anomaly")
        assert pol.preserve_deidentified_amounts is True

    def test_get_edit_visible(self):
        from services.runtime.ai.redactor import PolicyRegistry
        domain_redaction_store.update_policy(
            "finance", "r1_nl_to_dsl", updated_by="a", mask_sample_values=True)
        pol = PolicyRegistry.get_instance().get("finance", "r1_nl_to_dsl")
        assert pol.mask_sample_values is True

    def test_get_unknown_still_fail_closed(self):
        from services.runtime.ai.redactor import PolicyRegistry, UnknownPolicyError
        with pytest.raises(UnknownPolicyError):
            PolicyRegistry.get_instance().get("nonexistent_domain", "nope")


class TestCrossDomainRbacWiring:
    def test_reads_roles_from_store(self):
        from services.runtime.cross_domain.rbac import compute_effective_roles
        roles = compute_effective_roles(["tax_reconciliation", "bank_reconciliation"])
        assert "finance.tax_lead" in roles
        assert "finance.bank_ops" in roles

    def test_unknown_domain_strict_platform_admin(self):
        from services.runtime.cross_domain.rbac import compute_effective_roles
        assert "platform_admin" in compute_effective_roles(["totally_unknown"])
