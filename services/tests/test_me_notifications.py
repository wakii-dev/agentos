"""Per-user notification channel prefs API tests — routes_me.

Covers:
  * GET defaults (fail-safe in_app=true, others false) when none saved.
  * PUT → GET round-trip (persist reflected on read).
  * Per-user isolation (one user's prefs do not bleed into another's).
  * 401 when unauthenticated; allowed (200) for a normal non-admin user.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token

# Two distinct, NON-admin authenticated users (these are SELF prefs).
_USER_A = "finance.approver"
_USER_B = "finance.auditor"


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture(autouse=True)
def _reset_prefs():
    """Reset both test users to defaults before each test (shared store)."""
    from services.api.app import get_store
    from services.runtime import user_notification_prefs_store as prefs_store
    for user in (_USER_A, _USER_B):
        prefs_store.set_prefs(get_store(), user, dict(prefs_store.DEFAULT_PREFS))
    yield


# ── GET ───────────────────────────────────────────────────────────────────────

def test_get_defaults(client):
    resp = client.get("/me/notifications/channels", headers=_hdr(_USER_A))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # User-pref booleans + the org-level FPT Chat status block (truth-in-settings).
    assert set(body) == {"in_app", "email", "teams", "zalo", "fptchat"}
    # Fail-safe defaults: in_app on, the rest off.
    assert {k: body[k] for k in ("in_app", "email", "teams", "zalo")} == {
        "in_app": True, "email": False, "teams": False, "zalo": False,
    }
    # FPT Chat is the REAL delivery channel — reported read-only as enabled/configured.
    assert set(body["fptchat"]) == {"enabled", "configured"}
    assert isinstance(body["fptchat"]["enabled"], bool)
    assert isinstance(body["fptchat"]["configured"], bool)


def test_get_requires_auth(client):
    resp = client.get("/me/notifications/channels")
    assert resp.status_code == 401


# ── PUT round-trip ─────────────────────────────────────────────────────────────

def test_put_then_get_round_trip(client):
    body = {"in_app": False, "email": True, "teams": True, "zalo": False}
    resp = client.put("/me/notifications/channels", json=body, headers=_hdr(_USER_A))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True}

    got = client.get("/me/notifications/channels", headers=_hdr(_USER_A))
    assert got.status_code == 200
    # GET now also carries the read-only fptchat status block; compare prefs only.
    got_body = got.json()
    assert {k: got_body[k] for k in body} == body


def test_put_requires_auth(client):
    body = {"in_app": True, "email": False, "teams": False, "zalo": False}
    resp = client.put("/me/notifications/channels", json=body)
    assert resp.status_code == 401


def test_put_non_bool_rejected_422(client):
    # The locked contract is "booleans" — a non-boolean JSON value must 422
    # (StrictBool), not be silently coerced (e.g. 1 → true).
    for bad in (1, 0, "true", "yes", None, 1.5):
        body = {"in_app": bad, "email": False, "teams": False, "zalo": False}
        resp = client.put("/me/notifications/channels", json=body, headers=_hdr(_USER_A))
        assert resp.status_code == 422, f"{bad!r} should be rejected: {resp.text}"


def test_put_missing_channel_422(client):
    # All four channels are required by the contract.
    body = {"in_app": True, "email": False, "teams": False}  # missing zalo
    resp = client.put("/me/notifications/channels", json=body, headers=_hdr(_USER_A))
    assert resp.status_code == 422


def test_normal_user_allowed(client):
    # A non-admin authenticated user can both read and write their own prefs.
    body = {"in_app": True, "email": True, "teams": False, "zalo": True}
    put = client.put("/me/notifications/channels", json=body, headers=_hdr(_USER_B))
    assert put.status_code == 200
    got = client.get("/me/notifications/channels", headers=_hdr(_USER_B))
    assert got.status_code == 200
    got_body = got.json()
    assert {k: got_body[k] for k in body} == body


# ── Per-user isolation ─────────────────────────────────────────────────────────

def test_prefs_are_per_user(client):
    # User A saves a distinctive set; User B still sees defaults.
    a_body = {"in_app": False, "email": True, "teams": True, "zalo": True}
    client.put("/me/notifications/channels", json=a_body, headers=_hdr(_USER_A))

    b_got = client.get("/me/notifications/channels", headers=_hdr(_USER_B)).json()
    assert {k: b_got[k] for k in ("in_app", "email", "teams", "zalo")} == {
        "in_app": True, "email": False, "teams": False, "zalo": False,
    }

    a_got = client.get("/me/notifications/channels", headers=_hdr(_USER_A)).json()
    assert {k: a_got[k] for k in a_body} == a_body


# ── Identity provider (Security panel — honest, no dummy MFA/SSO/session data) ──

def test_identity_requires_auth(client):
    assert client.get("/me/identity").status_code == 401


def test_identity_reports_provider_and_account_url(client):
    resp = client.get("/me/identity", headers=_hdr(_USER_A))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"provider", "account_url"}
    assert body["provider"] in ("keycloak", "dev")
    # Never a fabricated status — only the provider + a (possibly null) real URL.
    assert body["account_url"] is None or isinstance(body["account_url"], str)
    if body["provider"] == "dev":
        # No external IdP in dev-auth → no account console to link to.
        assert body["account_url"] is None
