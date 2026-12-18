"""Tests for domain-pack onboarding (spec docs/specs/domain-pack-onboarding.html).

Covers:
  * schema parse/validation (unknown permission, admin-floor grant, empty slug,
    a grant referencing a role not in the pack's own roles).
  * loader idempotency: apply_pack(legal) twice → no error, no duplicate, grants
    stable.
  * legal applied end-to-end: domain (+keywords), department, redaction policy,
    tenant bindings, RBAC matrix carries the legal roles.
  * grants never reference a role outside VALID_ROLES (bogus role → skipped +
    warning, matrix unchanged for it).
  * apply_all_packs fail-safe: a malformed pack file is skipped, others apply.

All stores run on the in-memory backend in test mode, so the tests reset the
relevant store singletons before/after to stay isolated.
"""
from __future__ import annotations

import json

import pytest

from services.api.auth import VALID_ROLES
from services.runtime import (
    departments_store,
    domain_redaction_store,
    domain_registry_store,
    nist_store,
    rbac_permissions_store,
    tenant_domains_store,
)
from services.runtime.domain_packs import apply_pack, parse
from services.runtime.domain_packs.loader import apply_all_packs
from services.runtime.domain_packs.registry import load_pack_files
from services.runtime.domain_packs.schema import DomainPack, DomainPackError

_ALL_STORES = (
    domain_registry_store,
    departments_store,
    nist_store,
    domain_redaction_store,
    tenant_domains_store,
    rbac_permissions_store,
)


@pytest.fixture(autouse=True)
def _clean():
    for mod in _ALL_STORES:
        mod.reset_store()
    yield
    for mod in _ALL_STORES:
        mod.reset_store()


def _legal_pack() -> DomainPack:
    packs = {p.slug: p for p in load_pack_files()}
    assert "legal" in packs, "infra/domain_packs/legal.json must load"
    return packs["legal"]


def _ecommerce_pack() -> DomainPack:
    packs = {p.slug: p for p in load_pack_files()}
    assert "ecommerce" in packs, "builtin ecommerce.json must load"
    return packs["ecommerce"]


def _marketing_pack() -> DomainPack:
    packs = {p.slug: p for p in load_pack_files()}
    assert "marketing" in packs, "builtin marketing.json must load"
    return packs["marketing"]


def _ams_pack() -> DomainPack:
    packs = {p.slug: p for p in load_pack_files()}
    assert "ams" in packs, "builtin ams.json must load"
    return packs["ams"]


# ── schema ────────────────────────────────────────────────────────────────────

def test_parse_minimal_ok():
    pack = parse({"slug": "demo", "name": "Demo", "vertical": "demo"})
    assert pack.slug == "demo"
    assert pack.vertical == "demo"
    assert pack.permission_grants == {}


def test_parse_rejects_empty_slug():
    with pytest.raises(DomainPackError):
        parse({"slug": "", "name": "X"})
    with pytest.raises(DomainPackError):
        parse({"name": "X"})  # missing slug


def test_parse_rejects_unknown_permission_key():
    raw = {
        "slug": "demo", "name": "Demo",
        "roles": ["demo.lead"],
        "permission_grants": {"nope.not_a_perm": ["demo.lead"]},
    }
    with pytest.raises(DomainPackError):
        parse(raw)


def test_parse_rejects_admin_floor_grant():
    raw = {
        "slug": "demo", "name": "Demo",
        "roles": ["demo.lead"],
        "permission_grants": {"rbac.admin": ["demo.lead"]},  # admin-floor → reject
    }
    with pytest.raises(DomainPackError):
        parse(raw)


def test_parse_rejects_grant_role_not_in_pack_roles():
    raw = {
        "slug": "demo", "name": "Demo",
        "roles": ["demo.lead"],
        "permission_grants": {"inbox.read": ["someone.else"]},
    }
    with pytest.raises(DomainPackError):
        parse(raw)


def test_legal_pack_parses():
    pack = _legal_pack()
    assert pack.vertical == "legal"
    assert "contract" in pack.keywords
    assert pack.owner_role == "legal.lead"
    assert set(pack.roles) == {
        "legal.lead", "legal.operator", "legal.approver", "legal.auditor"}
    # Every granted permission is a known, non-admin-floor key (parse enforces it).
    assert "inbox.read" in pack.permission_grants


# ── loader: legal applied end-to-end ────────────────────────────────────────────

def test_legal_applied_domain_dept_redaction_bindings():
    pack = _legal_pack()
    summary = apply_pack(pack)

    # domain + keywords
    dom = domain_registry_store.get_domain("legal")
    assert dom is not None
    assert dom["vertical"] == "legal"
    assert "contract" in dom["keywords"]
    # keyword map (drives auto-detect) now includes legal
    assert "legal" in domain_registry_store.get_keyword_map()

    # NIST profile seeded
    prof = nist_store.get_profile_row("legal")
    assert prof is not None
    assert prof["delegation_max"] == "L2"

    # department
    dept = departments_store.get_department("legal")
    assert dept is not None
    assert dept["domain"] == "legal"

    # redaction policy
    pol = domain_redaction_store.get_policy("legal", "contract_review")
    assert pol is not None
    assert pol["mask_identity"] is True
    assert pol["preserve_deidentified_amounts"] is True

    # tenant bindings
    for tenant in ("fptshop", "long_chau"):
        bound = {r["domain_id"] for r in tenant_domains_store.list_for_tenant(tenant)}
        assert "legal" in bound

    assert summary["domain"] == "created"
    assert summary["dept"] == "created"


def test_legal_grants_in_matrix():
    pack = _legal_pack()
    apply_pack(pack)
    # The legal roles now appear on the generic permissions they were granted.
    assert "legal.auditor" in rbac_permissions_store.get_roles("inbox.read")
    assert "legal.lead" in rbac_permissions_store.get_roles("inbox.write")
    assert "legal.operator" not in rbac_permissions_store.get_roles("policy.read")
    assert "legal.lead" in rbac_permissions_store.get_roles("builder.publish")
    assert "legal.approver" in rbac_permissions_store.get_roles("domain_pack.review")
    # Additive: the original finance roles are still present.
    assert "finance.tax_lead" in rbac_permissions_store.get_roles("inbox.read")


# ── loader: idempotency ─────────────────────────────────────────────────────────

def test_apply_pack_idempotent():
    pack = _legal_pack()
    first = apply_pack(pack)
    assert first["domain"] == "created"
    second = apply_pack(pack)
    # second run is a no-op for skip-if-exists steps
    assert second["domain"] == "exists"
    assert second["dept"] == "exists"
    assert second["nist"] == "exists"
    # grants already satisfied → nothing re-applied
    assert second["grants_applied"] == []

    # No duplicate domain / dept rows.
    domains = [d["slug"] for d in domain_registry_store.list_domains(active_only=False)]
    assert domains.count("legal") == 1
    depts = [d["slug"] for d in departments_store.list_departments(enabled_only=False)]
    assert depts.count("legal") == 1

    # Matrix stable after the second run.
    assert "legal.auditor" in rbac_permissions_store.get_roles("inbox.read")


def test_apply_pack_does_not_clobber_admin_edit():
    """Seed-only: an admin edit after the first apply is NOT overwritten on re-run."""
    pack = _legal_pack()
    apply_pack(pack)
    # Admin tightens the NIST profile.
    nist_store.update_profile("legal", updated_by="admin",
                              delegation_max="L1")
    apply_pack(pack)  # re-run must NOT reset it back to L2
    assert nist_store.get_profile_row("legal")["delegation_max"] == "L1"


# ── ecommerce pack (spec docs/specs/ecommerce-domain-pack.html) ────────────────

def test_ecommerce_pack_parses():
    pack = _ecommerce_pack()
    assert pack.vertical == "ecommerce"
    assert "order" in pack.keywords
    assert pack.owner_role == "ecommerce.lead"
    assert pack.default_approver_role == "ecommerce.approver"
    assert set(pack.roles) == {
        "ecommerce.lead", "ecommerce.operator",
        "ecommerce.approver", "ecommerce.auditor"}
    assert "inbox.read" in pack.permission_grants


def test_ecommerce_roles_in_valid_roles():
    """Code half present: the loader would silently DROP grants otherwise."""
    pack = _ecommerce_pack()
    for role in pack.roles:
        assert role in VALID_ROLES, f"{role} missing from auth.VALID_ROLES"


def test_ecommerce_applied_domain_dept_redaction_bindings():
    pack = _ecommerce_pack()
    summary = apply_pack(pack)

    dom = domain_registry_store.get_domain("ecommerce")
    assert dom is not None
    assert dom["vertical"] == "ecommerce"
    assert "order" in dom["keywords"]
    assert "ecommerce" in domain_registry_store.get_keyword_map()

    prof = nist_store.get_profile_row("ecommerce")
    assert prof is not None
    assert prof["delegation_max"] == "L3"
    assert prof["amount_threshold_vnd"] == 50_000_000

    dept = departments_store.get_department("ecommerce")
    assert dept is not None
    assert dept["domain"] == "ecommerce"

    pol = domain_redaction_store.get_policy("ecommerce", "order_analysis")
    assert pol is not None
    assert pol["mask_identity"] is True
    assert pol["preserve_deidentified_amounts"] is True

    for tenant in ("fptshop", "long_chau"):
        bound = {r["domain_id"] for r in tenant_domains_store.list_for_tenant(tenant)}
        assert "ecommerce" in bound

    assert summary["domain"] == "created"
    assert summary["dept"] == "created"
    assert summary["skipped_roles"] == []


def test_ecommerce_grants_in_matrix():
    pack = _ecommerce_pack()
    apply_pack(pack)
    assert "ecommerce.auditor" in rbac_permissions_store.get_roles("inbox.read")
    assert "ecommerce.lead" in rbac_permissions_store.get_roles("inbox.write")
    assert "ecommerce.operator" not in rbac_permissions_store.get_roles("policy.read")
    assert "ecommerce.lead" in rbac_permissions_store.get_roles("builder.publish")
    assert "ecommerce.approver" in rbac_permissions_store.get_roles("domain_pack.review")
    # Additive: pre-existing finance roles survive.
    assert "finance.tax_lead" in rbac_permissions_store.get_roles("inbox.read")


def test_ecommerce_apply_idempotent():
    pack = _ecommerce_pack()
    first = apply_pack(pack)
    assert first["domain"] == "created"
    second = apply_pack(pack)
    assert second["domain"] == "exists"
    assert second["dept"] == "exists"
    assert second["nist"] == "exists"
    assert second["grants_applied"] == []

    domains = [d["slug"] for d in domain_registry_store.list_domains(active_only=False)]
    assert domains.count("ecommerce") == 1


def test_verify_domain_pack_script_reports_ok():
    """scripts.verify_domain_pack: code-only gate passes pre-apply; full check
    fails before apply (missing DB rows) and passes after apply."""
    from scripts.verify_domain_pack import verify

    gate = verify("ecommerce", code_only=True)
    assert gate["ok"] is True

    before = verify("ecommerce")
    assert before["ok"] is False  # DB half not applied yet

    apply_pack(_ecommerce_pack())
    after = verify("ecommerce")
    assert after["ok"] is True, [c for c in after["checks"] if not c["ok"]]


def test_verify_domain_pack_unknown_slug():
    from scripts.verify_domain_pack import verify

    with pytest.raises(KeyError):
        verify("no_such_pack")


# ── marketing pack (spec teams-new-ai-native-redesign.html T-6.2) ──────────────

def test_marketing_pack_parses():
    pack = _marketing_pack()
    assert pack.vertical == "marketing"
    assert "social" in pack.keywords
    assert pack.owner_role == "marketing.lead"
    assert pack.default_approver_role == "marketing.publisher"
    # marketing.approver added for MKT-03 HITL approval (762c7abc, #2209).
    assert set(pack.roles) == {
        "marketing.lead", "marketing.editor", "marketing.planner",
        "marketing.publisher", "marketing.analyst", "marketing.approver"}
    assert "inbox.read" in pack.permission_grants


def test_marketing_roles_in_valid_roles():
    """Code half present: the loader would silently DROP grants otherwise."""
    pack = _marketing_pack()
    for role in pack.roles:
        assert role in VALID_ROLES, f"{role} missing from auth.VALID_ROLES"


def test_marketing_applied_domain_dept_redaction_bindings():
    pack = _marketing_pack()
    summary = apply_pack(pack)

    dom = domain_registry_store.get_domain("marketing")
    assert dom is not None
    assert dom["vertical"] == "marketing"
    assert "social" in dom["keywords"]
    assert "marketing" in domain_registry_store.get_keyword_map()

    prof = nist_store.get_profile_row("marketing")
    assert prof is not None
    assert prof["delegation_max"] == "L2"

    dept = departments_store.get_department("marketing")
    assert dept is not None
    assert dept["domain"] == "marketing"

    pol = domain_redaction_store.get_policy("marketing", "content_review")
    assert pol is not None
    assert pol["mask_identity"] is True

    for tenant in ("fptshop", "long_chau"):
        bound = {r["domain_id"] for r in tenant_domains_store.list_for_tenant(tenant)}
        assert "marketing" in bound

    assert summary["domain"] == "created"
    assert summary["dept"] == "created"
    assert summary["skipped_roles"] == []


def test_marketing_grants_in_matrix():
    pack = _marketing_pack()
    apply_pack(pack)
    assert "marketing.analyst" in rbac_permissions_store.get_roles("inbox.read")
    assert "marketing.editor" in rbac_permissions_store.get_roles("inbox.write")
    assert "marketing.editor" not in rbac_permissions_store.get_roles("policy.read")
    assert "marketing.lead" in rbac_permissions_store.get_roles("builder.publish")
    assert "marketing.publisher" in rbac_permissions_store.get_roles("domain_pack.review")
    # Additive: pre-existing finance roles survive.
    assert "finance.tax_lead" in rbac_permissions_store.get_roles("inbox.read")


def test_marketing_apply_idempotent():
    pack = _marketing_pack()
    first = apply_pack(pack)
    assert first["domain"] == "created"
    second = apply_pack(pack)
    assert second["domain"] == "exists"
    assert second["dept"] == "exists"
    assert second["nist"] == "exists"
    assert second["grants_applied"] == []

    domains = [d["slug"] for d in domain_registry_store.list_domains(active_only=False)]
    assert domains.count("marketing") == 1


# ── ams pack (spec approver-executor-split.html R-7 / D-5) ──────────────────────

_AMS_ROLES = {"ams.lead", "ams.operator", "ams.approver", "ams.auditor"}


def test_ams_pack_parses():
    pack = _ams_pack()
    assert pack.vertical == "ams"
    assert "jira" in pack.keywords
    assert pack.owner_role == "ams.lead"
    assert pack.default_approver_role == "ams.approver"
    assert set(pack.roles) == _AMS_ROLES


def test_ams_roles_in_valid_roles():
    """Code half present: the loader would silently DROP grants otherwise."""
    for role in _ams_pack().roles:
        assert role in VALID_ROLES, f"{role} missing from auth.VALID_ROLES"


def test_ams_applied_domain_dept_redaction_bindings():
    summary = apply_pack(_ams_pack())

    dom = domain_registry_store.get_domain("ams")
    assert dom is not None
    assert dom["vertical"] == "ams"
    assert "ams" in domain_registry_store.get_keyword_map()
    assert nist_store.get_profile_row("ams")["delegation_max"] == "L2"
    assert departments_store.get_department("ams")["domain"] == "ams"
    assert domain_redaction_store.get_policy("ams", "access_request_review") is not None
    for tenant in ("fptshop", "long_chau"):
        bound = {r["domain_id"] for r in tenant_domains_store.list_for_tenant(tenant)}
        assert "ams" in bound
    assert summary["skipped_roles"] == []


def test_ams_grants_follow_d5_table():
    """D-5: approver decides, operator executes, lead owns/publishes, auditor reads audit."""
    apply_pack(_ams_pack())
    roles = rbac_permissions_store.get_roles
    for key in ("approvals.decide", "approvals.inbox_read", "sse.approvals",
                "policy.read", "runs.resolve_unverified", "runs.read_details"):
        assert "ams.approver" in roles(key), key
    for key in ("runs.trigger", "inbox.write", "mcp.invoke", "uploads.preview"):
        assert "ams.operator" in roles(key), key
    for key in ("builder.publish", "workflows.manage", "runs.trigger", "mcp.invoke"):
        assert "ams.lead" in roles(key), key
    for key in ("audit.read", "runs.audit_export", "policy.read"):
        assert "ams.auditor" in roles(key), key
    # Separation of duties: only ams.approver decides; no KB authoring for AMS roles.
    assert not ({"ams.operator", "ams.lead", "ams.auditor"} & set(roles("approvals.decide")))
    for key in ("kb.admin", "kb.faq.edit", "session_vault.fetch_invoice", "datasets.raw_read"):
        assert not (_AMS_ROLES & set(roles(key))), key
    assert "ams.operator" not in roles("policy.read")
    # Additive: pre-existing finance roles survive.
    assert "finance.approver" in roles("approvals.decide")


def test_ams_apply_idempotent():
    pack = _ams_pack()
    assert apply_pack(pack)["domain"] == "created"
    second = apply_pack(pack)
    assert second["domain"] == "exists"
    assert second["grants_applied"] == []


def test_verify_domain_pack_ams_ok():
    from scripts.verify_domain_pack import verify

    assert verify("ams", code_only=True)["ok"] is True
    apply_pack(_ams_pack())
    after = verify("ams")
    assert after["ok"] is True, [c for c in after["checks"] if not c["ok"]]


# ── grants never reference an unknown role ──────────────────────────────────────

def test_bogus_role_grant_skipped_matrix_unchanged():
    before = list(rbac_permissions_store.get_roles("inbox.read"))
    bogus = DomainPack(
        slug="ghost", name="Ghost", vertical="ghost",
        roles=("ghost.role",),
        permission_grants={"inbox.read": ("ghost.role",)},
    )
    summary = apply_pack(bogus)
    assert "ghost.role" not in VALID_ROLES
    assert "ghost.role" in summary["skipped_roles"]
    # The matrix for inbox.read is unchanged (no unknown role written).
    after = list(rbac_permissions_store.get_roles("inbox.read"))
    assert after == before
    assert "ghost.role" not in after


# ── apply_all_packs fail-safe ───────────────────────────────────────────────────

def test_apply_all_packs_skips_malformed(tmp_path):
    good = {
        "slug": "good", "name": "Good", "vertical": "good",
        "department": {"slug": "good", "name": "Good"},
    }
    (tmp_path / "good.json").write_text(json.dumps(good), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{ not valid json", encoding="utf-8")
    (tmp_path / "invalid.json").write_text(
        json.dumps({"name": "no slug"}), encoding="utf-8")

    results = apply_all_packs(str(tmp_path))
    slugs = {r["slug"] for r in results}
    # The good pack applied; the malformed/invalid ones were skipped (not crashed).
    assert "good" in slugs
    assert domain_registry_store.get_domain("good") is not None


def test_load_pack_files_skips_bad_file(tmp_path):
    (tmp_path / "ok.json").write_text(
        json.dumps({"slug": "ok", "name": "OK", "vertical": "ok"}),
        encoding="utf-8")
    (tmp_path / "bad.json").write_text("nope", encoding="utf-8")
    packs = load_pack_files(str(tmp_path))
    assert {p.slug for p in packs} == {"ok"}


# ── the ``insights`` block, #3370 (spec insights-ticket-dashboard §Design 9b) ─

_INTAKE = {"workflow": "wf_in", "ticket_step": "s_read", "title_field": "summary"}
_DATED_INTAKE = {**_INTAKE, "read_skill": "skill_read", "created_field": "created",
                 "monitor_field": "monitor_name"}


def _insights(block: dict) -> DomainPack:
    return parse({"slug": "dept_x", "name": "Dept X", "insights": block})


def test_insights_new_keys_are_valid_and_parsed():
    cfg = _insights({
        "intake": _DATED_INTAKE,
        "conclude": {"workflow": "wf_done", "hold_path": ["s_reply", "rows", "0", "keep"]},
        "transitions": {"write_skill": "skill_write", "list_skill": "skill_list"}}).insights
    assert (cfg.intake.read_skill, cfg.intake.created_field, cfg.intake.monitor_field) == (
        "skill_read", "created", "monitor_name")
    assert cfg.conclude.hold_path == ("s_reply", "rows", "0", "keep")
    assert (cfg.transitions.write_skill, cfg.transitions.list_skill) == (
        "skill_write", "skill_list")
    assert (cfg.transitions.write_tool, cfg.transitions.list_tool) == (None, None)
    tools = _insights({"transitions": {"write_skill": "a", "list_skill": "b",
                                       "write_tool": "t_w", "list_tool": "t_l"}}).insights
    assert (tools.transitions.write_tool, tools.transitions.list_tool) == ("t_w", "t_l")


def test_insights_new_keys_are_optional():
    cfg = _insights({"intake": _INTAKE, "conclude": {"workflow": "wf_done"}}).insights
    assert (cfg.intake.read_skill, cfg.intake.created_field, cfg.intake.monitor_field) == (
        None, None, None)
    assert cfg.conclude.hold_path is None and cfg.transitions is None
    # a skill alone (nothing read from it yet) is fine
    assert _insights({"intake": {**_INTAKE, "read_skill": "s"}}).insights.intake.read_skill == "s"


@pytest.mark.parametrize("block,needle", [
    ({"intake": {**_DATED_INTAKE, "created": "x"}}, "unknown key"),
    ({"conclude": {"workflow": "w", "hold_flag": ["a"]}}, "unknown key"),
    ({"transitions": {"write_skill": "a", "list_skill": "b", "status_read": {}}}, "unknown key"),
    ({"transitions": {"write_skill": "a", "list_skill": "b"}, "other": {}}, "unknown key"),
    ({"intake": {**_INTAKE, "read_skill": "s", "created_field": "created"}}, "together"),
    ({"intake": {**_INTAKE, "read_skill": "s", "monitor_field": "m"}}, "together"),
    ({"intake": {**_INTAKE, "created_field": "created", "monitor_field": "m"}}, "read_skill"),
    ({"intake": {**_INTAKE, "read_skill": ""}}, "non-empty string"),
    ({"conclude": {"workflow": "w", "hold_path": []}}, "non-empty list"),
    ({"conclude": {"workflow": "w", "hold_path": ["a", ""]}}, "non-empty list"),
    ({"transitions": {"write_skill": "a"}}, "non-empty string"),
    ({"transitions": {"list_skill": "b"}}, "non-empty string"),
    ({"transitions": []}, "must be an object"),
    ({"transitions": {"write_skill": "a", "list_skill": "b", "write_tool": ""}},
     "non-empty string"),
    ({"transitions": {"write_skill": "a", "list_skill": "b", "list_tool": 5}},
     "non-empty string"),
])
def test_insights_bad_new_keys_fail_loud(block, needle):
    with pytest.raises(DomainPackError, match=needle):
        _insights(block)


def test_ams_pack_declares_what_the_dashboard_reads():
    cfg = _ams_pack().insights
    assert (cfg.intake.read_skill, cfg.intake.created_field, cfg.intake.monitor_field) == (
        "mcp_jira_jira_get_issue", "created", "monitor")
    assert cfg.conclude.hold_path == ("s01b_reply_check", "rows_derived", "0", "keep_status_run")
    assert (cfg.transitions.write_skill, cfg.transitions.list_skill) == (
        "mcp_jira_write_jira_transition", "mcp_jira_jira_get_transitions")
    # the ledger of a workflow step names only the tool, never the skill (#3377)
    assert (cfg.transitions.write_tool, cfg.transitions.list_tool) == (
        "jira_transition", "jira_get_transitions")
