"""Phase 1 auth_local tests: scrypt + JWT + /auth routes (plan tasks 1.0-1.2)."""
from __future__ import annotations

import time

import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient

from services.api.auth import local as auth_local, routes as auth_routes
from services.api.app import app


SECRET = "test-secret-for-auth-suite"


@pytest.fixture(autouse=True)
def _secret_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", SECRET)
    auth_routes._login_attempts.clear()


# ── password hashing ─────────────────────────────────────────────────────────
def test_password_roundtrip():
    stored = auth_local.hash_password("s3cret")
    assert stored.startswith("scrypt$")
    assert auth_local.verify_password("s3cret", stored)
    assert not auth_local.verify_password("wrong", stored)


def test_password_malformed_stored_hash_is_rejected():
    assert not auth_local.verify_password("x", "garbage")
    assert not auth_local.verify_password("x", "bcrypt$abc$def")


# ── secret fail-closed ───────────────────────────────────────────────────────
def test_missing_secret_fails_loud(monkeypatch):
    monkeypatch.delenv("AGENTOS_AUTH_SECRET", raising=False)
    with pytest.raises(auth_local.AuthSecretError):
        auth_local.issue_token("a@b.c", "admin")


def test_app_boot_without_secret_raises(monkeypatch):
    monkeypatch.delenv("AGENTOS_AUTH_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="AGENTOS_AUTH_SECRET"), TestClient(app) as client:
        client.get("/healthz")  # pragma: no cover — startup raises first


# ── tokens ───────────────────────────────────────────────────────────────────
def test_token_roundtrip():
    token = auth_local.issue_token("a@b.c", "admin")
    claims = auth_local.verify_token(token)
    assert claims is not None
    assert claims["sub"] == "a@b.c"
    assert claims["role"] == "admin"
    assert claims["exp"] - claims["iat"] == auth_local.SESSION_TTL_S


def test_expired_token_is_rejected():
    expired = pyjwt.encode(
        {"sub": "a@b.c", "role": "member", "iat": 0, "exp": 1},
        SECRET,
        algorithm="HS256",
    )
    assert auth_local.verify_token(expired) is None


def test_token_signed_with_other_secret_is_rejected():
    token = pyjwt.encode({"sub": "a@b.c", "exp": int(time.time()) + 60}, "other", algorithm="HS256")
    assert auth_local.verify_token(token) is None


# ── routes ───────────────────────────────────────────────────────────────────
_FAKE_USER = {
    "email": "hoi@x.local",
    "password_hash": auth_local.hash_password("right"),
    "display_name": "hoi",
    "role": "admin",
}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(auth_routes, "_fetch_user", lambda email: _FAKE_USER if email == _FAKE_USER["email"] else None)
    with TestClient(app) as c:
        yield c


def test_login_wrong_password_401(client):
    r = client.post("/auth/login", json={"email": "hoi@x.local", "password": "wrong"})
    assert r.status_code == 401


def test_login_unknown_email_401(client):
    r = client.post("/auth/login", json={"email": "no@x.local", "password": "right"})
    assert r.status_code == 401


def test_login_ok_sets_strict_http_only_cookie(client):
    r = client.post("/auth/login", json={"email": "hoi@x.local", "password": "right"})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "admin"
    set_cookie = r.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie


def test_me_with_and_without_session(client):
    assert client.get("/auth/me").status_code == 401
    client.post("/auth/login", json={"email": "hoi@x.local", "password": "right"})
    r = client.get("/auth/me")
    assert r.status_code == 200
    assert r.json() == {"email": "hoi@x.local", "role": "admin"}


def test_rate_limit_blocks_6th_attempt(client):
    for _ in range(auth_routes._RATE_LIMIT):
        client.post("/auth/login", json={"email": "hoi@x.local", "password": "wrong"})
    r = client.post("/auth/login", json={"email": "hoi@x.local", "password": "right"})
    assert r.status_code == 429


def test_healthz_open_without_session(client):
    assert client.get("/healthz").status_code == 200


def test_guarded_route_401_without_cookie(client):
    assert client.get("/some-future-route").status_code == 401


def test_logout_clears_cookie(client):
    client.post("/auth/login", json={"email": "hoi@x.local", "password": "right"})
    assert client.get("/auth/me").status_code == 200
    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401
