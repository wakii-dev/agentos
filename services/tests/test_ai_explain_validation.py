"""Tests for D2.5 — POST /api/ai/explain-validation."""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.runtime.ai.llm_service import LLMResponse, LLMUnavailableError


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def auth_headers(client):
    from services.api.auth import make_dev_token
    token = make_dev_token("builder.finance")
    return {"Authorization": f"Bearer {token}"}


_VALID_NODES = [
    {"id": "n1", "type": "transform", "position": {"x": 0, "y": 0}, "data": {"label": "X", "stepType": "transform"}},
]

_INVALID_NODES = [
    {"id": "n1", "type": "reconcile", "position": {"x": 0, "y": 0}, "data": {"label": "X", "stepType": "reconcile", "tolerance": "wrong"}},
]


# ── 1. No auth → 403 ────────────────────────────────────────────────────────

def test_explain_validation_no_auth(client):
    resp = client.post("/ai/explain-validation", json={"nodes": [], "edges": []})
    assert resp.status_code in (401, 403)


# ── 2. Valid workflow → 'hợp lệ' ────────────────────────────────────────────

def test_explain_validation_valid(client, auth_headers):
    resp = client.post("/ai/explain-validation", json={"nodes": _VALID_NODES, "edges": []}, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "hợp lệ" in data["explanation"]
    assert data["raw_errors"] == []
    assert data["fallback"] is False


# ── 3. Invalid + LLM available → Vietnamese explanation ──────────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
def test_explain_validation_with_llm(mock_complete, client, auth_headers):
    mock_complete.return_value = LLMResponse(
        text="- Trường tolerance phải là object, không phải string\n- Sửa lại tolerance thành {CL_DT: 100}",
        model="claude-haiku-4-5-20251001",
        usage={},
        latency_ms=50.0,
    )

    resp = client.post("/ai/explain-validation", json={"nodes": _INVALID_NODES, "edges": []}, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["raw_errors"]) > 0
    assert data["fallback"] is False
    assert len(data["suggested_fixes"]) >= 1
    assert "tolerance" in data["suggested_fixes"][0]


# ── 4. Invalid + LLM unavailable → fallback ─────────────────────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
def test_explain_validation_fallback(mock_complete, client, auth_headers):
    mock_complete.side_effect = LLMUnavailableError("down")

    resp = client.post("/ai/explain-validation", json={"nodes": _INVALID_NODES, "edges": []}, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["fallback"] is True
    assert len(data["raw_errors"]) > 0
    assert data["suggested_fixes"] == []
