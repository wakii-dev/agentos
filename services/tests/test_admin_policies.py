"""Approval-governance policy API tests — routes_admin_policies.

Covers:
  * GET defaults (fail-safe in-code defaults when nothing saved).
  * POST → GET round-trip (persist reflected on read).
  * Validation 422 (negative amount, max_approvers < 1).
  * RBAC 403 for a non-admin on both GET and POST.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime import governance_policy_store as policy_store

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture(autouse=True)
def _reset_policy():
    """Reset the platform policy to in-code defaults before each test so the
    shared store (and its cache) does not leak state between tests."""
    from services.api.app import get_store
    policy_store.set_policy(
        get_store(),
        auto_approve_below=policy_store.DEFAULT_POLICY["auto_approve_below"],
        escalation_threshold=policy_store.DEFAULT_POLICY["escalation_threshold"],
        max_approvers=int(policy_store.DEFAULT_POLICY["max_approvers"]),
    )
    yield


# ── GET ───────────────────────────────────────────────────────────────────────

def test_get_returns_shape_and_defaults(client):
    resp = client.get("/admin/policies", headers=_hdr(_ADMIN))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"auto_approve_below", "escalation_threshold", "max_approvers"}
    assert body["auto_approve_below"] == policy_store.DEFAULT_POLICY["auto_approve_below"]
    assert body["escalation_threshold"] == policy_store.DEFAULT_POLICY["escalation_threshold"]
    assert body["max_approvers"] == int(policy_store.DEFAULT_POLICY["max_approvers"])
    assert isinstance(body["max_approvers"], int)


def test_get_requires_admin(client):
    resp = client.get("/admin/policies", headers=_hdr(_NON_ADMIN))
    assert resp.status_code == 403


# ── POST round-trip ─────────────────────────────────────────────────────────────

def test_post_then_get_round_trip(client):
    body = {"auto_approve_below": 500000.0, "escalation_threshold": 5000000.0,
            "max_approvers": 3}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True}

    got = client.get("/admin/policies", headers=_hdr(_ADMIN))
    assert got.status_code == 200
    assert got.json() == {"auto_approve_below": 500000.0,
                          "escalation_threshold": 5000000.0,
                          "max_approvers": 3}


def test_post_requires_admin(client):
    body = {"auto_approve_below": 1.0, "escalation_threshold": 2.0, "max_approvers": 1}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_NON_ADMIN))
    assert resp.status_code == 403


# ── Validation ─────────────────────────────────────────────────────────────────

def test_post_negative_amount_422(client):
    body = {"auto_approve_below": -1.0, "escalation_threshold": 2.0, "max_approvers": 1}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_ADMIN))
    assert resp.status_code == 422


def test_post_negative_escalation_422(client):
    body = {"auto_approve_below": 1.0, "escalation_threshold": -2.0, "max_approvers": 1}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_ADMIN))
    assert resp.status_code == 422


def test_post_max_approvers_zero_422(client):
    body = {"auto_approve_below": 1.0, "escalation_threshold": 2.0, "max_approvers": 0}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_ADMIN))
    assert resp.status_code == 422


def test_post_max_approvers_non_int_422(client):
    # A non-integer max_approvers is rejected by pydantic int coercion (422).
    body = {"auto_approve_below": 1.0, "escalation_threshold": 2.0, "max_approvers": "abc"}
    resp = client.post("/admin/policies", json=body, headers=_hdr(_ADMIN))
    assert resp.status_code == 422
