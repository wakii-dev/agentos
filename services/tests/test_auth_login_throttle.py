"""TD-0567 — ``/auth/login`` and ``/auth/refresh`` are throttled through the canonical
shared quota component (``rate_limit_redis``) and answer 429 + ``Retry-After``.

The Keycloak branch is forced on and ``httpx.post`` is stubbed (no network). Each test
gets its own ``QuotaLimiter`` with no Redis client, i.e. the documented per-pod
fallback counter, so no window leaks between tests.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import auth as auth_mod
from services.api import routes_auth
from services.api.rate_limit_redis import QuotaLimiter


class _Rejected:
    status_code = 401

    def json(self) -> dict:
        return {"error": "invalid_grant"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Rejected())
    fresh = QuotaLimiter(redis_client=None)
    monkeypatch.setattr(routes_auth, "limiter", lambda: fresh)
    app = FastAPI()
    app.include_router(routes_auth.router)
    return TestClient(app, raise_server_exceptions=False)


def test_login_is_throttled_per_username(client):
    body = {"username": "finance.lead", "password": "guess"}
    for _ in range(routes_auth._LOGIN_PER_USERNAME_RPM):
        assert client.post("/auth/login", json=body).status_code == 401

    blocked = client.post("/auth/login", json=body)
    assert blocked.status_code == 429, blocked.text
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["detail"]["error"] == "RATE_LIMITED"
    # Case/whitespace variants of the same account share the bucket.
    variant = {"username": " Finance.Lead ", "password": "guess"}
    assert client.post("/auth/login", json=variant).status_code == 429
    # Another account is not collateral damage.
    other = {"username": "admin.platform", "password": "guess"}
    assert client.post("/auth/login", json=other).status_code == 401


def test_refresh_is_throttled_per_token(client):
    body = {"refresh_token": "rt-under-attack"}
    for _ in range(routes_auth._REFRESH_PER_TOKEN_RPM):
        assert client.post("/auth/refresh", json=body).status_code == 401

    blocked = client.post("/auth/refresh", json=body)
    assert blocked.status_code == 429, blocked.text
    assert "Retry-After" in blocked.headers
    # The raw refresh token never appears in the response.
    assert "rt-under-attack" not in blocked.text
    assert client.post("/auth/refresh", json={"refresh_token": "other"}).status_code == 401


def test_quota_key_never_carries_the_raw_username(monkeypatch):
    """Review Pass 1 (P2): the login bucket id is a fixed-size digest — an attacker-chosen
    multi-MB username must not become a Redis key (nor appear in one)."""
    seen: list[str] = []

    class _Spy:
        def check(self, tenant_id, user_id, **_kw):
            seen.append(user_id)
            from services.api.rate_limit_redis import QuotaDecision
            return QuotaDecision(allowed=False, scope="user", retry_after=1, limit=1)

    monkeypatch.setattr(auth_mod, "DEV_AUTH", False)
    monkeypatch.setattr(routes_auth, "limiter", lambda: _Spy())
    app = FastAPI()
    app.include_router(routes_auth.router)
    huge = "finance.lead" + "x" * 100_000
    r = TestClient(app).post("/auth/login", json={"username": huge, "password": "p"})
    assert r.status_code == 429
    assert len(seen) == 1 and len(seen[0]) == 32 and "finance.lead" not in seen[0]
