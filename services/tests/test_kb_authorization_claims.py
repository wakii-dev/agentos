"""ADR-0097 / spec kb-doc-faq-lifecycle T-12: the KB authorization CLAIM CONTRACT.

AgentOS holds no authorization data — Cấp 1 / Cấp 2 per department are read from the
identity token (``knowledge.kb_claims``) and, without a token, from the identity
directory (``knowledge.kb_directory`` behind ``department_access.level_holders``). Each
block is red when its rule is removed:

* groups ``kb/<department>/<author|lead>`` (leading ``/`` optional) give the level;
* only WITHOUT a ``kb/*`` group do roles (``kb.*`` / legacy ``hr.*``) × ``departments``
  apply; otherwise ``none``; a malformed ``kb/*`` group grants nothing;
* the principal earns the level ROLE from such a group (RBAC gate), nothing else;
* ``department_access`` refuses a plain role list where a department decision is due;
* the directory lookup applies the SAME contract, keeps to the tenant's chain and to
  enabled users, and fails LOUD (``DirectoryUnavailableError``) when Keycloak cannot answer.
No network: the Keycloak admin client is a fake with the real client's method names.
"""
from __future__ import annotations

import pytest

from services.runtime.keycloak_client import DirectoryUnavailableError
from services.runtime.knowledge import department_access, kb_claims, kb_directory
from services.runtime.knowledge.kb_claims import KbClaims

AUTHOR, LEAD = "kb.author", "kb.lead"


# ── parsing + precedence ─────────────────────────────────────────────────────


@pytest.mark.parametrize("group,parsed", [
    ("/kb/hr/lead", ("hr", LEAD)), ("kb/hr/author", ("hr", AUTHOR)),
    ("/kb/finance-accounting/lead", ("finance-accounting", LEAD)),
    ("/kb/HR/lead", None), ("/kb/hr/admin", None), ("/kb/hr", None),
    ("/kb/hr/lead/extra", None), ("/chains/fptshop", None), ("kb.lead", None), ("", None)])
def test_group_shape(group, parsed):
    assert kb_claims.parse_kb_group(group) == parsed


def test_groups_win_and_give_a_level_per_department():
    claims = KbClaims([AUTHOR, "tenant.member"], departments=["legal"],
                      groups=["/chains/fptshop", "/kb/hr/lead", "kb/qa/author"])
    auth = kb_claims.resolve(claims)
    assert auth.source == kb_claims.SOURCE_GROUPS
    assert (auth.level("hr"), auth.level("qa"), auth.level("legal")) == (LEAD, AUTHOR, None)
    assert auth.departments() == {"hr", "qa"}
    assert auth.by_role == {AUTHOR, LEAD}, "role alone (unowned categories) + group levels"


def test_without_kb_groups_roles_apply_to_the_sso_departments():
    auth = kb_claims.resolve(KbClaims(["hr.lead"], departments=["hr", "qa"],
                                      groups=["/chains/fptshop"]))
    assert auth.source == kb_claims.SOURCE_ROLES_DEPARTMENTS
    assert auth.levels_for("hr") == auth.levels_for("qa") == {LEAD}
    assert auth.levels_for("finance") == frozenset()


@pytest.mark.parametrize("claims", [
    KbClaims([LEAD]),                                   # role, no departments claim
    KbClaims(["finance.approver"], departments=["hr"]),  # departments, no level role
    KbClaims([LEAD], groups=["/kb/HR/lead"]),            # malformed group: grants nothing
])
def test_otherwise_no_department_level(claims, caplog):
    auth = kb_claims.resolve(claims)
    assert auth.source == kb_claims.SOURCE_NONE and auth.departments() == frozenset()
    # spec v2 R-25: no department ⇒ no level (the old "role alone" branch is gone)
    assert auth.levels_for(None) == frozenset()
    assert auth.by_role == kb_claims.role_levels(claims)
    if claims.groups:
        assert "grant nothing" in caplog.text


def test_kb_claims_iterate_as_the_roles():
    claims = KbClaims(["a", "b"], groups=["/kb/hr/lead"], departments=[" hr ", ""])
    assert list(claims) == ["a", "b"] and "a" in claims and claims.departments == ("hr",)


def test_the_principal_earns_the_level_role_from_a_kb_group_only():
    from services.api.auth import principal_from_claims

    p = principal_from_claims({"preferred_username": "x", "roles": [],
                               "groups": ["/chains/fptshop", "/kb/hr/lead", "/kb/qa/author",
                                          "/kb/HR/lead", "kb.author"]})
    assert {AUTHOR, LEAD} <= set(p.roles) and p.tenant_id == "fptshop"
    plain = principal_from_claims({"preferred_username": "y", "groups": ["/chains/fptshop"]})
    assert not {AUTHOR, LEAD} & set(plain.roles)
    assert list(p.kb_claims) == p.roles and p.kb_claims.groups == tuple(p.groups)


def test_department_access_refuses_a_plain_role_list_for_a_department_decision():
    with pytest.raises(TypeError, match="claims_of"):
        department_access.scope_roles(None, "fptshop", actor="u", roles=[LEAD],
                                      department="hr")
    # spec v2 R-25: no department is refused for a person (no "role alone" branch);
    # a system actor needs no claims
    with pytest.raises(department_access.DepartmentDenied) as denied:
        department_access.scope_roles(None, "t", actor="u", roles=[LEAD], department=None)
    assert denied.value.code == "DEPARTMENT_REQUIRED"
    assert department_access.scope_roles(None, "t", actor="seed:x", roles=[LEAD],
                                         department="hr") == (LEAD,)


def test_the_group_level_replaces_the_role_levels_in_that_department():
    claims = KbClaims([LEAD, "hr.lead", "platform.admin"], groups=["/kb/hr/author"])
    assert department_access.scope_roles(None, "t", actor="u", roles=claims,
                                         department="hr") == (AUTHOR, "platform.admin")
    with pytest.raises(department_access.DepartmentDenied) as denied:
        department_access.scope_roles(None, "t", actor="u", roles=claims, department="qa")
    assert denied.value.code == "ADMIN_READ_ONLY"


def test_snapshot_is_read_per_department():
    snap = kb_claims.level_snapshot(KbClaims([AUTHOR], groups=["/kb/hr/lead"]))
    assert snap == {"source": "groups", "departments": {"hr": LEAD}, "role_level": LEAD}
    assert kb_claims.snapshot_level(snap, "hr") == LEAD
    assert kb_claims.snapshot_level(snap, "qa") is None
    assert kb_claims.snapshot_level(snap, None) == LEAD
    assert kb_claims.snapshot_level(None, "hr") is None


# ── the directory (no token) ─────────────────────────────────────────────────


class FakeAdmin:
    """``KeycloakAdminClient`` surface used by ``kb_directory`` (same method names)."""

    def __init__(self, users: dict, *, group_members: dict, role_users: dict,
                 boom: bool = False) -> None:
        self.users, self.group_members, self.role_users = users, group_members, role_users
        self.boom = boom

    def get_group_by_path(self, path):
        if self.boom:
            raise RuntimeError("keycloak admin admin_get_group_by_path failed: 503")
        return {"id": path} if path in self.group_members else None

    def list_members(self, path, operation):
        if path.startswith("/groups/"):
            return [{"id": u} for u in self.group_members[path.split("/", 2)[2]
                                                          .rsplit("/members", 1)[0]]]
        role = path.rsplit("/", 2)[-2]
        kind = "client" if path.startswith("/clients/") else "realm"
        return [{"id": u} for u in self.role_users.get((kind, role), [])]

    def get_client_uuid(self, client_id):
        return "api-uuid"

    def get_user(self, uid):
        return self.users[uid]

    def get_user_groups(self, uid):
        return [{"path": g} for g in self.users[uid].get("groups", [])]


def _user(name, *groups, enabled=True, departments=None):
    attrs = {"departments": departments} if departments is not None else {}
    return {"username": name, "enabled": enabled, "groups": list(groups), "attributes": attrs}


def _directory(**kwargs) -> FakeAdmin:
    users = {
        "u1": _user("Hr.Lead", "/chains/fptshop", "/kb/hr/lead"),
        "u2": _user("lc.lead", "/chains/long_chau", "/kb/hr/lead"),        # other tenant
        "u3": _user("gone.lead", "/chains/fptshop", "/kb/hr/lead", enabled=False),
        "u4": _user("sso.lead", "/chains/fptshop", departments=["hr,qa"]),  # fallback
        "u5": _user("other.dept", "/chains/fptshop", departments=["finance"]),
        "u6": _user("grouped", "/chains/fptshop", "/kb/finance/lead", departments=["hr"]),
        "u7": _user("legacy", "/chains/fptshop", departments=["hr"]),
    }
    return FakeAdmin(users, group_members={"/kb/hr/lead": ["u1", "u2", "u3"]},
                     role_users={("realm", LEAD): ["u4", "u5", "u6"],
                                 ("client", "hr.lead"): ["u7"]}, **kwargs)


def test_level_holders_apply_the_same_contract_within_the_tenant():
    got = department_access.level_holders("fptshop", "hr", LEAD, client=_directory())
    # group member; role × departments attribute (string-typed "hr,qa" too); a legacy
    # client role. NOT: another chain, a disabled user, the wrong department, a user
    # whose kb/* group says otherwise (groups win).
    assert got == ["Hr.Lead", "legacy", "sso.lead"]


def test_level_holders_fail_loud_when_the_directory_cannot_answer():
    with pytest.raises(DirectoryUnavailableError):
        kb_directory.level_holders("fptshop", "hr", LEAD, client=_directory(boom=True))
