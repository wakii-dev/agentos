"""Tests for the dual-read authorization evaluator (role-parameterization P0/P1,
spec docs/specs/role-parameterization.html §D-4).

THE invariant this phase ships: with no assignment rows and the cutover flag
OFF, the parameterized model agrees with the legacy model for EVERY (role ×
permission) pair — zero shadow mismatches, zero behaviour change. Plus the
new-model mechanics: real assignments add scope (and only scope), domain_ctx
narrows, the flag flips enforcement only, service principals never diverge.
"""
from __future__ import annotations

import pytest

from services.api.auth import Principal, VALID_ROLES
from services.api.authz_evaluator import (
    authorize,
    capabilities_for,
    first_matching_role,
)
from services.api.legacy_role_map import LEGACY_ROLE_MAP, virtual_assignments
from services.api.permissions import PERMISSIONS
from services.api.role_skill_types import GLOBAL_ROLES, ROLE_SKILL_TYPES
from services.runtime import rbac_permissions_store, user_domain_assignments_store


@pytest.fixture(autouse=True)
def _clean():
    rbac_permissions_store.reset_store()
    user_domain_assignments_store.reset_store()
    yield
    rbac_permissions_store.reset_store()
    user_domain_assignments_store.reset_store()


def _human(roles: list[str], tenant: str | None = "fptshop",
           username: str = "u.test") -> Principal:
    return Principal(username=username, email="", name="", roles=roles,
                     groups=[], tenant_id=tenant)


# ── the P0 parity invariant ───────────────────────────────────────────────────

def test_single_role_principals_never_mismatch():
    """Every (VALID_ROLES role × permission): legacy == parameterized when the
    principal's only scope source is the JWT (no assignment rows)."""
    for role in sorted(VALID_ROLES):
        p = _human([role])
        for key in PERMISSIONS:
            d = authorize(p, key)
            assert not d.shadow_mismatch, (
                f"shadow mismatch for role={role} permission={key}: "
                f"legacy={d.legacy_allow} parameterized={d.parameterized_allow}")
            assert d.enforced_model == "legacy"  # flag off by default
            assert d.allow == d.legacy_allow


def test_multi_role_principals_never_mismatch():
    combos = [
        ["finance.tax_lead", "finance.operator"],
        ["builder.finance", "workflow.publish"],
        ["builder.tax", "workflow.publish"],
        ["finance.approver", "finance.auditor", "hr.lead"],
        ["platform.admin"],
        [],  # no roles at all → both models deny everything
    ]
    for roles in combos:
        p = _human(roles)
        for key in PERMISSIONS:
            d = authorize(p, key)
            assert not d.shadow_mismatch, f"mismatch roles={roles} key={key}"


def test_no_tenant_token_never_mismatches():
    """A human token without a chain claim (tenant None) still gets the virtual
    JWT scope — assignments are simply unavailable."""
    p = _human(["finance.tax_lead"], tenant=None)
    for key in PERMISSIONS:
        assert not authorize(p, key).shadow_mismatch


def test_service_principal_mirrors_legacy():
    svc = Principal(username="agentos-runtime", email="", name="",
                    roles=["finance.tax_lead"], groups=[], kind="service",
                    worker_id="worker_x", tenant_id=None)
    for key in PERMISSIONS:
        d = authorize(svc, key)
        assert not d.shadow_mismatch
        assert d.parameterized_allow == d.legacy_allow


# ── new-model mechanics ───────────────────────────────────────────────────────

def test_real_assignment_adds_scope_and_is_shadowed():
    """A DB assignment grants new-model scope the JWT lacks → mismatch is
    RECORDED but legacy stays enforced while the flag is off (R-04)."""
    p = _human([], username="u.assigned")
    user_domain_assignments_store.add_assignment(
        "u.assigned", "fptshop", "finance", "lead", created_by="test")
    d = authorize(p, "inbox.read")
    assert d.legacy_allow is False
    assert d.parameterized_allow is True
    assert d.shadow_mismatch is True
    assert d.allow is False  # flag off → legacy enforced
    assert d.enforced_model == "legacy"


def test_flag_flips_enforcement_only(monkeypatch):
    monkeypatch.setenv("RBAC_PARAMETERIZED", "true")
    p = _human([], username="u.assigned2")
    user_domain_assignments_store.add_assignment(
        "u.assigned2", "fptshop", "finance", "lead", created_by="test")
    d = authorize(p, "inbox.read")
    assert d.enforced_model == "parameterized"
    assert d.allow is True
    # And a user with NO scope under either model is still denied.
    assert authorize(_human([], username="u.none"), "inbox.read").allow is False


def test_assignment_is_tenant_scoped():
    """An assignment in tenant A never grants scope to the same username under
    tenant B (tenant comes from the verified JWT — R-10)."""
    user_domain_assignments_store.add_assignment(
        "u.cross", "fptshop", "finance", "lead", created_by="test")
    p_other_tenant = _human([], tenant="long_chau", username="u.cross")
    d = authorize(p_other_tenant, "inbox.read")
    assert d.parameterized_allow is False


def test_domain_ctx_scopes_the_check():
    p = _human([], username="u.scoped")
    user_domain_assignments_store.add_assignment(
        "u.scoped", "fptshop", "finance", "lead", created_by="test")
    assert authorize(p, "inbox.read", domain_ctx="finance").parameterized_allow is True
    assert authorize(p, "inbox.read", domain_ctx="hr").parameterized_allow is False
    # JWT-derived virtual scope is domain-aware too (code-default matrix grants
    # inbox.read to finance pairs only — a finance lead passes in finance, not hr).
    q = _human(["finance.tax_lead"], username="u.jwt")
    assert authorize(q, "inbox.read", domain_ctx="finance").parameterized_allow is True
    assert authorize(q, "inbox.read", domain_ctx="hr").parameterized_allow is False


def test_admin_only_permission_denies_assignments():
    """Admin-floor permissions derive zero skill_types — only platform.admin
    passes the parameterized model, regardless of assignments."""
    p = _human([], username="u.lead")
    user_domain_assignments_store.add_assignment(
        "u.lead", "fptshop", "finance", "lead", created_by="test")
    d = authorize(p, "rbac.admin")
    assert d.parameterized_allow is False
    assert authorize(_human(["platform.admin"]), "rbac.admin").parameterized_allow is True


def test_shadow_metric_increments_on_mismatch():
    from services.api.authz_metrics import AUTHZ_SHADOW_DISCREPANCY

    labels = AUTHZ_SHADOW_DISCREPANCY.labels(
        permission="inbox.read", tenant="fptshop", legacy_allow="false")
    before = labels._value.get()
    p = _human([], username="u.metric")
    user_domain_assignments_store.add_assignment(
        "u.metric", "fptshop", "finance", "lead", created_by="test")
    authorize(p, "inbox.read")
    assert labels._value.get() == before + 1


# ── helpers ───────────────────────────────────────────────────────────────────

def test_first_matching_role_priority_order():
    p = _human(["finance.operator", "finance.tax_lead"])
    assert first_matching_role(
        p, ("platform.admin", "finance.tax_lead", "finance.operator")) == "finance.tax_lead"
    assert first_matching_role(p, ("hr.lead",)) is None


def test_capabilities_for_matches_enforced_decisions():
    p = _human(["finance.auditor"])
    caps = set(capabilities_for(p))
    assert "inbox.read" in caps          # auditor is in the read group
    assert "inbox.write" not in caps     # auditor excluded from write
    assert "rbac.admin" not in caps
    # Admin's capability set == the ENFORCED decisions (authorize is the SoT), not
    # "every permission": raw accounting data is deliberately NOT admin-class
    # (permissions._DATASETS_RAW_READ — separation of duty).
    admin = _human(["platform.admin"])
    enforced = {k for k in PERMISSIONS if authorize(admin, k).allow}
    assert set(capabilities_for(admin)) == enforced
    assert "datasets.raw_read" not in enforced
    assert "rbac.admin" in enforced


# ── legacy map + vocabulary invariants ───────────────────────────────────────

def test_legacy_map_covers_valid_roles():
    unmapped = [r for r in VALID_ROLES
                if r not in GLOBAL_ROLES and r not in LEGACY_ROLE_MAP]
    assert unmapped == []


def test_legacy_map_speaks_only_known_skill_types():
    for role, pair in LEGACY_ROLE_MAP.items():
        if pair is None:  # implicit role (tenant.member): covered, no scope
            continue
        domain, skill_type = pair
        assert skill_type in ROLE_SKILL_TYPES, role
        assert domain


def test_virtual_assignments_translation():
    pairs = virtual_assignments(
        ["finance.tax_lead", "builder.tax", "workflow.publish", "platform.admin"])
    assert ("finance", "lead") in pairs
    assert ("finance", "builder") in pairs      # Q-2: builder.tax → finance
    assert ("general", "builder") in pairs      # Q-3: publish-only → general builder
    assert all(dom != "platform.admin" for dom, _ in pairs)  # global role unmapped


# ── assignments store ────────────────────────────────────────────────────────

def test_assignment_store_crud_idempotent():
    row = user_domain_assignments_store.add_assignment(
        "u.crud", "fptshop", "Finance", "LEAD", created_by="admin.x")
    assert (row["domain_id"], row["skill_type"]) == ("finance", "lead")  # normalized
    again = user_domain_assignments_store.add_assignment(
        "u.crud", "fptshop", "finance", "lead", created_by="someone.else")
    assert again["created_by"] == "admin.x"  # first writer wins (idempotent)
    assert user_domain_assignments_store.assigned_pairs("u.crud", "fptshop") == {
        ("finance", "lead")}
    assert user_domain_assignments_store.remove_assignment(
        "u.crud", "fptshop", "finance", "lead") is True
    assert user_domain_assignments_store.remove_assignment(
        "u.crud", "fptshop", "finance", "lead") is False
    assert user_domain_assignments_store.assigned_pairs("u.crud", "fptshop") == set()


def test_assignment_store_rejects_unknown_skill_type():
    with pytest.raises(user_domain_assignments_store.AssignmentValidationError):
        user_domain_assignments_store.add_assignment(
            "u.bad", "fptshop", "finance", "tax_lead", created_by="t")
    with pytest.raises(user_domain_assignments_store.AssignmentValidationError):
        user_domain_assignments_store.add_assignment(
            "", "fptshop", "finance", "lead", created_by="t")


def test_assignment_store_list_for_domain():
    user_domain_assignments_store.add_assignment(
        "u.a", "fptshop", "finance", "lead", created_by="t")
    user_domain_assignments_store.add_assignment(
        "u.b", "fptshop", "finance", "auditor", created_by="t")
    user_domain_assignments_store.add_assignment(
        "u.c", "long_chau", "finance", "lead", created_by="t")
    rows = user_domain_assignments_store.list_for_domain("fptshop", "finance")
    assert {(r["username"], r["skill_type"]) for r in rows} == {
        ("u.a", "lead"), ("u.b", "auditor")}
