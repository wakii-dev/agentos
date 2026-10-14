"""Tests for Sprint 14 Workflow Builder draft endpoints — full CRUD + publish."""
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


TID = "tpl_test_s14"


class TestCreateDraft:
    def test_create_draft_success(self, client):
        """POST /api/templates/{tid}/drafts creates a draft and returns 200."""
        resp = client.post(
            f"/templates/{TID}/drafts",
            json={"name": "Test Draft", "nodes": [{"id": "s1", "type": "transform", "position": {"x": 0, "y": 0}, "data": {"label": "Step 1", "stepType": "transform"}}], "edges": []},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"].startswith("draft_")
        assert data["status"] == "draft"
        assert data["name"] == "Test Draft"

    def test_create_draft_minimal(self, client):
        """POST with empty body still creates a draft."""
        resp = client.post(f"/templates/{TID}/drafts", json={})
        assert resp.status_code == 200
        assert resp.json()["status"] == "draft"


class TestListDrafts:
    def test_list_drafts_returns_list(self, client):
        """GET /api/templates/{tid}/drafts returns a list."""
        # Create one first
        client.post(f"/templates/{TID}/drafts", json={"name": "List Test"})
        resp = client.get(f"/templates/{TID}/drafts")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 1


class TestGetDraft:
    def test_get_draft_success(self, client):
        """GET /api/templates/{tid}/drafts/{did} returns the draft."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Get Test", "nodes": [{"id": "n1"}], "edges": []})
        did = create_resp.json()["id"]
        resp = client.get(f"/templates/{TID}/drafts/{did}")
        assert resp.status_code == 200
        assert resp.json()["id"] == did

    def test_get_draft_not_found(self, client):
        """GET with invalid ID returns 404."""
        resp = client.get(f"/templates/{TID}/drafts/nonexistent")
        assert resp.status_code == 404


class TestUpdateDraft:
    def test_update_draft_success(self, client):
        """PUT /api/templates/{tid}/drafts/{did} updates the draft."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Update Test"})
        did = create_resp.json()["id"]
        resp = client.put(
            f"/templates/{TID}/drafts/{did}",
            json={"name": "Updated Name", "nodes": [{"id": "n2"}]},
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Updated Name"

    def test_update_published_draft_fails(self, client):
        """PUT on a published draft returns 409."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Pub Test"})
        did = create_resp.json()["id"]
        client.post(f"/templates/{TID}/drafts/{did}/publish")
        resp = client.put(f"/templates/{TID}/drafts/{did}", json={"name": "Nope"})
        assert resp.status_code == 409


class TestDeleteDraft:
    def test_delete_draft_success(self, client):
        """DELETE /api/templates/{tid}/drafts/{did} removes the draft."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Delete Test"})
        did = create_resp.json()["id"]
        resp = client.delete(f"/templates/{TID}/drafts/{did}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "deleted"
        # Verify gone
        get_resp = client.get(f"/templates/{TID}/drafts/{did}")
        assert get_resp.status_code == 404


class TestPublishDraft:
    def test_publish_draft_success(self, client):
        """POST /api/templates/{tid}/drafts/{did}/publish publishes."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Publish Test"})
        did = create_resp.json()["id"]
        resp = client.post(f"/templates/{TID}/drafts/{did}/publish")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "published"
        assert data["published_by"] == "admin.platform"

    def test_publish_already_published_fails(self, client):
        """POST publish on already-published draft returns 409."""
        create_resp = client.post(f"/templates/{TID}/drafts", json={"name": "Double Pub"})
        did = create_resp.json()["id"]
        client.post(f"/templates/{TID}/drafts/{did}/publish")
        resp = client.post(f"/templates/{TID}/drafts/{did}/publish")
        assert resp.status_code == 409

    def test_publish_not_found(self, client):
        """POST publish on nonexistent draft returns 404."""
        resp = client.post(f"/templates/{TID}/drafts/nonexistent/publish")
        assert resp.status_code == 404
