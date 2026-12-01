"""spec kb-chat-mobile-embed T-3 / T-3a — ``keycloak_token_exchange`` (form + error
mapping on the token transport shared with ROPC/refresh) and the auto-link step
(§5.3a) against a fake realm-admin client. Keycloak is mocked at ``httpx.post``."""
from __future__ import annotations

import logging

import httpx
import jwt
import pytest
from fastapi import HTTPException

from services.api import auth_keycloak, embed_sso_link
from services.api.auth_keycloak import (
    EMBED_MISCONFIGURED_DETAIL,
    KEYCLOAK_UNREACHABLE_DETAIL,
    KeycloakSubjectRejected,
    keycloak_token_exchange,
)
from services.api.embed_sso import EmbedSessionError, EmbedTenant, VerifiedSso
from services.runtime.keycloak_client import (
    DirectoryUnavailableError,
    KeycloakAdminClient,
    KeycloakConflictError,
)

SUBJECT = "subject.token.value"
KC_TOKEN = jwt.encode({"preferred_username": "test.user"}, "k" * 32, algorithm="HS256")


class _Resp:
    def __init__(self, status_code: int, payload=None, *, json_ok: bool = True):
        self.status_code = status_code
        self._payload = payload
        self._json_ok = json_ok
        self.text = "kc-internal-body"

    def json(self):
        if not self._json_ok:
            raise ValueError("not json")
        return self._payload


def _respond(monkeypatch, *responses) -> list[dict]:
    sent: list[dict] = []
    queue = list(responses)

    def _post(url, **kwargs):
        sent.append(dict(kwargs.get("data") or {}))
        return queue.pop(0) if len(queue) > 1 else queue[0]

    monkeypatch.setattr(httpx, "post", _post)
    return sent


def _exchange():
    return keycloak_token_exchange(SUBJECT, "frt-identity-lc",
                                   client_id="agentos-embed-test", client_secret="s3")


# ── keycloak_token_exchange ─────────────────────────────────────────────────

def test_exchange_sends_the_v1_external_form(monkeypatch):
    sent = _respond(monkeypatch, _Resp(200, {"access_token": KC_TOKEN, "expires_in": 300,
                                             "refresh_token": "rt"}))
    data, claims = _exchange()
    assert sent == [{
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "client_id": "agentos-embed-test", "client_secret": "s3",
        "subject_token": SUBJECT, "subject_issuer": "frt-identity-lc",
        # access_token, not jwt: Keycloak 24's jwt path needs a payload `typ` claim
        # FRT Identity tokens lack (#2590) — it validates this type via IdP userinfo.
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
    }]
    assert data["access_token"] == KC_TOKEN
    assert claims["preferred_username"] == "test.user"


@pytest.mark.parametrize("code,status", [
    ("invalid_grant", 400), ("invalid_token", 400), ("access_denied", 403),
    ("invalid_request", 400), (None, 400),
])
def test_subject_refusal_raises_for_the_auto_link_step(monkeypatch, code, status):
    body = {"error": code, "error_description": "User already exists"} if code else {}
    _respond(monkeypatch, _Resp(status, body))
    with pytest.raises(KeycloakSubjectRejected) as excinfo:
        _exchange()
    assert excinfo.value.code == code


@pytest.mark.parametrize("code", ["invalid_client", "unauthorized_client",
                                  "unsupported_grant_type"])
def test_client_fault_is_503_embed_misconfigured(monkeypatch, caplog, code):
    caplog.set_level(logging.ERROR, logger="agentos.api.auth_keycloak")
    _respond(monkeypatch, _Resp(401, {"error": code, "error_description": "kc says no"}))
    with pytest.raises(HTTPException) as excinfo:
        _exchange()
    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == EMBED_MISCONFIGURED_DETAIL
    assert "kc says no" not in str(excinfo.value.detail)
    assert "agentos-embed-test" in caplog.text and code in caplog.text


@pytest.mark.parametrize("resp", [
    _Resp(500, {"error": "unknown_error"}), _Resp(502, None, json_ok=False),
    _Resp(400, {"error": "server_error"}), _Resp(400, {"error": "temporarily_unavailable"}),
])
def test_keycloak_failing_is_503_unreachable(monkeypatch, resp):
    _respond(monkeypatch, resp)
    with pytest.raises(HTTPException) as excinfo:
        _exchange()
    assert (excinfo.value.status_code, excinfo.value.detail) == (503, KEYCLOAK_UNREACHABLE_DETAIL)


def test_network_error_is_503_unreachable_and_form_not_logged(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    def _boom(url, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", _boom)
    with pytest.raises(HTTPException) as excinfo:
        _exchange()
    assert excinfo.value.detail == KEYCLOAK_UNREACHABLE_DETAIL
    assert SUBJECT not in caplog.text and "s3" not in caplog.text.split()


def test_200_without_access_token_is_503_misconfigured(monkeypatch):
    _respond(monkeypatch, _Resp(200, {"token_type": "Bearer"}))
    with pytest.raises(HTTPException) as excinfo:
        _exchange()
    assert excinfo.value.detail == EMBED_MISCONFIGURED_DETAIL


@pytest.mark.parametrize("resp", [
    _Resp(200, {"access_token": "kc"}),
    _Resp(200, {"access_token": "kc", "expires_in": "300"}),
    _Resp(200, {"access_token": "kc", "expires_in": 0}),
    _Resp(200, {"access_token": "kc", "expires_in": True}),
    _Resp(200, None, json_ok=False),
], ids=["no-expiry", "str-expiry", "zero-expiry", "bool-expiry", "not-json"])
def test_200_without_a_usable_session_shape_is_503_misconfigured(monkeypatch, resp):
    """The page needs access_token AND a positive expires_in (§5.1 200 shape)."""
    _respond(monkeypatch, resp)
    with pytest.raises(HTTPException) as excinfo:
        _exchange()
    assert excinfo.value.detail == EMBED_MISCONFIGURED_DETAIL


def test_exchange_records_latency_and_errors(monkeypatch):
    from services.infra.metrics import EXTERNAL_CALLS

    err = EXTERNAL_CALLS.labels("keycloak", "token_exchange", "error")
    before = err._value.get()
    _respond(monkeypatch, _Resp(400, {"error": "invalid_token"}))
    with pytest.raises(KeycloakSubjectRejected):
        _exchange()
    assert err._value.get() == before + 1


# ── ROPC / refresh still use the same transport + mapping (regression) ─────

def test_ropc_still_maps_invalid_grant_to_401(monkeypatch):
    sent = _respond(monkeypatch, _Resp(401, {"error": "invalid_grant"}))
    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password", "username": "u",
                                      "password": "p"}, "invalid credentials")
    assert (excinfo.value.status_code, excinfo.value.detail) == (401, "invalid credentials")
    assert sent[0]["client_id"] and sent[0]["grant_type"] == "password"


def test_ropc_client_fault_still_login_misconfigured(monkeypatch):
    _respond(monkeypatch, _Resp(401, {"error": "invalid_client"}))
    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "denied")
    assert excinfo.value.detail == auth_keycloak.LOGIN_MISCONFIGURED_DETAIL


def test_ropc_success_returns_payload_and_claims(monkeypatch):
    _respond(monkeypatch, _Resp(200, {"access_token": KC_TOKEN, "refresh_token": "r"}))
    data, claims = auth_keycloak.keycloak_grant({"grant_type": "refresh_token"}, "denied")
    assert data["refresh_token"] == "r" and claims["preferred_username"] == "test.user"


# ── auto-link (§5.3a) ───────────────────────────────────────────────────────

SSO = VerifiedSso(sub="sub-lc-1", username="test.user", email="Test.User@Example.test",
                  client_id="app-allowed",
                  tenant=EmbedTenant("t-lc", "frt-identity-lc", "/chains/long_chau"))


class _FakeAdmin:
    def __init__(self, *, users=None, links=None, groups=None, group=None,
                 link_error: Exception | None = None, fail_on: str | None = None):
        self.users = users if users is not None else [
            {"id": "u-1", "username": "test.user", "enabled": True,
             "email": "test.user@example.test"}]
        self.links = links if links is not None else []
        self.groups = groups if groups is not None else []
        self.group = group if group is not None else {"id": "g-lc", "path": "/chains/long_chau"}
        self.link_error = link_error
        self.fail_on = fail_on
        self.writes: list[tuple] = []

    def _maybe_fail(self, op):
        if self.fail_on == op:
            raise httpx.ConnectError("admin api down")

    def find_users_by_username(self, username):
        self._maybe_fail("find")
        return [u for u in self.users if u["username"] == username]

    def get_federated_identities(self, uid):
        self._maybe_fail("links")
        return list(self.links)

    def get_group_by_path(self, path):
        self._maybe_fail("group")
        return self.group or None

    def get_user_groups(self, uid):
        return list(self.groups)

    def add_user_to_group(self, uid, gid):
        self._maybe_fail("add_group")
        self.writes.append(("group", uid, gid))

    def remove_user_from_group(self, uid, gid):
        self._maybe_fail("rm_group")
        self.writes.append(("ungroup", uid, gid))

    def link_federated_identity(self, uid, alias, idp_user_id, idp_user_name):
        self._maybe_fail("link")
        if self.link_error is not None:
            raise self.link_error
        self.writes.append(("link", uid, alias, idp_user_id, idp_user_name))


def _with_admin(monkeypatch, admin) -> _FakeAdmin:
    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client", lambda: admin)
    return admin


def _link_refused(admin_kwargs, monkeypatch) -> tuple[EmbedSessionError, _FakeAdmin]:
    admin = _with_admin(monkeypatch, _FakeAdmin(**admin_kwargs))
    with pytest.raises(EmbedSessionError) as excinfo:
        embed_sso_link.auto_link(SSO)
    return excinfo.value, admin


def test_auto_link_links_with_sub_and_adds_the_tenant_group(monkeypatch):
    admin = _with_admin(monkeypatch, _FakeAdmin())
    assert embed_sso_link.auto_link(SSO) == "test.user"
    assert admin.writes == [("group", "u-1", "g-lc"),
                            ("link", "u-1", "frt-identity-lc", "sub-lc-1", "sub-lc-1")]


def test_auto_link_keeps_an_existing_group_membership(monkeypatch):
    admin = _with_admin(monkeypatch, _FakeAdmin(groups=[{"id": "g-lc"}]))
    embed_sso_link.auto_link(SSO)
    assert [w[0] for w in admin.writes] == ["link"]


TENANT_GROUPS = frozenset({"/chains/long_chau", "/chains/fptshop"})


def test_auto_link_removes_the_other_configured_tenant_group_only(monkeypatch):
    """#2614: a portal sign-in as FPTShop left ``/chains/fptshop``; the Long Châu embed
    session must end on exactly ``/chains/long_chau`` — other groups untouched."""
    admin = _with_admin(monkeypatch, _FakeAdmin(groups=[
        {"id": "g-shop", "path": "/chains/fptshop"},
        {"id": "g-lab", "path": "/AIX/LAB/ba_leader"},
        {"id": "g-x", "path": "/chains/not_configured"}]))
    embed_sso_link.auto_link(SSO, TENANT_GROUPS)
    assert ("group", "u-1", "g-lc") in admin.writes
    assert [w for w in admin.writes if w[0] == "ungroup"] == [("ungroup", "u-1", "g-shop")]


def test_ensure_tenant_group_returns_what_it_removed(monkeypatch):
    admin = _with_admin(monkeypatch, _FakeAdmin(groups=[
        {"id": "g-lc", "path": "/chains/long_chau"},
        {"id": "g-shop", "path": "/chains/fptshop"}]))
    assert embed_sso_link.ensure_tenant_group(SSO, "u-1", TENANT_GROUPS) == ["/chains/fptshop"]
    assert admin.writes == [("ungroup", "u-1", "g-shop")]


def test_ensure_tenant_group_remove_failure_is_503(monkeypatch):
    _with_admin(monkeypatch, _FakeAdmin(groups=[{"id": "g-shop", "path": "/chains/fptshop"}],
                                        fail_on="rm_group"))
    with pytest.raises(EmbedSessionError) as exc:
        embed_sso_link.ensure_tenant_group(SSO, "u-1", TENANT_GROUPS)
    assert exc.value.status == 503


@pytest.mark.parametrize("kwargs", [
    {"users": [{"id": "u-1", "username": "test.user", "enabled": False,
                "email": "test.user@example.test"}]},
    {"links": [{"identityProvider": "frt-identity-lc", "userId": "another-sub"}]},
    {"users": [{"id": "u-1", "username": "test.user", "enabled": True,
                "email": "someone.else@example.test"}]},
    {"users": [{"id": "u-1", "username": "test.user", "enabled": True}]},
    {"users": [{"id": "u-1", "username": "test.user", "enabled": True, "email": ""}]},
], ids=["disabled", "linked-other-sub", "email-differs", "no-email", "blank-email"])
def test_each_failed_condition_is_403_and_writes_nothing(monkeypatch, kwargs):
    err, admin = _link_refused(kwargs, monkeypatch)
    assert (err.status, err.code) == (403, "account_conflict")
    assert admin.writes == []


def test_already_linked_to_this_sub_is_503_not_a_conflict(monkeypatch):
    """Keycloak refused although the link it needs exists ⇒ our setup, not the account."""
    err, admin = _link_refused(
        {"links": [{"identityProvider": "frt-identity-lc", "userId": "sub-lc-1"}]}, monkeypatch)
    assert (err.status, err.code) == (503, "embed_misconfigured")
    assert admin.writes == []


def test_a_link_to_another_idp_does_not_block(monkeypatch):
    admin = _with_admin(monkeypatch, _FakeAdmin(
        links=[{"identityProvider": "frt-identity", "userId": "other"}]))
    embed_sso_link.auto_link(SSO)
    assert ("link", "u-1", "frt-identity-lc", "sub-lc-1", "sub-lc-1") in admin.writes


def test_no_user_is_503_misconfigured(monkeypatch):
    err, admin = _link_refused({"users": []}, monkeypatch)
    assert (err.status, err.code) == (503, "embed_misconfigured")
    assert admin.writes == []


def test_missing_tenant_group_is_503_and_no_link(monkeypatch):
    admin = _with_admin(monkeypatch, _FakeAdmin())
    admin.group = {}
    with pytest.raises(EmbedSessionError) as excinfo:
        embed_sso_link.auto_link(SSO)
    assert excinfo.value.code == "embed_misconfigured"
    assert admin.writes == []


@pytest.mark.parametrize("op", ["find", "links", "group", "add_group", "link"])
def test_admin_api_failure_is_503(monkeypatch, op):
    err, _ = _link_refused({"fail_on": op}, monkeypatch)
    assert (err.status, err.code) == (503, "embed_misconfigured")


def test_admin_client_not_configured_is_503(monkeypatch):
    def _missing():
        raise DirectoryUnavailableError("no secret", permanent=True)

    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client", _missing)
    with pytest.raises(EmbedSessionError) as excinfo:
        embed_sso_link.auto_link(SSO)
    assert excinfo.value.status == 503


def test_concurrent_link_with_same_sub_is_accepted(monkeypatch):
    admin = _FakeAdmin(link_error=KeycloakConflictError("exists"))
    _with_admin(monkeypatch, admin)
    calls = {"n": 0}

    def _links(uid):
        calls["n"] += 1
        return [] if calls["n"] == 1 else [
            {"identityProvider": "frt-identity-lc", "userId": "sub-lc-1"}]

    admin.get_federated_identities = _links
    assert embed_sso_link.auto_link(SSO) == "test.user"


def test_concurrent_link_with_other_sub_is_conflict(monkeypatch):
    admin = _FakeAdmin(link_error=KeycloakConflictError("exists"))
    _with_admin(monkeypatch, admin)
    calls = {"n": 0}

    def _links(uid):
        calls["n"] += 1
        return [] if calls["n"] == 1 else [
            {"identityProvider": "frt-identity-lc", "userId": "intruder"}]

    admin.get_federated_identities = _links
    with pytest.raises(EmbedSessionError) as excinfo:
        embed_sso_link.auto_link(SSO)
    assert excinfo.value.code == "account_conflict"


# ── KeycloakAdminClient IdP-link methods (Admin REST shape) ─────────────────

class _AdminResp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else []
        self.headers: dict = {}
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=None, response=None)


@pytest.fixture
def admin_client(monkeypatch):
    client = KeycloakAdminClient(client_secret="s")
    monkeypatch.setattr(client, "get_token", lambda: "tok")
    return client


def test_admin_exact_username_lookup(monkeypatch, admin_client):
    seen = []

    def _req(method, url, **kw):
        seen.append((method, url, kw.get("params")))
        return _AdminResp(200, [{"id": "1", "username": "test.user"},
                                {"id": "2", "username": "test.user2"}])

    monkeypatch.setattr(httpx, "request", _req)
    assert admin_client.find_users_by_username("test.user") == [
        {"id": "1", "username": "test.user"}]
    method, url, params = seen[0]
    assert method == "GET" and url.endswith("/users")
    assert params == {"username": "test.user", "exact": "true"}


def test_admin_link_posts_the_federated_identity(monkeypatch, admin_client):
    seen = []

    def _req(method, url, **kw):
        seen.append((method, url, kw.get("json")))
        return _AdminResp(204)

    monkeypatch.setattr(httpx, "request", _req)
    admin_client.link_federated_identity("u-1", "frt-identity-lc", "sub", "sub")
    method, url, body = seen[0]
    assert method == "POST" and url.endswith("/users/u-1/federated-identity/frt-identity-lc")
    assert body == {"identityProvider": "frt-identity-lc", "userId": "sub", "userName": "sub"}


def test_admin_link_409_is_conflict(monkeypatch, admin_client):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: _AdminResp(409))
    with pytest.raises(KeycloakConflictError):
        admin_client.link_federated_identity("u-1", "frt-identity-lc", "sub", "sub")


def test_admin_get_federated_identities(monkeypatch, admin_client):
    links = [{"identityProvider": "frt-identity", "userId": "x", "userName": "x"}]
    seen = []

    def _req(method, url, **kw):
        seen.append(url)
        return _AdminResp(200, links)

    monkeypatch.setattr(httpx, "request", _req)
    assert admin_client.get_federated_identities("u-1") == links
    assert seen[0].endswith("/users/u-1/federated-identity")
