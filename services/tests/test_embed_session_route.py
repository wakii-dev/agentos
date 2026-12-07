"""spec kb-chat-mobile-embed T-4 — ``POST /embed/session``: public, throttled, exact
200/4xx/5xx shapes, no refresh token, auto-link wired with exactly one retry, audit +
metrics. JWKS = local RSA key; Keycloak mocked at ``httpx.post``; the realm-admin
client and the audit store are fakes."""
from __future__ import annotations

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from services.api import embed_sso_link, routes_embed_session
from services.api.rate_limit_redis import QuotaLimiter

from ._embed_sso_keys import TENANT_LC, mint, serve_jwks, set_embed_env
from ._isolated_app import isolated_app

KC_TOKEN = jwt.encode({"preferred_username": "test.user", "sub": "kc-user-1",
                       "groups": ["/chains/long_chau"]}, "k" * 32, algorithm="HS256")
#: An exchanged token whose user lacks the tenant group (#2605: no IdP group mapper gave it).
KC_TOKEN_NO_GROUP = jwt.encode({"preferred_username": "test.user", "sub": "kc-user-1",
                                "groups": []}, "k" * 32, algorithm="HS256")


class _Resp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = "kc-internal-body"

    def json(self):
        return self._payload


OK = _Resp(200, {"access_token": KC_TOKEN, "token_type": "Bearer", "expires_in": 300,
                 "refresh_token": "kc-refresh-token", "refresh_expires_in": 1800})
OK_NO_GROUP = _Resp(200, {"access_token": KC_TOKEN_NO_GROUP, "token_type": "Bearer",
                          "expires_in": 300})
#: Two tenant groups (#2614: portal sign-in as FPTShop, embed as Long Châu).
KC_TOKEN_TWO_TENANTS = jwt.encode({"preferred_username": "test.user", "sub": "kc-user-1",
                                   "groups": ["/chains/long_chau", "/chains/fptshop"]},
                                  "k" * 32, algorithm="HS256")
OK_TWO_TENANTS = _Resp(200, {"access_token": KC_TOKEN_TWO_TENANTS, "token_type": "Bearer",
                             "expires_in": 300})
REFUSED = _Resp(400, {"error": "invalid_token", "error_description": "User already exists"})


class _Store:
    def __init__(self):
        self.rows: list[dict] = []

    def audit(self, **kw):
        self.rows.append(kw)


@pytest.fixture
def env(monkeypatch):
    set_embed_env(monkeypatch)
    serve_jwks(monkeypatch)
    fresh = QuotaLimiter(redis_client=None)
    monkeypatch.setattr(routes_embed_session, "limiter", lambda: fresh)
    store = _Store()
    monkeypatch.setattr(routes_embed_session, "_get_store", lambda: store)
    calls: list[dict] = []
    responses: list[_Resp] = [OK]

    def _post(url, **kwargs):
        calls.append(dict(kwargs.get("data") or {}))
        return responses.pop(0) if len(responses) > 1 else responses[0]

    monkeypatch.setattr(httpx, "post", _post)
    client = TestClient(isolated_app(routes_embed_session.router),
                        raise_server_exceptions=False)
    return {"client": client, "store": store, "calls": calls, "responses": responses,
            "limiter": fresh}


def _post(env, token, **headers):
    return env["client"].post("/embed/session", json={"subject_token": token}, headers=headers)


def _error(resp) -> str:
    return resp.json()["detail"]["error"]


def test_route_is_public_in_openapi(env):
    spec = env["client"].get("/openapi.json").json()
    assert spec["paths"]["/embed/session"]["post"]["security"] == []


def test_success_returns_only_access_token_type_and_expiry(env):
    resp = _post(env, mint(account_name="Test.User"))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"access_token": KC_TOKEN, "token_type": "Bearer", "expires_in": 300}
    assert "kc-refresh-token" not in resp.text
    form = env["calls"][0]
    assert form["subject_issuer"] == "frt-identity-lc"
    assert form["client_id"] == "agentos-embed-test"
    row = env["store"].rows[-1]
    assert row["event_type"] == "embed_session" and row["actor"] == "test.user"
    assert row["payload"]["client_id"] == "app-allowed"
    assert row["payload"]["tenantid"] == TENANT_LC


def test_invalid_token_is_401_without_calling_keycloak(env):
    resp = _post(env, "garbage")
    assert resp.status_code == 401 and _error(resp) == "invalid_sso_token"
    assert env["calls"] == [] and env["store"].rows == []


def test_client_not_allowed_is_403(env):
    resp = _post(env, mint(client_id="other-app"))
    assert resp.status_code == 403 and _error(resp) == "client_not_allowed"
    assert env["calls"] == []


def test_tenant_not_allowed_is_403(env):
    resp = _post(env, mint(tenantid="unknown"))
    assert resp.status_code == 403 and _error(resp) == "tenant_not_allowed"


def test_feature_off_is_503_misconfigured(env, monkeypatch):
    monkeypatch.delenv("AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET")
    resp = _post(env, mint())
    assert resp.status_code == 503 and _error(resp) == "embed_misconfigured"
    assert env["calls"] == []


def test_body_must_be_json_with_subject_token(env):
    c = env["client"]
    assert c.post("/embed/session", json={}).status_code == 422
    assert c.post("/embed/session", json={"subject_token": "x", "extra": 1}).status_code == 422
    assert c.post("/embed/session", data={"subject_token": "x"}).status_code == 422
    assert c.post("/embed/session?subject_token=x").status_code == 422


def test_keycloak_unreachable_is_503_fixed_detail(env, monkeypatch):
    def _boom(url, **kwargs):
        raise httpx.ConnectError("keycloak.internal:8080 refused")

    monkeypatch.setattr(httpx, "post", _boom)
    resp = _post(env, mint())
    assert resp.status_code == 503
    assert resp.json() == {"detail": "keycloak unreachable"}
    assert env["store"].rows[-1]["event_type"] == "embed_session_failed"


def test_client_fault_is_503_and_keycloak_body_never_leaks(env):
    env["responses"][:] = [_Resp(401, {"error": "invalid_client",
                                       "error_description": "kc-secret-detail"})]
    resp = _post(env, mint())
    assert resp.status_code == 503 and _error(resp) == "embed_misconfigured"
    assert "kc-secret-detail" not in resp.text and "kc-internal-body" not in resp.text


# ── auto-link wiring ────────────────────────────────────────────────────────

def test_refusal_runs_auto_link_and_retries_exactly_once(env, monkeypatch):
    env["responses"][:] = [REFUSED, OK]
    linked: list = []
    monkeypatch.setattr(routes_embed_session, "auto_link",
                        lambda sso, groups: linked.append(sso) or "test.user")
    resp = _post(env, mint(account_name="Test.User"))
    assert resp.status_code == 200, resp.text
    assert len(env["calls"]) == 2 and len(linked) == 1
    assert linked[0].username == "test.user"
    events = [r["event_type"] for r in env["store"].rows]
    assert events == ["embed_sso_autolink", "embed_session"]


def test_still_refused_after_link_is_503(env, monkeypatch):
    env["responses"][:] = [REFUSED, REFUSED]
    monkeypatch.setattr(routes_embed_session, "auto_link", lambda sso, groups: "test.user")
    resp = _post(env, mint())
    assert resp.status_code == 503 and _error(resp) == "embed_misconfigured"
    assert len(env["calls"]) == 2  # never a third exchange


def test_account_conflict_is_403_and_no_retry(env, monkeypatch):
    env["responses"][:] = [REFUSED]

    class _Admin:
        def find_users_by_username(self, username):
            return [{"id": "u", "username": username, "enabled": True,
                     "email": "someone.else@example.test"}]

        def get_federated_identities(self, uid):
            return []

    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client", lambda: _Admin())
    resp = _post(env, mint())
    assert resp.status_code == 403 and _error(resp) == "account_conflict"
    assert len(env["calls"]) == 1
    assert env["store"].rows[-1]["payload"]["outcome"] == "account_conflict"


# ── tenant group (#2605) ────────────────────────────────────────────────────

def test_missing_tenant_group_is_ensured_on_the_token_sub_then_exchanged_once_more(
        env, monkeypatch):
    env["responses"][:] = [OK_NO_GROUP, OK]
    ensured: list = []
    monkeypatch.setattr(routes_embed_session, "ensure_tenant_group",
                        lambda sso, uid, groups: ensured.append((sso.tenant.group, uid, groups)) or [])
    resp = _post(env, mint(account_name="Test.User"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["access_token"] == KC_TOKEN
    assert ensured == [("/chains/long_chau", "kc-user-1",
                        frozenset({"/chains/long_chau", "/chains/fptshop"}))]
    assert len(env["calls"]) == 2
    events = [r["event_type"] for r in env["store"].rows]
    assert events == ["embed_sso_tenant_group", "embed_session"]


def test_token_with_tenant_group_never_touches_the_admin_api(env, monkeypatch):
    monkeypatch.setattr(routes_embed_session, "ensure_tenant_group",
                        lambda sso, uid, groups: pytest.fail("admin API must not be called"))
    assert _post(env, mint()).status_code == 200
    assert len(env["calls"]) == 1


def test_group_still_missing_after_ensure_is_503_never_a_tenantless_session(env, monkeypatch):
    env["responses"][:] = [OK_NO_GROUP, OK_NO_GROUP]
    monkeypatch.setattr(routes_embed_session, "ensure_tenant_group",
                        lambda sso, uid, groups: [])
    resp = _post(env, mint())
    assert resp.status_code == 503 and _error(resp) == "embed_misconfigured"
    assert KC_TOKEN_NO_GROUP not in resp.text
    assert len(env["calls"]) == 2  # never a third exchange


def test_token_with_a_second_tenant_group_is_reset_to_exactly_one(env, monkeypatch):
    """#2614: two tenant groups ⇒ the API would 403 NO_TENANT, so the session sets the
    group (removing the other) and exchanges once more."""
    env["responses"][:] = [OK_TWO_TENANTS, OK]
    calls: list = []
    monkeypatch.setattr(routes_embed_session, "ensure_tenant_group",
                        lambda sso, uid, groups: calls.append(uid) or ["/chains/fptshop"])
    resp = _post(env, mint())
    assert resp.status_code == 200, resp.text
    assert resp.json()["access_token"] == KC_TOKEN and calls == ["kc-user-1"]
    row = [r for r in env["store"].rows if r["event_type"] == "embed_sso_tenant_group"][0]
    assert row["payload"]["outcome"] == "set; removed /chains/fptshop"


class _GroupAdmin:
    def __init__(self, member_of=(), group=True):
        self.member_of = list(member_of)
        self.group = {"id": "g-lc", "path": "/chains/long_chau"} if group else None
        self.added: list = []

    def get_group_by_path(self, path):
        return self.group if path == "/chains/long_chau" else None

    def get_user_groups(self, uid):
        return [{"id": g} for g in self.member_of]

    def add_user_to_group(self, uid, gid):
        self.added.append((uid, gid))


def _sso():
    from services.api.embed_sso import load_embed_config, verify_sso_token
    return verify_sso_token(mint(), load_embed_config())


def test_ensure_tenant_group_adds_the_user_once(env, monkeypatch):
    admin = _GroupAdmin()
    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client", lambda: admin)
    embed_sso_link.ensure_tenant_group(_sso(), "kc-user-1")
    assert admin.added == [("kc-user-1", "g-lc")]
    member = _GroupAdmin(member_of=["g-lc"])
    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client", lambda: member)
    embed_sso_link.ensure_tenant_group(_sso(), "kc-user-1")
    assert member.added == []


def test_ensure_tenant_group_fails_closed_when_the_group_is_missing(env, monkeypatch):
    monkeypatch.setattr(embed_sso_link, "get_keycloak_admin_client",
                        lambda: _GroupAdmin(group=False))
    with pytest.raises(embed_sso_link.EmbedSessionError) as exc:
        embed_sso_link.ensure_tenant_group(_sso(), "kc-user-1")
    assert exc.value.status == 503 and exc.value.code == "embed_misconfigured"


# ── throttle ────────────────────────────────────────────────────────────────

def test_per_sub_throttle_is_429_with_retry_after(env):
    token = mint(sub="same-sub")
    for _ in range(routes_embed_session._PER_SUB_RPM):
        assert _post(env, token).status_code == 200
    blocked = _post(env, token)
    assert blocked.status_code == 429, blocked.text
    assert int(blocked.headers["Retry-After"]) >= 1
    assert _post(env, mint(sub="another-sub")).status_code == 200


def test_route_ceiling_applies_before_the_token_is_parsed(env, monkeypatch):
    monkeypatch.setattr(routes_embed_session, "_ROUTE_RPM", 3)
    for _ in range(3):
        assert _post(env, "garbage").status_code == 401
    assert _post(env, "garbage").status_code == 429


def test_quota_keys_never_carry_the_token_or_raw_sub(env, monkeypatch):
    seen: list[str] = []
    real = env["limiter"]

    class _Spy:
        def check(self, bucket, ident, **kw):
            seen.append(f"{bucket}|{ident}")
            return real.check(bucket, ident, **kw)

    monkeypatch.setattr(routes_embed_session, "limiter", lambda: _Spy())
    token = mint(sub="raw-sub-value")
    assert _post(env, token).status_code == 200
    joined = " ".join(seen)
    assert "raw-sub-value" not in joined and token not in joined


# ── metrics ─────────────────────────────────────────────────────────────────

def test_outcome_metric_is_counted(env):
    ok = routes_embed_session.EMBED_SESSION_TOTAL.labels("ok")
    bad = routes_embed_session.EMBED_SESSION_TOTAL.labels("invalid_sso_token")
    ok0, bad0 = ok._value.get(), bad._value.get()
    _post(env, mint())
    _post(env, "garbage")
    assert ok._value.get() == ok0 + 1 and bad._value.get() == bad0 + 1


def test_malformed_config_fails_at_validation(monkeypatch):
    set_embed_env(monkeypatch, AGENTOS_EMBED_SSO_TENANTS="not json")
    with pytest.raises(ValueError):
        routes_embed_session.validate_embed_config()
