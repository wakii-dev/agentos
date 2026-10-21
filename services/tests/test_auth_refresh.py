"""Token renewal at the core boundary — ``POST /auth/refresh`` (O-6, TD-0436).

What this pins (each test is RED if the matching line is reverted):

* ``login`` passes ``refresh_token`` + ``expires_in`` through. Dropping them at
  the source is the original defect: the BFF then has nothing to renew with, a
  web session outlives its 5-minute token, and ``/bff/auth/session`` keeps
  saying "signed in" while every data call 401s.
* ``refresh`` runs the refresh grant on the **same Keycloak client** that issued
  the token. A refresh token is bound to its issuing client, so a second client
  identity here means ``invalid_grant`` on the first renewal in production.
* A rejected grant is an opaque **401**; an unreachable Keycloak is a **503**.
  The BFF keys its "destroy the session" vs "keep it, retry" decision off that
  distinction, so collapsing them logs every user out on an infra blip.
* Keycloak's OAuth error body is never forwarded (user enumeration + token
  state leak), and no credential appears in a response or an exception message.

No network: the ROPC/refresh branch is forced on and ``httpx.post`` is stubbed,
mirroring ``test_auth.py::test_login_keycloak_branch_unions_client_roles``.
"""
from __future__ import annotations

import httpx
import jwt
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from services.api import auth as auth_mod
from services.api.config_infra import get_keycloak_ropc_client_id
from services.api.routes_auth import router

# Values that must never show up in a response body or a log line.
REFRESH_TOKEN = "KC-REFRESH-TOKEN-SERVER-SIDE-ONLY"
ROTATED_REFRESH_TOKEN = "KC-REFRESH-TOKEN-ROTATED"


def _access_token(username: str = "finance.lead") -> str:
    """A Keycloak-shaped access token (signature irrelevant — never verified
    on this path; ``_grant`` decodes it unverified for the profile only)."""
    return jwt.encode(
        {
            "preferred_username": username,
            "email": f"{username}@fptshop",
            "name": "Finance Lead",
            "chain": "fptshop",
            "realm_access": {"roles": ["offline_access"]},
            "resource_access": {auth_mod.KEYCLOAK_AUDIENCE: {"roles": ["finance.tax_lead"]}},
        },
        "unused-signing-key",
        algorithm="HS256",
    )


class _Resp:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


@pytest.fixture
def keycloak(monkeypatch):
    """Force the Keycloak branch and record every token-endpoint call."""
    calls: list[dict] = []
    responses: list[_Resp] = []

    def _post(url, **kwargs):
        calls.append({"url": url, "data": dict(kwargs.get("data") or {}),
                      "timeout": kwargs.get("timeout")})
        if not responses:
            raise AssertionError("unexpected token-endpoint call")
        return responses.pop(0)

    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(httpx, "post", _post)
    return {"calls": calls, "queue": responses}


def _ok(access: str | None = None, refresh: str | None = REFRESH_TOKEN,
        expires_in: int | None = 300) -> _Resp:
    payload: dict = {"access_token": access or _access_token()}
    if refresh is not None:
        payload["refresh_token"] = refresh
    if expires_in is not None:
        payload["expires_in"] = expires_in
    return _Resp(200, payload)


# ── login carries the renewal material ───────────────────────────────────────

def test_login_returns_refresh_token_and_expires_in(keycloak):
    """RED when ``login``/``_grant`` stops passing the two fields through —
    which is exactly the TD-0436 defect at its source."""
    keycloak["queue"].append(_ok())

    result = auth_mod.login("finance.lead", "demo")

    assert result["refresh_token"] == REFRESH_TOKEN
    assert result["expires_in"] == 300
    # Profile still built through the canonical role union (client roles too).
    assert "finance.tax_lead" in result["user"]["roles"]
    assert keycloak["calls"][0]["data"]["grant_type"] == "password"


def test_login_omits_fields_keycloak_did_not_send(keycloak):
    """No invented defaults: an AS that returns neither field yields a response
    without them, so the BFF keeps its "I don't know the expiry" branch instead
    of being told a wrong number."""
    keycloak["queue"].append(_ok(refresh=None, expires_in=None))

    result = auth_mod.login("finance.lead", "demo")

    assert "refresh_token" not in result
    assert "expires_in" not in result


def test_dev_login_reports_expires_in_without_a_refresh_token():
    """Dev auth: one response shape (``expires_in`` present) but no refresh
    token — there is no AS to refresh against, and minting a second kind of
    credential nobody validates would be worse than saying so."""
    result = auth_mod.login("finance.lead", "demo")

    assert result["expires_in"] == auth_mod.DEV_TOKEN_TTL_S
    assert "refresh_token" not in result


# ── the refresh grant itself ─────────────────────────────────────────────────

def test_refresh_uses_the_refresh_grant_on_the_issuing_client(keycloak):
    """RED when the grant type or the client id drifts: a refresh token is
    bound to the client that issued it, so login and refresh MUST share one."""
    keycloak["queue"].append(_ok(access="NEW-ACCESS", refresh=ROTATED_REFRESH_TOKEN))

    result = auth_mod.refresh(REFRESH_TOKEN)

    sent = keycloak["calls"][0]["data"]
    assert sent["grant_type"] == "refresh_token"
    assert sent["refresh_token"] == REFRESH_TOKEN
    assert sent["client_id"] == get_keycloak_ropc_client_id() == "agentos-web"
    assert result["access_token"] == "NEW-ACCESS"
    # Rotation is carried back so the BFF can replace what it stores.
    assert result["refresh_token"] == ROTATED_REFRESH_TOKEN
    assert result["expires_in"] == 300
    # Same client as the password grant — pinned against a second identity.
    keycloak["queue"].append(_ok())
    auth_mod.login("finance.lead", "demo")
    assert keycloak["calls"][1]["data"]["client_id"] == sent["client_id"]


def test_refresh_keeps_the_profile_so_role_changes_land(keycloak):
    """The renewed token is the authority on roles; the response carries the
    profile so a BFF session cannot serve a stale one for the next 8 hours."""
    keycloak["queue"].append(_ok(access=_access_token("finance.operator")))

    result = auth_mod.refresh(REFRESH_TOKEN)

    assert result["user"]["username"] == "finance.operator"
    assert "finance.tax_lead" in result["user"]["roles"]


def test_rejected_refresh_is_an_opaque_401(keycloak):
    """Keycloak answers ``400 invalid_grant`` for an expired/revoked token.

    It must surface as 401 (the BFF's "this session is dead" signal) and must
    NOT echo Keycloak's error body — that body says whether the token merely
    expired or was revoked, and in the password grant whether the user exists.
    """
    keycloak["queue"].append(_Resp(400, {"error": "invalid_grant",
                                         "error_description": "Token is not active"}))

    with pytest.raises(HTTPException) as excinfo:
        auth_mod.refresh(REFRESH_TOKEN)

    assert excinfo.value.status_code == 401
    assert excinfo.value.detail == "invalid refresh token"
    detail = str(excinfo.value.detail)
    assert "invalid_grant" not in detail and "not active" not in detail


def test_unreachable_keycloak_is_503_not_401(keycloak, monkeypatch):
    """RED when the two failure modes get collapsed: the BFF destroys a session
    on 401 but keeps it on 5xx, so a Keycloak blip returning 401 would log
    every signed-in user out."""
    def _boom(url, **kwargs):
        raise httpx.ConnectError("no route to host")

    monkeypatch.setattr(httpx, "post", _boom)

    with pytest.raises(HTTPException) as excinfo:
        auth_mod.refresh(REFRESH_TOKEN)

    assert excinfo.value.status_code == 503


def test_no_credential_appears_in_an_error_message(keycloak, monkeypatch):
    """A 503 carries the transport error; it must never carry the token that
    was being exchanged (exception messages reach logs and, via FastAPI's
    handler, the client)."""
    def _boom(url, **kwargs):
        raise httpx.ConnectError(f"failed posting to {url}")

    monkeypatch.setattr(httpx, "post", _boom)

    with pytest.raises(HTTPException) as excinfo:
        auth_mod.refresh(REFRESH_TOKEN)

    assert REFRESH_TOKEN not in str(excinfo.value.detail)


def test_dev_auth_refuses_to_refresh_loudly():
    """Dev auth has no AS: fail loud rather than hand back a token nobody can
    renew (silent success here would hide a misconfigured deployment)."""
    with pytest.raises(HTTPException) as excinfo:
        auth_mod.refresh("anything")

    assert excinfo.value.status_code == 401


# ── the route ────────────────────────────────────────────────────────────────

def _client() -> TestClient:
    """Just the auth router — no DB/app boot needed for this endpoint."""
    app = FastAPI()
    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def test_route_is_wired_and_pre_auth(keycloak):
    """Pre-auth on purpose: the refresh token IS the credential, and the access
    token it replaces may already be expired — requiring a valid Bearer would
    make the endpoint useless exactly when it is needed."""
    keycloak["queue"].append(_ok(access="NEW-ACCESS"))

    response = _client().post("/auth/refresh", json={"refresh_token": REFRESH_TOKEN})

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"] == "NEW-ACCESS"
    assert body["refresh_token"] == REFRESH_TOKEN


def test_route_requires_a_refresh_token_in_the_body():
    assert _client().post("/auth/refresh", json={}).status_code == 422


def test_route_maps_a_dead_token_to_401(keycloak):
    keycloak["queue"].append(_Resp(400, {"error": "invalid_grant"}))

    response = _client().post("/auth/refresh", json={"refresh_token": REFRESH_TOKEN})

    assert response.status_code == 401
    assert "invalid_grant" not in response.text
