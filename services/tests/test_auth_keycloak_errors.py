"""TD-0559 — an unreachable Keycloak yields a FIXED 503 message; the transport error
(hostnames, ports, resolver output) is logged server-side, never returned to the client.

Also pins the narrowed exception (TD-0254): only transport errors (``httpx.HTTPError``)
become a 503 — a programming error is not disguised as "Keycloak is down".
"""
from __future__ import annotations

import logging

import httpx
import pytest
from fastapi import HTTPException

from services.api import auth_keycloak

INTERNAL_HOST = "keycloak.agentos-infra.svc.cluster.local:8080"


def _boom(url, **kwargs):
    raise httpx.ConnectError(f"[Errno 111] connection refused to {INTERNAL_HOST}")


def test_unreachable_keycloak_returns_a_fixed_message(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "post", _boom)
    caplog.set_level(logging.WARNING, logger="agentos.api.auth_keycloak")

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == auth_keycloak.KEYCLOAK_UNREACHABLE_DETAIL
    assert INTERNAL_HOST not in str(excinfo.value.detail)
    # The detail is not lost: operators still see it in the server log.
    assert INTERNAL_HOST in caplog.text


def test_a_non_transport_error_is_not_reported_as_keycloak_down(monkeypatch):
    def _bug(url, **kwargs):
        raise TypeError("programming error, not an outage")

    monkeypatch.setattr(httpx, "post", _bug)

    with pytest.raises(TypeError):
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")


# ── fix/v3-login-single-client: client fault ≠ wrong password ────────────────
# Incident (CI realm ``ain-dev``, 2026-10-21): the core ROPC used a hard-coded client
# ``agentos-web`` that does not exist there ⇒ Keycloak ``401 invalid_client`` ⇒ the UI
# said "sai mật khẩu". Each test below is RED when that mapping is reverted.


class _TokenResp:
    def __init__(self, status_code: int, payload=None, *, json_ok: bool = True):
        self.status_code = status_code
        self._payload = payload
        self._json_ok = json_ok

    def json(self):
        if not self._json_ok:
            raise ValueError("not json")
        return self._payload


def _respond(monkeypatch, resp: _TokenResp) -> list[dict]:
    sent: list[dict] = []

    def _post(url, **kwargs):
        sent.append(dict(kwargs.get("data") or {}))
        return resp

    monkeypatch.setattr(httpx, "post", _post)
    return sent


@pytest.mark.parametrize("code,status", [
    ("invalid_client", 401), ("unauthorized_client", 400), ("unsupported_grant_type", 400),
])
def test_client_or_grant_fault_is_503_login_misconfigured(monkeypatch, caplog, code, status):
    _respond(monkeypatch, _TokenResp(status, {"error": code}))
    caplog.set_level(logging.ERROR, logger="agentos.api.auth_keycloak")

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant(
            {"grant_type": "password", "username": "u", "password": "SECRET-PW"},
            "invalid credentials")

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == auth_keycloak.LOGIN_MISCONFIGURED_DETAIL
    assert code in caplog.text and "SECRET-PW" not in caplog.text


def test_only_invalid_grant_is_wrong_credentials(monkeypatch):
    _respond(monkeypatch, _TokenResp(401, {"error": "invalid_grant"}))

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")

    assert excinfo.value.status_code == 401
    assert excinfo.value.detail == "invalid credentials"


def test_keycloak_5xx_without_oauth_code_is_unreachable(monkeypatch):
    _respond(monkeypatch, _TokenResp(502, None, json_ok=False))

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == auth_keycloak.KEYCLOAK_UNREACHABLE_DETAIL


@pytest.mark.parametrize("status,payload", [
    (503, {"error": "temporarily_unavailable"}),
    (500, {"error": "unknown_error"}),
    (400, {"error": "server_error"}),
])
def test_keycloak_failing_with_an_oauth_code_is_unreachable_not_misconfigured(
        monkeypatch, status, payload):
    _respond(monkeypatch, _TokenResp(status, payload))

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == auth_keycloak.KEYCLOAK_UNREACHABLE_DETAIL


def test_ropc_client_id_comes_from_settings(monkeypatch):
    monkeypatch.setenv("AGENTOS_KEYCLOAK_ROPC_CLIENT_ID", "agentos-bff")
    sent = _respond(monkeypatch, _TokenResp(401, {"error": "invalid_grant"}))

    with pytest.raises(HTTPException):
        auth_keycloak.keycloak_grant({"grant_type": "refresh_token"}, "invalid refresh token")

    assert sent[0]["client_id"] == "agentos-bff"


def test_login_route_returns_login_misconfigured(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import auth as auth_mod
    from services.api import routes_auth
    from services.api.rate_limit_redis import QuotaLimiter

    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    _respond(monkeypatch, _TokenResp(401, {"error": "invalid_client"}))
    fresh = QuotaLimiter(redis_client=None)
    monkeypatch.setattr(routes_auth, "limiter", lambda: fresh)
    app = FastAPI()
    app.include_router(routes_auth.router)

    response = TestClient(app).post("/auth/login", json={"username": "u", "password": "p"})

    assert response.status_code == 503
    assert response.json() == {"detail": {"error": "login_misconfigured"}}
