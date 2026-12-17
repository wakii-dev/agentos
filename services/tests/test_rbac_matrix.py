"""RBAC permission-matrix tests (config-sot P4, §3D).

Covers:
  * catalog completeness — every migrated endpoint tuple has a permission whose
    code-default reproduces the old tuple EXACTLY (behaviour parity);
  * the permission registry validates against VALID_ROLES at import (fail-on-boot);
  * require_permission allows the code-default roles, denies others;
  * a DB override changes the allowed set (get_roles reflects it);
  * DB error / missing row → code default (fail-safe DENY, proven);
  * set_roles rejects roles ∉ VALID_ROLES + empty;
  * admin-floor guard — can't orphan platform.admin on admin-class permissions;
  * 403 for a non-admin on the admin routes; audit + history written;
  * full behaviour parity: the migrated endpoints gate the SAME roles by default.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import permissions as perms
from services.api.app import app, get_store
from services.api.auth import IMPLICIT_ROLES, VALID_ROLES, make_dev_token, require_permission
from services.runtime import rbac_permissions_store as rbac_store


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean():
    rbac_store.reset_store()
    yield
    rbac_store.reset_store()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


_ADMIN = "admin.platform"          # platform.admin
_NON_ADMIN = "finance.approver"    # finance.approver only


# ── Catalog completeness + parity with the OLD hardcoded tuples ───────────────

# The authoritative pre-migration tuples (copied verbatim from the routers at the
# time of migration). The seeded default for each permission MUST equal these — so
# every endpoint gates the SAME roles by default (behaviour parity).
_FINANCE_READ = ("finance.tax_lead", "finance.operator", "finance.approver",
                 "finance.auditor", "platform.admin")
_OWNER_WRITE = ("finance.tax_lead", "platform.admin")
_BUILDER = ("workflow.publish", "builder.finance", "builder.tax", "platform.admin")
_AUTHORING = ("builder.finance", "builder.tax", "finance.tax_lead",
              "finance.operator", "platform.admin")
_REVIEWER = ("finance.approver", "platform.admin")
# kb-v2-port R-12 / AD-S0-1: the HR content roles hold the KB keys by code default.
# + kb.author / kb.lead (spec kb-doc-faq-lifecycle D-3: the 2-level chain's roles).
_KB_HR = ("hr.operator", "hr.lead", "hr.approver", "kb.author", "kb.lead")
_INBOX_WRITE = ("finance.tax_lead", "finance.operator", "finance.approver", "platform.admin")
_POLICY_READ = ("finance.tax_lead", "finance.approver", "finance.auditor", "platform.admin")
_SSE_APPROVALS = ("finance.approver", "finance.tax_lead", "platform.admin")
_CROSS_DOMAIN = ("finance.tax_lead", "finance.operator", "finance.approver", "platform.admin")
# recording.manage is now OPEN to any authenticated user (= teams.list / VALID_ROLES).
# Recording is a STEP of the open team-creation workflow ("Dạy worker (ghi lại thao tác)"),
# so it must not be gated narrower than the flow that contains it. Deliberately widened
# from the legacy ("finance.tax_lead", "platform.admin") finance-only default — credential
# safety is per-user ownership + tenant isolation, not this role gate.
_RECORDING_MANAGE = tuple(sorted(VALID_ROLES - IMPLICIT_ROLES))
_UPLOADS_PREVIEW = ("finance.tax_lead", "finance.operator", "platform.admin")
_AUDIT_READ = ("finance.auditor", "finance.tax_lead", "platform.admin")
_APPROVALS_INBOX_READ = ("finance.approver", "finance.tax_lead", "platform.admin")
_ADMIN_ONLY = ("platform.admin",)
# Every valid app role — the code-default snapshot of an "open to any authenticated
# user" permission (``open_to_all=True`` resolves dynamically to this set).
_ALL_VALID_ROLES = tuple(sorted(VALID_ROLES - IMPLICIT_ROLES))
# v3-identity-access-layer R-1 / D-2: "every app role" EXCLUDES the implicit
# tenant.member; the three baseline permissions name it explicitly on top.
_BASELINE = (*_ALL_VALID_ROLES, "tenant.member")
# role-parameterization P1: the ~20 former role-decorator sites folded into the matrix.
_APPROVALS_DECIDE = ("finance.approver", "platform.admin")
_RUNS_TRIGGER = ("finance.tax_lead", "finance.operator", "hr.operator", "hr.lead",
                 "platform.admin")  # #2708: HR runs its own processes
_RUNS_AUDIT_EXPORT = ("finance.auditor", "platform.admin")
_DATASETS_RAW_READ = ("finance.tax_lead", "finance.operator", "finance.auditor")
# skill_type.list = dedup(propose ∪ review), preserving discovery order.
_SKILL_TYPE_LIST = tuple(dict.fromkeys((*_AUTHORING, *_REVIEWER)))

_EXPECTED_DEFAULTS = {
    "metrics.read": _FINANCE_READ,
    "metrics.write": _OWNER_WRITE,
    "diagnosis.read": _FINANCE_READ,
    "diagnosis.write": _OWNER_WRITE,
    "goals.read": _FINANCE_READ,
    "goals.write": _OWNER_WRITE,
    "inbox.read": _FINANCE_READ,
    "inbox.write": _INBOX_WRITE,
    "mcp.invoke": _AUTHORING,
    "mcp.admin": _ADMIN_ONLY,
    # mcp-enabler T-7: own PAT = self-service (open_to_all); others' = admin floor.
    "mcp.credential.manage": tuple(sorted(VALID_ROLES - IMPLICIT_ROLES)),
    "mcp.credential.admin": _ADMIN_ONLY,
    # spec approval-policy-admin R-1: auto-approval policy (platform admin only).
    "auto_approval.admin": _ADMIN_ONLY,
    # spec hr-07b-econtract-signing-reminder R-23: a tenant's named FPT Chat bot tokens.
    "notify.bot.admin": _ADMIN_ONLY,
    "builder.publish": _BUILDER,
    "builder_v3.assist": _BUILDER,
    "skill_type.propose": _AUTHORING,
    "skill_type.review": _REVIEWER,
    "skill_type.list": _SKILL_TYPE_LIST,
    "domain_pack.review": _REVIEWER,
    "cross_domain.run": _CROSS_DOMAIN,
    "policy.read": _POLICY_READ,
    "sse.run": _FINANCE_READ,
    "sse.approvals": _SSE_APPROVALS,
    "admin_flags.manage": _ADMIN_ONLY,
    "tenants.admin": _ADMIN_ONLY,
    "domains.admin": _ADMIN_ONLY,
    "workers.admin": _ADMIN_ONLY,
    "rbac.admin": _ADMIN_ONLY,
    # teams.list — owner-scoped draft listing; open to any authenticated user.
    # open_to_all=True → resolves dynamically to current VALID_ROLES (DB row ignored,
    # NOT matrix-overridable). default_roles snapshot stays _ALL_ROLES (fallback).
    # See spec docs/specs/rbac-open-to-all-drift.html + test_rbac_open_to_all.py.
    "teams.list": tuple(sorted(VALID_ROLES - IMPLICIT_ROLES)),
    # hardcode-cleanup #3: recording library + legacy app.py finance endpoints
    # migrated from role decorators → require_permission (parity-preserving defaults).
    "recording.manage": _RECORDING_MANAGE,
    # SessionVaultPolicy (services/runtime/policy.py) — now matrix-backed. read +
    # test_run open (self-service recording/test-run, ownership-gated in the vault);
    # run-time actions stay finance/approver-scoped.
    "session_vault.read": tuple(sorted(VALID_ROLES - IMPLICIT_ROLES)),
    "session_vault.test_run": tuple(sorted(VALID_ROLES - IMPLICIT_ROLES)),
    "session_vault.fetch_invoice": _UPLOADS_PREVIEW,
    "session_vault.resubmit": _APPROVALS_DECIDE,
    # app.py — file upload into a tenant/session the caller owns; open to any
    # authenticated user. open_to_all=True (resolves dynamically to VALID_ROLES,
    # DB row ignored); default_roles snapshot = _ALL_ROLES (fallback).
    "uploads.create": tuple(sorted(VALID_ROLES - IMPLICIT_ROLES)),
    "uploads.preview": _UPLOADS_PREVIEW,
    "audit.read": _AUDIT_READ,
    "approvals.inbox_read": _APPROVALS_INBOX_READ,
    # sot-closeout A1 admin gates (newly DB-backed catalogs).
    "departments.admin": _ADMIN_ONLY,
    "tools.admin": _ADMIN_ONLY,
    "skill_types.admin": _ADMIN_ONLY,
    "capabilities.admin": _ADMIN_ONLY,
    # role-parameterization P1: the ~20 former role-decorator sites migrated to
    # require_permission, each default tuple reproducing the old decorator EXACTLY.
    "approvals.decide": _APPROVALS_DECIDE,        # app.py POST /approvals/{id}/decide
    "tasks.manage": _OWNER_WRITE,                 # routes_tasks (3 endpoints)
    "sessions.manage": _OWNER_WRITE,              # routes_sessions (5 endpoints)
    "sessions.service_authorize": _OWNER_WRITE,   # routes_sessions service-authorize (POST+DELETE) — migrated from an inline role gate
    "sessions.admin": _ADMIN_ONLY,                # routes_sessions DELETE/transfer
    "workflows.manage": _OWNER_WRITE,             # routes_workflows schedule mgmt
    "runs.trigger": _RUNS_TRIGGER,                # routes_runs POST /runs
    "runs.manage": _OWNER_WRITE,                  # routes_runs cancel/rerun
    "runs.read_details": _FINANCE_READ,           # routes_runs_views contributions/skill-work
    "runs.resolve_unverified": _APPROVALS_DECIDE, # ER-3 typed correction acceptance
    "runs.audit_export": _RUNS_AUDIT_EXPORT,      # routes_runs_views GET /runs/{id}/audit
    "datasets.raw_read": _DATASETS_RAW_READ,      # tenant-scoped accounting dataset catalog/read
    "portal_catalog.admin": _ADMIN_ONLY,          # routes_portal_catalog DELETE
    "onboarding.admin": _ADMIN_ONLY,              # routes_onboarding review queue
    # KB policy chatbot (spec kb-policy-chatbot D-10). kb.read is open to any
    # authenticated employee — the content gate is the KB's own audience +
    # applicability filtering in SQL, not this role tuple. kb.admin is the
    # authoring group (curation is a business-owner job, NOT admin-floor).
    "kb.read": _BASELINE,
    "kb.admin": _AUTHORING + _KB_HR,
    # kb.faq.edit (R-28): same DEFAULT tuple as kb.admin (B 2026-10-08) but a
    # separate key so a tenant can widen FAQ editing via the matrix without also
    # granting document upload/archive.
    "kb.faq.edit": _AUTHORING + _KB_HR,
    # kb-doc-faq-lifecycle review pass 1: lifecycle CONFIG (chain, cancel reasons,
    # thresholds, settings, category owner department) is platform.admin-only so a
    # Cấp 1 / Cấp 2 cannot reshape their own approval path.
    "kb.config": _ADMIN_ONLY,
    # llm-guardrails T-9: content-safety guard admin (policy + decision audit).
    # platform.admin-only, admin-floor (platform governance, like tenants.admin).
    "guard.admin": _ADMIN_ONLY,
    # ── v3 chặng 1 wave 1 (T-2 · T-27 · T-28/T-29 · T-15) ─────────────────────
    # Authoring/self-service verbs are open to any authenticated role (the REAL
    # boundary is row-level ownership + tenant isolation, enforced per row in
    # runtime/workers/roster_store, runtime/skills/rows and
    # api/_workflows_lifecycle_state). The narrow ones are named explicitly:
    # *.publish_wide needs an approver; *.unarchive / transfer_any are admin-floor.
    # workers.* (T-2) — digital-employee roster.
    "workers.read": _ALL_VALID_ROLES,
    "workers.write": _ALL_VALID_ROLES,
    "workers.publish": _OWNER_WRITE,
    # skill.* (T-27) — teaching a skill.
    "skill.read": _ALL_VALID_ROLES,
    "skill.create": _ALL_VALID_ROLES,
    "skill.edit": _ALL_VALID_ROLES,
    "skill.clone": _ALL_VALID_ROLES,
    "skill.publish": _ALL_VALID_ROLES,
    "skill.publish_wide": _REVIEWER,
    "skill.deprecate": _ALL_VALID_ROLES,
    "skill.delete": _ALL_VALID_ROLES,
    "skill.unarchive": _ADMIN_ONLY,
    # digital-worker-factory R-20: library-maintainer review (admin floor for now).
    "skill.library.publish": _ADMIN_ONLY,
    # workflow.* / issue.* (T-28 · T-29) — process lifecycle + report-an-error.
    "workflow.read": _ALL_VALID_ROLES,
    "workflow.create": _ALL_VALID_ROLES,
    "workflow.edit": _ALL_VALID_ROLES,
    "workflow.clone": _ALL_VALID_ROLES,
    "workflow.publish": _ALL_VALID_ROLES,
    "workflow.publish_wide": _REVIEWER,
    "workflow.deprecate": _ALL_VALID_ROLES,
    "workflow.delete": _ALL_VALID_ROLES,
    "workflow.transfer": _ALL_VALID_ROLES,
    "workflow.transfer_any": _ADMIN_ONLY,
    "workflow.unarchive": _ADMIN_ONLY,
    "issue.report": _ALL_VALID_ROLES,
    "issue.triage": _ALL_VALID_ROLES,
    # intent.* (T-15) — same audience + posture as kb.read, which these borrowed
    # before they had their own keys: _ALL_ROLES as the default, but NOT
    # open_to_all, so a tenant can narrow routing via the matrix.
    "intent.route": _BASELINE,
    "intent.confirm": _BASELINE,
    # devices.* (spec docs/specs/v3-device-execution.html O-1/O-6, ADR-0066 §2;
    # registered by handoff v3-device-be IR-D1 via _device_permissions.py). Two
    # postures on purpose: linking the laptop you are ALREADY signed in on is
    # self-service (open_to_all — the real boundary is ownership, scoped by
    # user_sub in the handler), while seeing or retiring SOMEONE ELSE's machine
    # is IT-only and therefore admin-class (see _ADMIN_CLASS below).
    "devices.link": _ALL_VALID_ROLES,
    "devices.manage": _ADMIN_ONLY,
    # spec platform-feedback R-13: every signed-in person (incl. tenant.member) may
    # report; triage is the AI team: admin-class humans; service principals refused in
    # phase 1 (AD-5).
    "feedback.submit": _BASELINE,
    "feedback.triage": _ADMIN_ONLY,
    # spec platform-feedback R-19 / AD-34: every lead role of legacy_role_map (derived
    # in code; listed here as the expected parity value). Not admin-class.
    "feedback.view_domain": ("finance.tax_lead", "hr.lead", "legal.lead", "ecommerce.lead",
                             "marketing.lead", "ams.lead", "kb.lead"),
    # spec platform-feedback R-24 (B 2026-11-17): AMS lead reads every report, read-only.
    "feedback.view_all": ("ams.lead",),
    # spec work-intake R-1 / OQ-2: submit = every signed-in person; manage = admin + every
    # lead role of legacy_role_map (derived in code, admin-class); view_all = admin, read-only.
    "work_intake.submit": _BASELINE,
    "work_intake.manage": ("platform.admin", "finance.tax_lead", "hr.lead", "legal.lead",
                           "ecommerce.lead", "marketing.lead", "ams.lead", "kb.lead"),
    "work_intake.view_all": _ADMIN_ONLY,
    # spec approvals-rejected-block-failed-runs R-6/D-4 (_approval_scope.py): who sees the
    # decided approvals + failed-run rows of their domain, and who may re-run / resolve one.
    "approvals.view_domain": ("ams.lead", "ams.auditor"),
    "approvals.failed_runs.act": ("ams.lead", "ams.operator", "ams.approver"),
    # spec insights-ticket-dashboard §Design 1b: admin + every lead role of legacy_role_map
    # (derived in code); the department comes from principal_pairs rank "lead". Not admin-class.
    "insights.view_domain": ("platform.admin", "finance.tax_lead", "hr.lead", "legal.lead",
                             "ecommerce.lead", "marketing.lead", "ams.lead", "kb.lead"),
    # spec cross-tenant-staff R-1 (_people_permissions.py): the domain leads + admin.
    "people.cross_tenant.manage": ("finance.tax_lead", "hr.lead", "legal.lead",
                                   "ecommerce.lead", "marketing.lead", "ams.lead",
                                   "platform.admin"),
}

# Permissions whose default set is platform.admin-only (admin-floor class).
_ADMIN_CLASS = {"admin_flags.manage", "tenants.admin", "domains.admin",
                "workers.admin", "rbac.admin",
                "departments.admin", "tools.admin", "skill_types.admin",
                "capabilities.admin",
                # role-parameterization P1 admin-floor gates.
                "sessions.admin", "portal_catalog.admin", "onboarding.admin",
                # llm-guardrails T-9 content-safety guard admin.
                "guard.admin",
                # kb-doc-faq-lifecycle review pass 1: KB lifecycle configuration.
                "kb.config",
                # spec mcp-enablement R-2/R-12: MCP catalog admin.
                "mcp.admin", "mcp.credential.admin",
                # v3 wave 1: restoring an archived skill/workflow and re-homing
                # SOMEONE ELSE's process are admin-class (handoffs IR-S3 / IR-L1).
                "skill.unarchive", "workflow.transfer_any", "workflow.unarchive",
                # digital-worker-factory R-20: publishing a shared library definition.
                "skill.library.publish",
                # v3-device-execution O-1: retiring a lost laptop that belongs to
                # someone else must stay reachable for IT, so platform.admin can
                # never be matrix-removed from it (_device_permissions.py).
                "devices.manage",
                # spec platform-feedback R-13: AI-team triage of feedback reports.
                "feedback.triage",
                # spec work-intake R-1 / OQ-2: managing the Oshin số registry.
                "work_intake.manage",
                # spec approval-policy-admin R-1: auto-approval policy of approval steps.
                "auto_approval.admin",
                # spec hr-07b-econtract-signing-reminder R-23: named FPT Chat bot tokens.
                "notify.bot.admin"}


class TestCatalogCompleteness:
    def test_every_migrated_tuple_has_a_permission(self):
        # Every key in the expected map exists in the registry, and vice-versa
        # (no orphan permission, no missing migration).
        assert set(perms.PERMISSIONS) == set(_EXPECTED_DEFAULTS)

    def test_seed_default_matches_old_tuple_exactly(self):
        # Behaviour parity: the code default == the pre-migration hardcoded tuple.
        for key, expected in _EXPECTED_DEFAULTS.items():
            assert tuple(perms.default_roles(key)) == expected, key

    def test_defaults_subset_of_valid_roles(self):
        for key, perm in perms.PERMISSIONS.items():
            assert set(perm.default_roles) <= set(VALID_ROLES), key
            assert perm.default_roles, key  # non-empty

    def test_admin_floor_flag_matches_admin_class(self):
        floor = {k for k, p in perms.PERMISSIONS.items() if p.admin_floor}
        assert floor == _ADMIN_CLASS

    def test_admin_floor_keeps_platform_admin(self):
        for key in _ADMIN_CLASS:
            assert perms.ADMIN_FLOOR_ROLE in perms.default_roles(key)


class TestRegistryImportValidation:
    def test_assert_defaults_valid_rejects_unknown_role(self, monkeypatch):
        # A registry with a role ∉ VALID_ROLES must fail the import-time assertion
        # (fail-on-boot, mirroring require_permission).
        bad = dict(perms.PERMISSIONS)
        bad["metrics.read"] = perms.Permission(
            "metrics.read", ("not.a.real.role",), "x")
        monkeypatch.setattr(perms, "_PERMISSION_LIST", tuple(bad.values()))
        with pytest.raises(ValueError):
            perms._assert_defaults_valid()

    def test_assert_rejects_implicit_role_on_admin_floor_default(self, monkeypatch):
        # R-1: an admin-class code default can never grant the implicit baseline role.
        bad = dict(perms.PERMISSIONS)
        bad["tenants.admin"] = perms.Permission(
            "tenants.admin", ("platform.admin", "tenant.member"), "x", admin_floor=True)
        monkeypatch.setattr(perms, "_PERMISSION_LIST", tuple(bad.values()))
        with pytest.raises(ValueError, match="implicit"):
            perms._assert_defaults_valid()

    def test_assert_rejects_admin_floor_without_admin(self, monkeypatch):
        bad = dict(perms.PERMISSIONS)
        bad["tenants.admin"] = perms.Permission(
            "tenants.admin", ("finance.tax_lead",), "x", admin_floor=True)
        monkeypatch.setattr(perms, "_PERMISSION_LIST", tuple(bad.values()))
        with pytest.raises(ValueError):
            perms._assert_defaults_valid()


class TestRequirePermissionConstruction:
    def test_unknown_permission_fails_at_construction(self):
        # Mirrors require_permission: a typo'd permission key crashes the dependency
        # construction (→ would fail the API boot), not silently 403 in prod.
        with pytest.raises(ValueError):
            require_permission("nope.not.a.permission")

    def test_all_registry_keys_construct(self):
        for key in perms.PERMISSIONS:
            assert require_permission(key) is not None


# ── get_roles resolution: code default, DB override, fail-safe ────────────────

class TestGetRolesResolution:
    def test_code_default_when_no_override(self):
        assert rbac_store.get_roles("metrics.read") == list(_FINANCE_READ)

    def test_db_override_changes_allowed_set(self):
        rbac_store.set_roles("metrics.read", ["finance.auditor"], updated_by="admin.platform")
        assert rbac_store.get_roles("metrics.read") == ["finance.auditor"]

    def test_override_sanitised_to_valid_roles(self):
        # Store-layer: an override row carrying an unknown role is sanitised on
        # READ (never grants an unknown role); only the valid subset survives.
        from services.runtime.rbac_permissions_store import _sanitise_override
        assert _sanitise_override("metrics.read", ["finance.auditor", "ghost.role"]) == ["finance.auditor"]
        # A row with NO valid role left → None → caller falls back to code default.
        assert _sanitise_override("metrics.read", ["ghost.role"]) is None
        assert _sanitise_override("metrics.read", "not-a-list") is None

    def test_db_error_falls_back_to_code_default(self, monkeypatch):
        # FAIL-SAFE DENY proof: a store that raises on get() → get_roles returns
        # the in-code DEFAULT (never broader, never empty), uncached.
        rbac_store.reset_store()

        class _Boom:
            def get(self, key):
                raise RuntimeError("db down")

        monkeypatch.setattr(rbac_store, "_get_store", lambda: _Boom())
        rbac_store.reset_cache()
        assert rbac_store.get_roles("metrics.read") == list(_FINANCE_READ)
        assert rbac_store.get_roles("tenants.admin") == list(_ADMIN_ONLY)

    def test_missing_row_falls_back_to_code_default(self, monkeypatch):
        rbac_store.reset_store()

        class _Empty:
            def get(self, key):
                return None  # row missing

        monkeypatch.setattr(rbac_store, "_get_store", lambda: _Empty())
        rbac_store.reset_cache()
        assert rbac_store.get_roles("goals.write") == list(_OWNER_WRITE)


# ── set_roles validation + admin-floor guard ──────────────────────────────────

class TestSetRolesValidation:
    def test_rejects_unknown_role(self):
        with pytest.raises(rbac_store.RbacValidationError):
            rbac_store.set_roles("metrics.read", ["ghost.role"], updated_by="admin.platform")

    def test_rejects_empty(self):
        with pytest.raises(rbac_store.RbacValidationError):
            rbac_store.set_roles("metrics.read", [], updated_by="admin.platform")

    def test_rejects_unknown_permission(self):
        with pytest.raises(rbac_store.RbacNotFoundError):
            rbac_store.set_roles("nope.permission", ["platform.admin"], updated_by="admin.platform")

    def test_requires_updated_by(self):
        with pytest.raises(rbac_store.RbacValidationError):
            rbac_store.set_roles("metrics.read", ["platform.admin"], updated_by="  ")

    def test_admin_floor_guard_blocks_orphaning_admin(self):
        # An admin-class permission MUST keep platform.admin — a write that drops it
        # is refused (an admin can never lock all admins out).
        with pytest.raises(rbac_store.RbacValidationError):
            rbac_store.set_roles("tenants.admin", ["finance.tax_lead"], updated_by="admin.platform")

    def test_admin_floor_allows_widening_with_admin_kept(self):
        # Adding another role is fine AS LONG AS platform.admin stays.
        out = rbac_store.set_roles(
            "tenants.admin", ["platform.admin", "finance.tax_lead"], updated_by="admin.platform")
        assert "platform.admin" in out["roles"]

    def test_non_admin_floor_permission_can_drop_admin(self):
        # A NON-admin-class permission may be re-mapped freely (no floor).
        out = rbac_store.set_roles("metrics.read", ["finance.auditor"], updated_by="admin.platform")
        assert out["roles"] == ["finance.auditor"]


class TestHistoryAndVersion:
    def test_set_writes_history_and_bumps_version(self):
        rbac_store.set_roles("metrics.read", ["finance.auditor"], updated_by="admin.platform")
        rbac_store.set_roles("metrics.read", ["finance.tax_lead", "platform.admin"], updated_by="admin.platform")
        hist = rbac_store.list_history("metrics.read")
        assert len(hist) >= 1  # the prior version(s) are recorded
        cur = next(r for r in rbac_store.list_permissions() if r["permission_key"] == "metrics.read")
        assert cur["version"] >= 2
        assert cur["source"] == "db"


# ── require_permission enforcement via a live endpoint ────────────────────────
# /metrics/value/definitions is gated by ``metrics.read``; it is a pure read with
# no DB dependency, so it exercises the gate cleanly.

class TestRequirePermissionEnforcement:
    PATH = "/metrics/value/definitions"

    def test_allows_code_default_role(self, client):
        # finance.auditor is in the metrics.read default → allowed (not 401/403).
        r = client.get(self.PATH, headers=_hdr("finance.auditor"))
        assert r.status_code not in (401, 403)

    def test_denies_role_outside_default(self, client):
        # builder.tax is NOT in metrics.read default → 403.
        r = client.get(self.PATH, headers=_hdr("builder.tax"))
        assert r.status_code == 403

    def test_db_override_grants_new_role(self, client):
        # Override metrics.read to include builder.tax → now allowed (live, no restart).
        rbac_store.set_roles(
            "metrics.read",
            ["finance.tax_lead", "finance.operator", "finance.approver",
             "finance.auditor", "platform.admin", "builder.tax"],
            updated_by="admin.platform")
        r = client.get(self.PATH, headers=_hdr("builder.tax"))
        assert r.status_code not in (401, 403)

    def test_db_override_revokes_role(self, client):
        # Override metrics.read to admin-only → finance.auditor now denied.
        rbac_store.set_roles("metrics.read", ["platform.admin"], updated_by="admin.platform")
        r = client.get(self.PATH, headers=_hdr("finance.auditor"))
        assert r.status_code == 403


# ── Admin routes (routes_rbac) ────────────────────────────────────────────────

class TestAdminRbacRoutes:
    def test_list_requires_admin(self, client):
        assert client.get("/admin/rbac-permissions", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_list_returns_matrix_for_admin(self, client):
        r = client.get("/admin/rbac-permissions", headers=_hdr(_ADMIN))
        assert r.status_code == 200
        body = r.json()
        keys = {p["permission_key"] for p in body["permissions"]}
        assert keys == set(perms.PERMISSIONS)
        row = next(p for p in body["permissions"] if p["permission_key"] == "metrics.read")
        assert row["roles"] == list(_FINANCE_READ)
        assert row["default_roles"] == list(_FINANCE_READ)
        assert row["source"] == "default"

    def test_roles_endpoint_returns_valid_roles(self, client):
        r = client.get("/admin/roles", headers=_hdr(_ADMIN))
        assert r.status_code == 200
        assert set(r.json()["roles"]) == set(VALID_ROLES)

    def test_roles_endpoint_requires_admin(self, client):
        assert client.get("/admin/roles", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_put_requires_admin(self, client):
        r = client.put("/admin/rbac-permissions/metrics.read",
                       headers=_hdr(_NON_ADMIN), json={"roles": ["platform.admin"]})
        assert r.status_code == 403

    def test_put_sets_roles_and_audits(self, client):
        before = len(_audit("admin.rbac.set"))
        r = client.put("/admin/rbac-permissions/metrics.read",
                       headers=_hdr(_ADMIN), json={"roles": ["finance.auditor", "platform.admin"]})
        assert r.status_code == 200
        assert set(r.json()["roles"]) == {"finance.auditor", "platform.admin"}
        # audit written
        evs = _audit("admin.rbac.set")
        assert len(evs) == before + 1
        assert evs[-1]["payload"]["permission_key"] == "metrics.read"
        # the change is live on the matrix read
        row = next(p for p in client.get("/admin/rbac-permissions", headers=_hdr(_ADMIN)).json()["permissions"]
                   if p["permission_key"] == "metrics.read")
        assert row["source"] == "db"

    def test_put_rejects_unknown_role(self, client):
        r = client.put("/admin/rbac-permissions/metrics.read",
                       headers=_hdr(_ADMIN), json={"roles": ["ghost.role"]})
        assert r.status_code == 422

    def test_put_admin_floor_guard(self, client):
        r = client.put("/admin/rbac-permissions/tenants.admin",
                       headers=_hdr(_ADMIN), json={"roles": ["finance.tax_lead"]})
        assert r.status_code == 422

    def test_put_implicit_role_on_admin_floor_422(self, client):
        # R-1: tenant.member may not be written onto ANY admin-class permission,
        # even with platform.admin kept — admin access is assigned per person.
        for key in sorted(_ADMIN_CLASS):
            r = client.put(f"/admin/rbac-permissions/{key}", headers=_hdr(_ADMIN),
                           json={"roles": ["platform.admin", "tenant.member"]})
            assert r.status_code == 422, key

    def test_put_unknown_permission_404(self, client):
        r = client.put("/admin/rbac-permissions/nope.permission",
                       headers=_hdr(_ADMIN), json={"roles": ["platform.admin"]})
        assert r.status_code == 404

    def test_get_one_with_history(self, client):
        client.put("/admin/rbac-permissions/metrics.read",
                   headers=_hdr(_ADMIN), json={"roles": ["finance.auditor", "platform.admin"]})
        r = client.get("/admin/rbac-permissions/metrics.read", headers=_hdr(_ADMIN))
        assert r.status_code == 200
        assert r.json()["permission"]["permission_key"] == "metrics.read"


def _audit(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]
