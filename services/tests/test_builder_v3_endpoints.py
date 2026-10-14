"""Tests for WS 2.3 — AI Builder Copilot v3 endpoints."""
from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

import jwt
import pytest
from fastapi.testclient import TestClient

from services.api.app import app


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def auth_headers():
    from services.api.auth import make_dev_token
    token = make_dev_token("builder.finance")
    return {"Authorization": f"Bearer {token}"}


def _chainless_token() -> str:
    """A valid-but-chainless dev token (identity carries no tenant claim).

    Stage 3H: tenant is a security boundary derived ONLY from the verified
    identity's chain claim; a token without one must be rejected, never
    silently scoped to a username pseudo-tenant.
    """
    from services.api.auth import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE
    now = int(time.time())
    claims = {
        "iss": "agentops-dev", "aud": KEYCLOAK_AUDIENCE,
        "sub": "ghost", "preferred_username": "ghost", "email": "ghost@local",
        "name": "Ghost", "roles": ["builder.finance"], "groups": ["builder.finance"],
        # NOTE: no "chain" claim.
        "iat": now, "exp": now + 3600,
    }
    return jwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


# ── POST /api/ai/draft-workflow-v3 ───────────────────────────────────────────

class TestDraftWorkflowV3:
    def test_no_auth_returns_401_or_403(self, client):
        resp = client.post("/api/ai/draft-workflow-v3", json={"message": "test"})
        assert resp.status_code in (401, 403)

    def test_multi_turn_happy_path(self, client, auth_headers):
        # First turn
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow đối soát thuế CQT vs BI"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data
        assert data["reply"]
        assert data["revised_dsl"] is not None
        assert data["graph_dsl"] is not None
        assert data["cycle_count"] >= 1
        session_id = data["session_id"]

        # Second turn (refinement)
        resp2 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"session_id": session_id, "message": "Thêm bước gửi email thông báo"},
            headers=auth_headers,
        )
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["session_id"] == session_id
        assert data2["revised_dsl"] is not None

    def test_citations_present(self, client, auth_headers):
        """Citations list is always present (may be empty if KB not seeded)."""
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Đối soát thuế"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "citations" in data
        assert isinstance(data["citations"], list)

    def test_validation_included(self, client, auth_headers):
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "validation" in data
        assert "valid" in data["validation"]


# ── Tenant isolation (A2 — tenant→Keycloak hardening) ────────────────────────

class TestCopilotTenantIsolation:
    """The copilot's RAG citations + conversation memory MUST be tenant-scoped
    by the verified identity, not by any client-supplied value. Two guarantees:

      1. Fail-closed: a token with no chain claim is rejected (403 NO_TENANT) —
         never silently scoped to a username pseudo-tenant.
      2. Identity-bound: the memory store is opened with the tenant derived from
         the token's chain claim, so a builder session under tenant A is
         structurally invisible to tenant B even with the same session_id.
    """

    def test_chainless_token_rejected_403(self, client):
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow"},
            headers={"Authorization": f"Bearer {_chainless_token()}"},
        )
        assert resp.status_code == 403, resp.text
        assert "NO_TENANT" in resp.text

    def test_memory_store_scoped_to_identity_tenant(self, client):
        """The memory store must be opened with the caller's chain (fptshop),
        proving session state cannot leak across tenants."""
        from services.api.auth import make_dev_token

        captured: list[str] = []

        def _fake_store(tenant_id: str):
            captured.append(tenant_id)
            return MagicMock(get=MagicMock(return_value=None), put=MagicMock())

        # builder.finance is chain=fptshop; builder.tax is also fptshop, so use a
        # cross-tenant pair via the chainless guard above + a positive fptshop case.
        with patch("services.api.routes_builder_v3.get_memory_store", _fake_store):
            resp = client.post(
                "/api/ai/draft-workflow-v3",
                json={"message": "Đối soát thuế", "session_id": "shared_sid"},
                headers={"Authorization": f"Bearer {make_dev_token('builder.finance')}"},
            )
        assert resp.status_code == 200, resp.text
        # Every memory access for this request was scoped to the caller's tenant.
        assert captured, "memory store was never opened"
        assert all(t == "fptshop" for t in captured), captured


# ── POST /api/ai/explain-step ────────────────────────────────────────────────

class TestExplainStep:
    def test_no_auth(self, client):
        resp = client.post("/api/ai/explain-step", json={"step": {"type": "transform"}})
        assert resp.status_code in (401, 403)

    def test_explain_returns_text(self, client, auth_headers):
        resp = client.post(
            "/api/ai/explain-step",
            json={"step": {"type": "reconcile", "title": "Đối soát BI vs CQT"}},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["explanation"]
        assert "citations" in data


# ── POST /api/ai/validate-dsl-pre-save ───────────────────────────────────────

class TestValidateDSLPreSave:
    def test_no_auth(self, client):
        resp = client.post("/api/ai/validate-dsl-pre-save", json={"dsl": {}})
        assert resp.status_code in (401, 403)

    def test_valid_dsl(self, client, auth_headers):
        dsl = {
            "nodes": [
                {"id": "s1", "type": "transform", "position": {"x": 0, "y": 0},
                 "data": {"label": "Step 1", "stepType": "transform", "filters": [], "group_columns": ["A"]}},
            ],
            "edges": [],
        }
        resp = client.post(
            "/api/ai/validate-dsl-pre-save",
            json={"dsl": dsl},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "valid" in data
        assert "issues" in data

    def test_invalid_dsl_returns_issues(self, client, auth_headers):
        dsl = {
            "nodes": [
                {"id": "", "type": "transform", "position": {"x": 0, "y": 0}, "data": {}},
            ],
            "edges": [{"source": "x", "target": "y"}],  # dangling
        }
        resp = client.post(
            "/api/ai/validate-dsl-pre-save",
            json={"dsl": dsl},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert len(data["issues"]) > 0


# ── POST /api/ai/test-run-synthetic ──────────────────────────────────────────

class TestTestRunSynthetic:
    def test_no_auth(self, client):
        resp = client.post("/api/ai/test-run-synthetic", json={"dsl": {}})
        assert resp.status_code in (401, 403)

    def test_synthetic_run(self, client, auth_headers):
        dsl = {
            "steps": [
                {"id": "s1", "type": "transform", "title": "T1"},
                {"id": "s2", "type": "reconcile", "title": "T2"},
            ]
        }
        resp = client.post(
            "/api/ai/test-run-synthetic",
            json={"dsl": dsl},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["steps_executed"] == 2
        assert "synthetic_input" in data
        assert "outputs_per_step" in data


# ── POST /api/ai/suggest-schedule ────────────────────────────────────────────

class TestSuggestSchedule:
    def test_no_auth(self, client):
        resp = client.post("/api/ai/suggest-schedule", json={"workflow": {}})
        assert resp.status_code in (401, 403)

    def test_suggest_returns_cron(self, client, auth_headers):
        workflow = {
            "steps": [
                {"id": "s1", "type": "transform"},
                {"id": "s2", "type": "report"},
            ]
        }
        resp = client.post(
            "/api/ai/suggest-schedule",
            json={"workflow": workflow},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["cron"]
        assert data["retry"]
        assert data["rationale"]
        assert "citations" in data
