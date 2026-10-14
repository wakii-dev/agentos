"""Tenant-isolation tests for onboarding create-session.

The tenant is a security boundary (Stage 3H): it MUST come from the verified
identity's chain claim, never the request body. These tests prove a caller
cannot create an onboarding session in another tenant's scope, and that a
client-supplied ``tenant_id`` in the body is ignored.

``_upsert_session_data`` writes via direct psycopg (Postgres only), so it is
patched to a recorder here — the test exercises the tenant-derivation logic in
the endpoint, not the DB write (the in-memory review gate needs no DB).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import services.api.routes_onboarding as onb
from services.api.app import app
from services.api.auth import make_dev_token


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _capture_upsert(monkeypatch):
    """Replace the Postgres write with a recorder so the test needs no DB."""
    calls: list[dict] = []

    def _fake_upsert(session_id, tenant_id, data, *, name="", intent=""):
        calls.append({"session_id": session_id, "tenant_id": tenant_id})

    monkeypatch.setattr(onb, "_upsert_session_data", _fake_upsert)
    return calls


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


class TestCreateSessionTenantFromIdentity:
    def test_tenant_comes_from_identity_not_body(self, client, _capture_upsert):
        # builder.finance → chain "fptshop". Even if the body smuggles a foreign
        # tenant_id, the response + persisted row must use the identity's tenant.
        resp = client.post(
            "/onboarding/sessions",
            json={"name": "x", "intent": "tax", "tenant_id": "long_chau"},
            headers=_hdr("builder.finance"),
        )
        assert resp.status_code == 200
        assert resp.json()["tenant_id"] == "fptshop"
        assert _capture_upsert[-1]["tenant_id"] == "fptshop"

    def test_different_identity_yields_different_tenant(self, client, _capture_upsert):
        # admin.platform → chain "long_chau".
        resp = client.post(
            "/onboarding/sessions",
            json={"name": "y"},
            headers=_hdr("admin.platform"),
        )
        assert resp.status_code == 200
        assert resp.json()["tenant_id"] == "long_chau"
        assert _capture_upsert[-1]["tenant_id"] == "long_chau"

    def test_no_token_is_rejected(self, client, _capture_upsert):
        resp = client.post("/onboarding/sessions", json={"name": "z"})
        assert resp.status_code in (401, 403)
        assert _capture_upsert == []  # never reached the write path
