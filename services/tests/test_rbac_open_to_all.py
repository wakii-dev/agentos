"""RBAC "open-to-all" permission drift fix (spec docs/specs/rbac-open-to-all-drift.html).

Root cause reproduced + fixed: permissions open to any authenticated user were
seeded into the DB matrix as a FROZEN enumeration of VALID_ROLES. The seed is
``INSERT ... ON CONFLICT DO NOTHING`` so, once a new domain role (ecommerce /
marketing) is added to VALID_ROLES, the stale DB row (which the resolver prefers
over the code default) silently 403s that role on an "open to everyone" endpoint.

Fix (OQ-1 = Cách A): mark these permissions ``open_to_all=True`` and resolve them
DYNAMICALLY to the current VALID_ROLES, IGNORING the DB row entirely — so a new
role is allowed automatically and every env self-heals on deploy (no data
migration). Open-to-all is NOT narrowable via the RBAC admin UI.

Covers:
  * exactly the 5 intended permissions are marked open_to_all;
  * get_roles resolves them to the current VALID_ROLES and ignores a stale/narrow DB row;
  * drift: a role newly added to VALID_ROLES is auto-included;
  * behaviour-preserving: a principal with NO valid role is still denied;
  * a domain-only principal (ecommerce.operator) is now allowed (the original bug);
  * non-open permissions are unchanged (DB override → code default still honored);
  * set_roles / the admin PUT route reject edits to an open-to-all permission;
  * list_permissions marks them source="open_all".
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import permissions as perms
from services.api.app import app
from services.api.auth import IMPLICIT_ROLES, Principal, VALID_ROLES, make_dev_token
from services.api.authz_evaluator import authorize
from services.runtime import rbac_permissions_store as rbac_store
from services.runtime import user_domain_assignments_store

# The exact set of permissions that must be open to any authenticated user.
# v3 chặng 1 wave 1 added the self-service authoring verbs of the three slices
# (handoffs workforce-be IR-W1 · skills IR-S3 · lifecycle IR-L1): composing or
# teaching YOUR OWN digital employee / skill / process is self-service, and the
# real boundary is row-level ownership + tenant isolation, not this role tuple.
# Deliberately NOT here: *.publish_wide (approver), *.unarchive + transfer_any
# (admin-floor), workers.publish (sharing beyond yourself), and intent.* (same
# _ALL_ROLES default as kb.read but matrix-overridable, so not open_to_all).
_OPEN_TO_ALL = {
    "teams.list", "recording.manage", "session_vault.read",
    "session_vault.test_run", "uploads.create",
    # T-2 — digital-employee roster.
    "workers.read", "workers.write",
    # T-27 — skills.
    "skill.read", "skill.create", "skill.edit", "skill.clone", "skill.publish",
    "skill.deprecate", "skill.delete",
    # T-28 / T-29 — workflow lifecycle + report-an-error.
    "workflow.read", "workflow.create", "workflow.edit", "workflow.clone",
    "workflow.publish", "workflow.deprecate", "workflow.delete",
    "workflow.transfer", "issue.report", "issue.triage",
    # v3-device-execution O-1 (ADR-0066 §2, handoff v3-device-be IR-D1): pairing
    # or retiring YOUR OWN machine is self-service, same posture as the verbs
    # above — ownership (user_sub) is the boundary, not this role tuple. Its
    # sibling devices.manage (someone else's machine) is deliberately NOT here:
    # that one is admin-floor.
    "devices.link",
    # mcp-enabler T-7: registering / binding YOUR OWN MCP credential (owner-scoped rows).
    "mcp.credential.manage",
}


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean():
    rbac_store.reset_store()
    user_domain_assignments_store.reset_store()
    yield
    rbac_store.reset_store()
    user_domain_assignments_store.reset_store()


#: "Every app role" — VALID_ROLES minus the implicit, server-derived roles
#: (spec v3-identity-access-layer D-2: tenant.member never rides open-to-all).
_APP_ROLES = frozenset(VALID_ROLES - IMPLICIT_ROLES)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _human(roles: list[str], tenant: str | None = "fptshop",
           username: str = "u.test") -> Principal:
    return Principal(username=username, email="", name="", roles=roles,
                     groups=[], tenant_id=tenant)


# ── registry marking ──────────────────────────────────────────────────────────

class TestRegistryMarking:
    def test_exactly_the_intended_perms_are_open_to_all(self):
        marked = {k for k, p in perms.PERMISSIONS.items() if p.open_to_all}
        assert marked == _OPEN_TO_ALL

    def test_open_to_all_default_is_all_roles(self):
        all_roles = tuple(sorted(_APP_ROLES))
        for key in _OPEN_TO_ALL:
            assert tuple(perms.default_roles(key)) == all_roles, key

    def test_is_open_to_all_helper(self):
        assert perms.is_open_to_all("teams.list") is True
        assert perms.is_open_to_all("metrics.read") is False
        assert perms.is_open_to_all("nope.permission") is False

    def test_open_to_all_not_admin_floor(self):
        for key in _OPEN_TO_ALL:
            assert perms.is_admin_floor(key) is False


# ── get_roles resolution (store layer) ────────────────────────────────────────

class TestOpenToAllResolution:
    def test_resolves_to_current_valid_roles(self):
        want = sorted(_APP_ROLES)
        for key in _OPEN_TO_ALL:
            assert rbac_store.get_roles(key) == want, key

    def test_includes_new_domain_role(self):
        # The original bug: ecommerce.operator must be in the resolved set.
        assert "ecommerce.operator" in rbac_store.get_roles("teams.list")
        assert "marketing.editor" in rbac_store.get_roles("teams.list")

    def test_ignores_stale_narrow_db_row(self, monkeypatch):
        # Simulate the exact CI defect: a seeded row that predates ecommerce/marketing.
        stale = ["finance.operator", "finance.tax_lead", "platform.admin"]

        class _StaleStore:
            def get(self, key):
                return {"roles": list(stale)} if key == "teams.list" else None

        monkeypatch.setattr(rbac_store, "_get_store", lambda: _StaleStore())
        rbac_store.reset_cache()
        # Open-to-all ignores the row → full VALID_ROLES, incl. ecommerce.
        resolved = rbac_store.get_roles("teams.list")
        assert resolved == sorted(_APP_ROLES)
        assert "ecommerce.operator" in resolved

    def test_drift_new_role_auto_included(self, monkeypatch):
        # Add a synthetic role to VALID_ROLES → open-to-all perms auto-include it,
        # with NO DB edit (proves the drift class is gone).
        import services.api.auth as auth_mod
        widened = frozenset(VALID_ROLES | {"synthetic.role"})
        monkeypatch.setattr(auth_mod, "VALID_ROLES", widened)
        rbac_store.reset_cache()
        assert "synthetic.role" in rbac_store.get_roles("teams.list")
        # A NON-open permission's code default is unaffected by the widening.
        assert "synthetic.role" not in rbac_store.get_roles("metrics.read")

    def test_non_open_permission_still_honors_db_override(self):
        # Regression guard: the open-to-all branch must not change normal perms.
        rbac_store.set_roles("metrics.read", ["finance.auditor"],
                             updated_by="admin.platform")
        assert rbac_store.get_roles("metrics.read") == ["finance.auditor"]


# ── set_roles rejects open-to-all edits (OQ-1 = Cách A) ───────────────────────

class TestSetRolesRejectsOpenToAll:
    def test_set_roles_rejects_open_to_all(self):
        for key in _OPEN_TO_ALL:
            with pytest.raises(rbac_store.RbacValidationError):
                rbac_store.set_roles(key, ["finance.operator"],
                                     updated_by="admin.platform")

    def test_non_open_set_roles_still_works(self):
        out = rbac_store.set_roles("metrics.read", ["finance.auditor"],
                                   updated_by="admin.platform")
        assert out["roles"] == ["finance.auditor"]


# ── list_permissions marks open-to-all ────────────────────────────────────────

class TestListPermissionsMarking:
    def test_open_to_all_rows_marked(self):
        rows = {r["permission_key"]: r for r in rbac_store.list_permissions()}
        for key in _OPEN_TO_ALL:
            row = rows[key]
            assert row["open_to_all"] is True, key
            assert row["source"] == "open_all", key
            assert row["roles"] == sorted(_APP_ROLES), key

    def test_non_open_rows_flagged_false(self):
        rows = {r["permission_key"]: r for r in rbac_store.list_permissions()}
        assert rows["metrics.read"]["open_to_all"] is False
        assert rows["metrics.read"]["source"] == "default"


# ── evaluator behaviour (the user-visible outcome) ────────────────────────────

class TestEvaluatorBehaviour:
    def test_ecommerce_operator_allowed_on_teams_list(self):
        # The exact failing case: a user whose ONLY role is a new-domain operator.
        d = authorize(_human(["ecommerce.operator"]), "teams.list")
        assert d.allow is True
        assert not d.shadow_mismatch  # legacy == parameterized

    def test_every_single_valid_role_allowed_on_open_to_all(self):
        for role in sorted(_APP_ROLES):
            for key in _OPEN_TO_ALL:
                assert authorize(_human([role]), key).allow is True, (role, key)

    def test_principal_without_valid_role_denied(self):
        # Behaviour-preserving: open-to-all is NOT "any authenticated" — it still
        # requires at least one valid app role (parity with has_any(_ALL_ROLES)).
        assert authorize(_human([]), "teams.list").allow is False
        assert authorize(_human(["not.a.valid.role"]), "teams.list").allow is False


# ── implicit roles never ride open-to-all (v3-identity-access-layer D-2) ──────

class TestImplicitRolesExcluded:
    def test_member_not_in_any_open_to_all_resolution(self):
        for key in _OPEN_TO_ALL:
            assert "tenant.member" not in rbac_store.get_roles(key), key
            assert "tenant.member" not in perms.default_roles(key), key

    def test_member_not_in_listed_open_to_all_rows(self):
        rows = {r["permission_key"]: r for r in rbac_store.list_permissions()}
        for key in _OPEN_TO_ALL:
            assert "tenant.member" not in rows[key]["roles"], key

    def test_member_only_principal_denied_every_open_to_all(self):
        # A member with no app role gets NOTHING self-service by default
        # (workers.write, uploads.create, recording.manage, …) — R-1 no over-grant.
        member = _human(["tenant.member"])
        for key in _OPEN_TO_ALL:
            assert authorize(member, key).allow is False, key

    def test_drift_widening_keeps_implicit_excluded(self, monkeypatch):
        # The dynamic resolution still self-heals for NEW app roles, but never
        # widens to an implicit one.
        import services.api.auth as auth_mod
        monkeypatch.setattr(auth_mod, "VALID_ROLES",
                            frozenset(VALID_ROLES | {"synthetic.role"}))
        rbac_store.reset_cache()
        resolved = rbac_store.get_roles("teams.list")
        assert "synthetic.role" in resolved
        assert "tenant.member" not in resolved


# ── admin route rejects editing an open-to-all permission ─────────────────────

class TestAdminRouteOpenToAll:
    _ADMIN = "admin.platform"

    def test_put_open_to_all_rejected_422(self, client):
        r = client.put("/admin/rbac-permissions/teams.list",
                       headers=_hdr(self._ADMIN),
                       json={"roles": ["finance.operator", "platform.admin"]})
        assert r.status_code == 422

    def test_list_route_marks_open_all(self, client):
        r = client.get("/admin/rbac-permissions", headers=_hdr(self._ADMIN))
        assert r.status_code == 200
        row = next(p for p in r.json()["permissions"]
                   if p["permission_key"] == "teams.list")
        assert row["source"] == "open_all"
        assert row["open_to_all"] is True
