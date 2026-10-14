"""Tests for Sprint 14 Workflow Builder draft endpoints — verify endpoints are implemented (no longer 501)."""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    """Create test client with dev auth enabled."""
    with patch.dict(os.environ, {"AGENTOPS_DEV_AUTH": "1"}, clear=False):
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        return c


TID = "tpl_test123"


def test_list_drafts_implemented(client):
    """GET /api/templates/{tid}/drafts no longer returns 501."""
    resp = client.get(f"/templates/{TID}/drafts")
    assert resp.status_code == 200


def test_create_draft_implemented(client):
    """POST /api/templates/{tid}/drafts no longer returns 501."""
    resp = client.post(f"/templates/{TID}/drafts", json={"nodes": [], "edges": []})
    assert resp.status_code == 200


def test_get_draft_returns_404_for_missing(client):
    """GET /api/templates/{tid}/drafts/{did} returns 404 for nonexistent (not 501)."""
    resp = client.get(f"/templates/{TID}/drafts/nonexistent_id")
    assert resp.status_code == 404


def test_validate_draft_removed(client):
    """POST validate endpoint removed (validation is client-side now)."""
    resp = client.post(f"/templates/{TID}/drafts/some_id/validate")
    assert resp.status_code in (404, 405)  # route no longer exists


def test_dry_run_draft_removed(client):
    """POST dry-run endpoint removed (validation is client-side now)."""
    resp = client.post(f"/templates/{TID}/drafts/some_id/dry-run")
    assert resp.status_code in (404, 405)  # route no longer exists


def test_publish_draft_returns_404_for_missing(client):
    """POST /api/templates/{tid}/drafts/{did}/publish returns 404 for nonexistent (not 501)."""
    resp = client.post(f"/templates/{TID}/drafts/nonexistent_id/publish")
    assert resp.status_code == 404
