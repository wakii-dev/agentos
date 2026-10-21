"""TD-0801 — the BFF's password login is throttled and audited by CORE.

Since fix/v3-login-single-client the BFF runs the ROPC grant itself, so core
``/auth/login`` no longer sees password logins. ``/internal/bff/login/{check,audit}``
give the authority back to core, reusing ``routes_auth.throttle_login`` /
``record_login`` (one bucket, one audit writer for both doors). Each test is red when
the corresponding piece is reverted:

* the door accepts ONLY ``AGENTOS_BFF_INTERNAL_TOKEN`` and fails closed when unset;
* ``check`` shares the per-username bucket with core ``/auth/login`` → 429 + Retry-After;
* ``audit`` writes ``login`` / ``login_failed`` with ip, User-Agent header, reason CLASS only;
* a store fault on ``audit`` is a 500 (the BFF then refuses the login), never swallowed.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import auth as auth_mod
from services.api import routes_auth, routes_auth_internal
from services.api.rate_limit_redis import QuotaLimiter

TOKEN = "bff-guard-test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


class _Rejected:
    status_code = 401

    def json(self) -> dict:
        return {"error": "invalid_grant"}


class _SpyStore:
    def __init__(self, fail: bool = False) -> None:
        self.rows: list[dict] = []
        self.fail = fail

    def audit(self, **kw) -> None:
        if self.fail:
            raise RuntimeError("db down")
        self.rows.append(kw)


@pytest.fixture
def store(monkeypatch) -> _SpyStore:
    spy = _SpyStore()
    monkeypatch.setattr(routes_auth, "_get_store", lambda: spy)
    return spy


@pytest.fixture
def client(monkeypatch, store):
    monkeypatch.setenv("AGENTOS_BFF_INTERNAL_TOKEN", TOKEN)
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", "edge-token")
    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Rejected())
    fresh = QuotaLimiter(redis_client=None)
    monkeypatch.setattr(routes_auth, "limiter", lambda: fresh)
    app = FastAPI()
    app.include_router(routes_auth.router)
    app.include_router(routes_auth_internal.router)
    return TestClient(app, raise_server_exceptions=False)


CHECK = "/internal/bff/login/check"
AUDIT = "/internal/bff/login/audit"


@pytest.mark.parametrize("path,body", [
    (CHECK, {"username": "finance.lead"}),
    (AUDIT, {"username": "finance.lead", "outcome": "success"}),
])
def test_door_accepts_only_the_bff_token(client, monkeypatch, path, body):
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers={"Authorization": "Bearer nope"}).status_code == 401
    # Another internal caller's secret does not open this door (TD-0521 pattern).
    assert client.post(path, json=body,
                       headers={"Authorization": "Bearer edge-token"}).status_code == 401
    assert client.post(path, json=body, headers=H).status_code == 200
    monkeypatch.setenv("AGENTOS_BFF_INTERNAL_TOKEN", "")
    assert client.post(path, json=body, headers=H).status_code == 401  # fail closed


def test_check_throttles_per_username_with_retry_after(client):
    for _ in range(routes_auth._LOGIN_PER_USERNAME_RPM):
        ok = client.post(CHECK, json={"username": "finance.lead"}, headers=H)
        assert ok.status_code == 200 and ok.json() == {"allowed": True}
    blocked = client.post(CHECK, json={"username": " Finance.Lead "}, headers=H)
    assert blocked.status_code == 429, blocked.text
    assert int(blocked.headers["Retry-After"]) >= 1
    assert client.post(CHECK, json={"username": "admin.platform"}, headers=H).status_code == 200


def test_check_shares_the_bucket_with_core_auth_login(client):
    """One authority: guesses through core /auth/login and through the BFF add up."""
    for _ in range(routes_auth._LOGIN_PER_USERNAME_RPM):
        assert client.post("/auth/login",
                           json={"username": "finance.lead", "password": "g"}).status_code == 401
    assert client.post(CHECK, json={"username": "finance.lead"}, headers=H).status_code == 429


def test_audit_success_and_failure_rows(client, store):
    ok = client.post(AUDIT, headers=H, json={
        "username": "finance.lead", "outcome": "success",
        "client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0"})
    assert ok.status_code == 200, ok.text
    bad = client.post(AUDIT, headers=H, json={
        "username": "finance.lead", "outcome": "failure", "reason": "invalid_credentials",
        "client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0", "password": "must-not-land"})
    assert bad.status_code == 200, bad.text
    assert store.rows == [
        {"actor": "finance.lead", "event_type": "login",
         "payload": {"client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0"}},
        {"actor": "finance.lead", "event_type": "login_failed",
         "payload": {"client_ip": "10.1.2.3", "user_agent": "Mozilla/5.0",
                     "reason": "invalid_credentials"}},
    ]
    assert "must-not-land" not in repr(store.rows)


@pytest.mark.parametrize("body", [
    {"username": "u", "outcome": "failure"},                                   # no reason
    {"username": "u", "outcome": "failure", "reason": "Invalid user credentials"},  # free text
    {"username": "u", "outcome": "maybe"},
    {"username": "u" * 300, "outcome": "success"},
])
def test_audit_rejects_unbounded_or_free_text(client, store, body):
    assert client.post(AUDIT, headers=H, json=body).status_code == 422
    assert store.rows == []


def test_audit_store_fault_is_not_swallowed(client, store):
    store.fail = True
    resp = client.post(AUDIT, headers=H, json={"username": "u", "outcome": "success"})
    assert resp.status_code == 500
