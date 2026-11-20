"""spec cross-tenant-staff T-6 — "Nhân sự của phòng" API (R-1, R-2, R-3, R-4, R-12).

Pure: the handlers are called directly with the directory, the grant store and FPT Chat
stubbed at their module seams (no Keycloak, no network). ``*_pg``: the permission through
the ONE evaluator + a grant → revoke round trip on a real PostgreSQL clone.
Red when reverted:
  * route not gated               → ``test_every_route_is_gated_by_the_new_permission``
  * scope by attribute / tenant   → ``test_department_people_is_the_lead_role_prefix_in_home``
  * notification blocks the grant → ``test_grant_reports_every_send_outcome_and_never_blocks``
  * second message on repeat      → ``test_repeat_grant_is_200_and_sends_nothing``
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services.api import _people_directory as pdir
from services.api import routes_people_cross_tenant as routes
from services.api.auth import Principal
from services.api.errors import AppException
from services.tests._directory_seam import ChainDirectory
from services.runtime.workers import cross_tenant_staff as xts

HOME, TARGET = "fptshop", "long_chau"
LEAD, PERSON = "lead.ams", "monitor.x"


def _p(*roles: str, tenant: str = HOME, username: str = LEAD) -> Principal:
    return Principal(username=username, email=f"{username}@example.com", name=username,
                     roles=list(roles), groups=[], tenant_id=tenant)


def _grant(status: str = "active") -> xts.Grant:
    return xts.Grant(id="xts_1", tenant_id=HOME, person_sub=PERSON, target_tenant=TARGET,
                     status=status, dept_key="ams", source="lead", granted_by=LEAD,
                     granted_at=None, revoked_by=LEAD if status == "revoked" else None,
                     revoked_at=None, revoke_note=None)


class _Store:
    def __init__(self):
        self.audits: list[dict] = []

    def _conn(self):
        class _C:
            def __enter__(self):
                return object()

            def __exit__(self, *a):
                return False
        return _C()

    def audit(self, **kw):
        self.audits.append(kw)


@pytest.fixture
def seams(monkeypatch):
    store = _Store()
    sent: list[tuple] = []
    state = {"outcome": "sent", "created": True, "grant": _grant()}
    monkeypatch.setattr(routes, "_store", lambda: store)
    monkeypatch.setattr(pdir, "person_in_scope", lambda p, *, home, person_sub, **_kw: {
        "username": person_sub, "email": "monitor.x@example.com", "roles": ["ams.operator"],
        "name": "Monitor", "chain": home})

    def _send(recipients, text, *, tenant_id=None, **_kw):
        from services.notifications.service import NotificationResult

        sent.append((tuple(recipients), text, tenant_id))
        return NotificationResult(sent=state["outcome"] == "sent", outcome=state["outcome"],
                                  error="" if state["outcome"] == "sent" else "boom")

    from services.notifications import service

    monkeypatch.setattr(service, "send_text", _send)
    monkeypatch.setattr(xts, "grant", lambda conn, **kw: (state["grant"], state["created"]))
    return SimpleNamespace(store=store, sent=sent, state=state)


def _post(p=None, target=TARGET):
    response = SimpleNamespace(status_code=201)
    out = asyncio.run(routes.grant_cross_tenant(
        routes.GrantBody(person_sub=PERSON, target_tenant=target), response,
        p or _p("ams.lead")))
    return out, response.status_code


# ── R-1 ─────────────────────────────────────────────────────────────────────

def test_every_route_is_gated_by_the_new_permission():
    for route in routes.router.routes:
        keys = [c.cell_contents for d in route.dependant.dependencies
                for c in (getattr(d.call, "__closure__", None) or ())
                if isinstance(c.cell_contents, str)]
        assert "people.cross_tenant.manage" in keys, route.path
    assert {r.path for r in routes.router.routes} == {
        "/people/department-staff", "/people/cross-tenant-grants",
        "/people/cross-tenant-grants/{grant_id}"}  # no /api prefix (P3.3)


# ── R-2: scope = lead-role prefix, same home tenant ─────────────────────────

_USERS = {
    "u1": {"username": "op.ams", "email": "op@example.com", "enabled": True,
           "attributes": {"chain": [HOME]}},
    "u2": {"username": "hr.only", "enabled": True, "attributes": {"chain": [HOME]}},
    "u3": {"username": "ams.lc", "enabled": True, "attributes": {"chain": [TARGET]}},
    "u4": {"username": "builder", "enabled": True, "attributes": {"chain": [HOME]}},
    "u5": {"username": "gone.ams", "enabled": False, "attributes": {"chain": [HOME]}},
}
_GROUPS = {"u1": [f"/chains/{HOME}"], "u2": [f"/chains/{HOME}"], "u3": [f"/chains/{TARGET}"],
           "u4": [f"/chains/{HOME}"], "u5": [f"/chains/{HOME}"]}


def _kc():
    return ChainDirectory(_USERS, _GROUPS)


HELD = {"u1": ["ams.operator", "hr.approver"], "u2": ["hr.operator"], "u3": ["ams.operator"],
        "u4": ["builder.finance"], "u5": ["ams.approver"]}


@pytest.fixture
def directory(monkeypatch):
    from services.api import _admin_users_roles

    monkeypatch.setattr(pdir, "_client", _kc)
    monkeypatch.setattr(_admin_users_roles, "resolve_namespaces", lambda c: None)
    monkeypatch.setattr(_admin_users_roles, "read_app_roles_bulk", lambda c, ns: HELD)


def test_department_people_is_the_lead_role_prefix_in_home(directory):
    lead = pdir.department_people(_p("ams.lead"), home=HOME)
    assert [(u["username"], u["roles_in_scope"]) for u in lead] == [("op.ams", ["ams.operator"])]
    hr = pdir.department_people(_p("hr.lead"), home=HOME)
    assert [u["username"] for u in hr] == ["hr.only", "op.ams"]
    both = pdir.department_people(_p("ams.lead", "hr.lead"), home=HOME)
    assert [u["username"] for u in both] == ["hr.only", "op.ams"]
    admin = pdir.department_people(_p("platform.admin"), home=HOME)
    assert [u["username"] for u in admin] == ["builder", "hr.only", "op.ams"]  # all of home


# ── #2070: home tenant = the LOGIN rule (exactly one /chains/<t> group) ─────

_SSO_USERS = {  # SSO people carry the group only; the attribute must not decide
    "s1": {"username": "sso.only", "email": "s1@example.com", "enabled": True},
    "s2": {"username": "attr.only", "enabled": True, "attributes": {"chain": [HOME]}},
    "s3": {"username": "two.chains", "enabled": True, "attributes": {"chain": [HOME]}},
    "s4": {"username": "sub.group", "enabled": True},
    "s5": {"username": "wrong.attr", "enabled": True, "attributes": {"chain": [TARGET]}},
}
_SSO_GROUPS = {"s1": [f"/chains/{HOME}", "/kb/ams/author"], "s2": ["/kb/ams/author"],
               "s3": [f"/chains/{HOME}", f"/chains/{TARGET}"],
               "s4": [f"/chains/{HOME}/hn"], "s5": [f"/chains/{HOME}"]}
_SSO_HELD = {uid: ["ams.operator"] for uid in _SSO_USERS}


@pytest.fixture
def sso_directory(monkeypatch):
    from services.api import _admin_users_roles

    kc = ChainDirectory(_SSO_USERS, _SSO_GROUPS)
    monkeypatch.setattr(pdir, "_client", lambda: kc)
    monkeypatch.setattr(_admin_users_roles, "resolve_namespaces", lambda c: None)
    monkeypatch.setattr(_admin_users_roles, "read_app_roles_bulk", lambda c, ns: _SSO_HELD)
    monkeypatch.setattr(_admin_users_roles, "read_app_roles",
                        lambda c, uid, ns: _SSO_HELD[uid])
    users = {u["username"]: {"id": uid, **u} for uid, u in _SSO_USERS.items()}
    from services.runtime import keycloak_client

    monkeypatch.setattr(keycloak_client, "find_enabled_user", users.get)
    return kc


def test_group_decides_home_not_the_chain_attribute(sso_directory):
    """Group only ⇒ listed; attribute only ⇒ not; two chain groups ⇒ no home; a sub-group
    of /chains/<home> counts (same as login); a wrong attribute is ignored."""
    for p in (_p("ams.lead"), _p("platform.admin")):
        listed = pdir.department_people(p, home=HOME)
        assert [u["username"] for u in listed] == ["sso.only", "sub.group", "wrong.attr"]
        assert {u["chain"] for u in listed} == {HOME}
    assert [u["username"] for u in pdir.department_people(_p("ams.lead"), home=TARGET)] == []


def test_department_people_calls_are_bounded(sso_directory):
    """No per-person lookup: the list reads the /chains subtree + its members only."""
    pdir.department_people(_p("ams.lead"), home=HOME)
    assert "get_user" not in sso_directory.calls and "user_groups" not in sso_directory.calls
    assert sso_directory.calls.count("admin_group_members") == 3  # fptshop, fptshop/hn, long_chau


def test_missing_home_group_is_503_not_an_empty_department(sso_directory):
    with pytest.raises(AppException) as caught:
        pdir.department_people(_p("ams.lead"), home="no_such_tenant")
    assert caught.value.definition.code == "KEYCLOAK_UNAVAILABLE"


def test_person_in_scope_reads_the_group(sso_directory):
    assert pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub="sso.only")["chain"] == HOME
    assert pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub="wrong.attr")["chain"] == HOME
    for who in ("attr.only", "two.chains"):
        with pytest.raises(AppException) as caught:
            pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub=who)
        assert caught.value.definition.code == "PEOPLE_SCOPE_FORBIDDEN", who


def test_directory_down_is_503_not_an_empty_department(monkeypatch):
    from services.runtime.keycloak_client import DirectoryUnavailableError

    def _down():
        raise DirectoryUnavailableError("not configured")

    monkeypatch.setattr(pdir, "_client", _down)
    with pytest.raises(AppException) as caught:
        pdir.department_people(_p("ams.lead"), home=HOME)
    assert caught.value.definition.code == "KEYCLOAK_UNAVAILABLE"


def test_person_outside_scope_is_403(monkeypatch):
    from services.api import _admin_users_roles
    from services.runtime import keycloak_client

    users = {"op.lc": {"id": "u3", "username": "op.lc", "enabled": True,
                       "attributes": {"chain": [TARGET]}},
             "hr.only": {"id": "u2", "username": "hr.only", "enabled": True,
                         "attributes": {"chain": [HOME]}}}
    monkeypatch.setattr(keycloak_client, "find_enabled_user", users.get)
    monkeypatch.setattr(pdir, "_client", _kc)
    monkeypatch.setattr(_admin_users_roles, "resolve_namespaces", lambda c: None)
    monkeypatch.setattr(_admin_users_roles, "read_app_roles", lambda c, uid, ns: HELD[uid])
    for who in ("op.lc", "hr.only", "nobody"):
        with pytest.raises(AppException) as caught:
            pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub=who)
        assert caught.value.definition.code == "PEOPLE_SCOPE_FORBIDDEN", who
    # a revoke of someone who left the directory is allowed (it only removes access) …
    gone = pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub="nobody",
                                allow_departed=True)
    assert gone["username"] == "nobody" and gone["email"] == ""
    # … but a person still in the directory stays scoped, even on revoke
    with pytest.raises(AppException):
        pdir.person_in_scope(_p("ams.lead"), home=HOME, person_sub="op.lc", allow_departed=True)


def test_list_shape_carries_grants_with_their_source(seams, monkeypatch):
    monkeypatch.setattr(pdir, "department_people", lambda p, *, home: [
        {"username": PERSON, "name": "Monitor", "email": "m@example.com",
         "roles_in_scope": ["ams.operator"], "roles": ["ams.operator"], "chain": home}])
    monkeypatch.setattr(xts, "list_for_lead", lambda conn, *, home_tenant, people: {
        PERSON: [replace(_grant(), last_used_at=datetime(2026, 11, 14, 9, tzinfo=timezone.utc)),
                 _grant("revoked")]})
    monkeypatch.setattr(xts, "selectable_tenants", lambda conn, *, home_tenant: [TARGET])
    out = routes.list_department_staff(_p("ams.lead"))
    assert out["home_tenant"] == HOME and out["dept_keys"] == ["ams"]
    assert out["tenants_selectable"] == [TARGET]
    item = out["items"][0]
    assert set(item) == {"username", "name", "email", "roles_in_scope", "grants"}
    assert [(g["status"], g["source"], g["last_used_at"]) for g in item["grants"]] == [
        ("active", "lead", "2026-11-14T09:00:00+00:00"), ("revoked", "lead", None)]
    assert set(item["grants"][0]) == {"id", "target_tenant", "status", "source", "granted_by",
                                      "granted_at", "revoked_by", "revoked_at",
                                      "last_used_at"}  # contract (OQ-12)


# ── grant (R-3, R-12) ───────────────────────────────────────────────────────

@pytest.mark.parametrize("outcome", ["sent", "failed", "error", "no_recipients", "disabled"])
def test_grant_reports_every_send_outcome_and_never_blocks(seams, outcome):
    seams.state["outcome"] = outcome
    out, status = _post()
    assert status == 201 and out["grant"]["id"] == "xts_1"
    assert out["notification"]["outcome"] == outcome
    assert len(seams.sent) == 1 and seams.sent[0][0] == ("monitor.x@example.com",)
    assert TARGET in seams.sent[0][1] and seams.sent[0][2] == HOME
    notified = [a for a in seams.store.audits if a["event_type"] == "people.cross_tenant.notified"]
    assert len(notified) == 1 and notified[0]["payload"]["outcome"] == outcome


def test_repeat_grant_is_200_and_sends_nothing(seams):
    seams.state["created"] = False
    out, status = _post()
    assert status == 200 and out["notification"] is None and seams.sent == []


@pytest.mark.parametrize("code", ["home_tenant", "hub_tenant", "unknown_tenant"])
def test_bad_target_is_422(seams, monkeypatch, code):
    def _refuse(conn, **kw):
        raise xts.GrantRefused(code, "không hợp lệ")

    monkeypatch.setattr(xts, "grant", _refuse)
    with pytest.raises(AppException) as caught:
        _post()
    assert caught.value.definition.code == "CROSS_TENANT_GRANT_INVALID"
    assert caught.value.definition.status == 422 and seams.sent == []


def test_out_of_scope_grant_is_403_before_any_write(seams, monkeypatch):
    def _deny(p, *, home, person_sub, **_kw):
        raise pdir.out_of_scope(person_sub)

    monkeypatch.setattr(pdir, "person_in_scope", _deny)
    monkeypatch.setattr(xts, "grant", lambda conn, **kw: pytest.fail("wrote out of scope"))
    with pytest.raises(AppException) as caught:
        _post()
    assert caught.value.definition.status == 403


# ── revoke (R-4) ────────────────────────────────────────────────────────────

@pytest.fixture
def revoking(seams, monkeypatch):
    from services.api import routes_sessions, routes_sessions_resume

    woke: list = []

    async def _wake(store, *, tenant_id, person, revoked_by):
        woke.append((tenant_id, person, revoked_by))
        return ["run_lc_1"]

    monkeypatch.setattr(routes_sessions_resume, "wake_revoked_waits", _wake)
    monkeypatch.setattr(routes_sessions, "_get_vault", lambda: object())
    seams.state["current"] = _grant()
    monkeypatch.setattr(xts, "get_grant", lambda conn, **kw: seams.state["current"])
    monkeypatch.setattr(xts, "revoke", lambda conn, vault, **kw: (_grant("revoked"), []))
    seams.woke = woke
    return seams


def _delete(note="hết dự án, xem https://evil.example/x"):
    return asyncio.run(routes.revoke_cross_tenant("xts_1", routes.RevokeBody(note=note),
                                                  _p("ams.lead")))


def test_revoke_wakes_the_waits_and_tells_the_person(revoking):
    out = _delete()
    assert out["grant"]["status"] == "revoked" and out["woken_runs"] == ["run_lc_1"]
    assert revoking.woke == [(TARGET, PERSON, LEAD)]
    text = revoking.sent[0][1]
    assert "đã bị gỡ quyền" in text and "hết dự án" in text and "https://" not in text


def test_repeat_revoke_wakes_and_sends_nothing(revoking):
    revoking.state["current"] = _grant("revoked")
    out = _delete()
    assert out["notification"] is None and out["woken_runs"] == []
    assert revoking.woke == [] and revoking.sent == []


def test_revoke_of_another_tenants_grant_is_404(revoking, monkeypatch):
    def _unknown(conn, **kw):
        raise xts.GrantRefused("unknown_grant", "không có")

    monkeypatch.setattr(xts, "get_grant", _unknown)
    with pytest.raises(AppException) as caught:
        _delete()
    assert caught.value.definition.status == 404


# ── PG: the permission through the ONE evaluator ────────────────────────────

def test_capabilities_carry_the_permission_for_leads_only_pg(pg_store):
    from services.api.authz_evaluator import capabilities_for

    assert "people.cross_tenant.manage" in capabilities_for(_p("ams.lead"))
    assert "people.cross_tenant.manage" in capabilities_for(_p("finance.tax_lead"))
    assert "people.cross_tenant.manage" not in capabilities_for(_p("ams.operator"))
    assert "people.cross_tenant.manage" not in capabilities_for(_p("kb.lead"))
