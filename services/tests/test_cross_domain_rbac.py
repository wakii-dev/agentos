"""Tests for cross-domain RBAC."""
from __future__ import annotations

import pytest

from services.runtime.cross_domain import rbac as _rbac
from services.runtime.cross_domain.rbac import (
    CrossDomainTenantError,
    InsufficientRolesError,
    check_cross_domain_access,
    compute_effective_roles,
    enforce_cross_domain_access,
)
from services.runtime.domain_registry import registry

# Domains provisioned for the in-scope test tenants (the D3 tenant_domains SoT).
_SCOPED_TENANTS = {"t1", "tenant_x"}
_SCOPED_DOMAINS = {"tax_reconciliation", "bank_reconciliation", "revenue_aggregation"}

# The REAL ``_tenant_enabled_domains`` captured before the autouse stub fixture
# overwrites the module attribute — so the row-filtering tests can drive the actual
# implementation against a stubbed ``list_for_tenant``.
_REAL_TENANT_ENABLED_DOMAINS = _rbac._tenant_enabled_domains


@pytest.fixture(autouse=True)
def _tenant_domain_scope(monkeypatch) -> None:
    """D3: stub the tenant_domains SoT so the in-scope test tenants have the test
    domains provisioned, and every other tenant has NONE (fail-closed deny). Lets the
    role-union tests reach the role check while a separate test proves cross-tenant
    denial — without standing up a DB."""
    monkeypatch.setattr(
        _rbac, "_tenant_enabled_domains",
        lambda tid: set(_SCOPED_DOMAINS) if tid in _SCOPED_TENANTS else None,
    )


@pytest.fixture(autouse=True)
def _register_test_domains() -> None:
    """Register test domains for RBAC tests."""
    registry.register(
        "tax_reconciliation",
        name="Tax Reconciliation",
        owner_role="finance.tax_lead",
        default_approver_role="finance.director",
        template_ids=["tax.v1"],
    )
    registry.register(
        "bank_reconciliation",
        name="Bank Reconciliation",
        owner_role="finance.bank_ops",
        default_approver_role="finance.director",
        template_ids=["bank.v1"],
    )
    registry.register(
        "revenue_aggregation",
        name="Revenue Aggregation",
        owner_role="finance.controller",
        default_approver_role="finance.director",
        template_ids=["revenue.v1"],
    )


class TestComputeEffectiveRoles:
    def test_single_domain(self) -> None:
        roles = compute_effective_roles(["tax_reconciliation"])
        assert "finance.tax_lead" in roles
        assert "finance.director" in roles

    def test_multiple_domains_union(self) -> None:
        roles = compute_effective_roles(["tax_reconciliation", "bank_reconciliation"])
        assert "finance.tax_lead" in roles
        assert "finance.bank_ops" in roles
        assert "finance.director" in roles

    def test_unknown_domain_requires_platform_admin(self) -> None:
        roles = compute_effective_roles(["unknown_domain"])
        assert "platform_admin" in roles

    def test_empty_domains(self) -> None:
        roles = compute_effective_roles([])
        assert roles == set()


class TestCheckCrossDomainAccess:
    def test_allowed_with_all_roles(self) -> None:
        user_roles = {"finance.tax_lead", "finance.director", "finance.bank_ops"}
        result = check_cross_domain_access(
            ["tax_reconciliation", "bank_reconciliation"],
            user_roles,
            tenant_id="t1",
        )
        assert result["allowed"] is True
        assert result["missing_roles"] == []
        assert result["not_enabled_domains"] == []
        assert result["tenant_id"] == "t1"

    def test_denied_with_missing_roles(self) -> None:
        user_roles = {"finance.tax_lead"}
        result = check_cross_domain_access(
            ["tax_reconciliation", "bank_reconciliation"],
            user_roles,
            tenant_id="t1",  # domains provisioned → so the ROLE gap is the reason
        )
        assert result["allowed"] is False
        assert "finance.bank_ops" in result["missing_roles"]

    def test_domains_checked_in_result(self) -> None:
        result = check_cross_domain_access(
            ["tax_reconciliation"], {"finance.tax_lead", "finance.director"}, tenant_id="t1")
        assert result["domains_checked"] == ["tax_reconciliation"]

    def test_denied_when_domain_not_provisioned_for_tenant(self) -> None:
        """D3: a domain NOT in the tenant's scope is denied even for a role-holder."""
        user_roles = {"finance.tax_lead", "finance.director", "finance.bank_ops"}
        result = check_cross_domain_access(
            ["tax_reconciliation", "bank_reconciliation"], user_roles,
            tenant_id="unscoped_tenant",
        )
        assert result["allowed"] is False
        assert set(result["not_enabled_domains"]) == {
            "tax_reconciliation", "bank_reconciliation"}


class TestEnforceCrossDomainAccess:
    def test_returns_effective_roles_on_success(self) -> None:
        user_roles = {"finance.tax_lead", "finance.director"}
        effective = enforce_cross_domain_access(
            ["tax_reconciliation"], user_roles, tenant_id="t1")
        assert "finance.tax_lead" in effective

    def test_raises_on_insufficient_roles(self) -> None:
        with pytest.raises(InsufficientRolesError, match="Missing roles"):
            enforce_cross_domain_access(
                ["tax_reconciliation", "bank_reconciliation"],
                {"viewer"}, tenant_id="t1",  # domains in scope → fails on ROLES
            )

    def test_same_roles_different_tenant_yields_different_result(self) -> None:
        """D3 regression guard (decorative-tenant): the SAME roles ALLOW for a tenant
        whose domains are provisioned and DENY for one whose aren't — proving the
        decision now provably depends on tenant_id."""
        user_roles = {"finance.tax_lead", "finance.director"}
        # In-scope tenant → allowed.
        assert enforce_cross_domain_access(
            ["tax_reconciliation"], user_roles, tenant_id="tenant_x")
        # Out-of-scope tenant, IDENTICAL roles → CrossDomainTenantError.
        with pytest.raises(CrossDomainTenantError, match="not provisioned for tenant"):
            enforce_cross_domain_access(
                ["tax_reconciliation"], user_roles, tenant_id="other_tenant")

    def test_empty_tenant_denied(self) -> None:
        """Fail-closed: a cross-domain run with no tenant is never allowed."""
        with pytest.raises(CrossDomainTenantError):
            enforce_cross_domain_access(
                ["tax_reconciliation"], {"finance.tax_lead", "finance.director"},
                tenant_id="")


class TestTenantEnabledDomains:
    """Exercise the real ``_tenant_enabled_domains`` against a stubbed
    ``tenant_domains_store.list_for_tenant`` (the autouse fixture stubs the wrapper
    itself; here we drive the lower layer to prove the row-filtering is fail-closed)."""

    @pytest.fixture(autouse=True)
    def _use_real_impl(self, monkeypatch) -> None:
        """Restore the real ``_tenant_enabled_domains`` (the outer autouse fixture
        stubs the wrapper; this class drives the real one)."""
        monkeypatch.setattr(
            _rbac, "_tenant_enabled_domains", _REAL_TENANT_ENABLED_DOMAINS)

    def _stub_rows(self, monkeypatch, rows) -> None:
        import services.runtime.tenant_domains_store as _tds

        monkeypatch.setattr(_tds, "list_for_tenant", lambda _tid: rows)

    def test_enabled_rows_in_scope(self, monkeypatch) -> None:
        self._stub_rows(monkeypatch, [
            {"domain_id": "tax_reconciliation", "enabled": True},
            {"domain_id": "bank_reconciliation", "enabled": True},
        ])
        assert _rbac._tenant_enabled_domains("t1") == {
            "tax_reconciliation", "bank_reconciliation"}

    def test_disabled_binding_is_not_in_scope(self, monkeypatch) -> None:
        """Fail-closed: an explicitly DISABLED binding must NOT widen scope (regression
        for the missing ``enabled`` filter)."""
        self._stub_rows(monkeypatch, [
            {"domain_id": "tax_reconciliation", "enabled": True},
            {"domain_id": "bank_reconciliation", "enabled": False},
        ])
        assert _rbac._tenant_enabled_domains("t1") == {"tax_reconciliation"}

    def test_all_disabled_yields_none(self, monkeypatch) -> None:
        """Every binding disabled → no provable scope → None (caller denies all)."""
        self._stub_rows(monkeypatch, [
            {"domain_id": "tax_reconciliation", "enabled": False},
        ])
        assert _rbac._tenant_enabled_domains("t1") is None

    def test_no_rows_yields_none(self, monkeypatch) -> None:
        self._stub_rows(monkeypatch, [])
        assert _rbac._tenant_enabled_domains("t1") is None

    def test_store_error_yields_none(self, monkeypatch) -> None:
        """Fail-closed: an unreachable store denies (None), never widens."""
        import services.runtime.tenant_domains_store as _tds

        def _boom(_tid):
            raise RuntimeError("store down")

        monkeypatch.setattr(_tds, "list_for_tenant", _boom)
        assert _rbac._tenant_enabled_domains("t1") is None

    def test_empty_tenant_yields_none(self) -> None:
        assert _rbac._tenant_enabled_domains("") is None
        assert _rbac._tenant_enabled_domains("   ") is None
