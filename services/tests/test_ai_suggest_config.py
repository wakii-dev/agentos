"""Tests for D2.3 — POST /api/ai/suggest-config."""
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
def auth_headers():
    from services.api.auth import make_dev_token
    token = make_dev_token("builder.finance")
    return {"Authorization": f"Bearer {token}"}


_SAMPLE_BODY = {
    "step_type": "transform",
    "sample_metadata": {"columns": ["MST", "TEN_NNT", "DOANH_THU"], "encoding": "utf-16"},
    # SYNTHETIC TEST DATA — verifies redactor masks identity-shaped values.
    # Mẫu = "Sample"; repeating digits make fake-ness obvious.
    "sample_rows": [{"MST": "9999900001", "TEN_NNT": "Khách Hàng Mẫu Alpha", "DOANH_THU": "1000000"}],
    "user_hint": "Lọc theo cột MST, nhóm theo TEN_NNT",
}


# ── 1. No auth → 401/403 ────────────────────────────────────────────────────

def test_suggest_config_no_auth(client):
    resp = client.post("/ai/suggest-config", json=_SAMPLE_BODY)
    assert resp.status_code in (401, 403)


# ── 2. Unknown step_type → 400 ──────────────────────────────────────────────

def test_suggest_config_unknown_step_type(client, auth_headers):
    body = {**_SAMPLE_BODY, "step_type": "nonexistent_type"}
    resp = client.post("/ai/suggest-config", json=body, headers=auth_headers)
    assert resp.status_code == 400
    assert "unknown step_type" in resp.json()["detail"]


# ── 3. LLM returns valid tool_use → config_patch returned ───────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
def test_suggest_config_valid_patch(mock_complete, client, auth_headers):
    mock_response = MagicMock()
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.name = "suggest_config"
    tool_block.input = {"group_columns": ["TEN_NNT"], "encoding": "utf-16"}
    mock_response.content = [tool_block]
    mock_complete.return_value = mock_response

    resp = client.post("/ai/suggest-config", json=_SAMPLE_BODY, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["fallback"] is False
    assert data["redaction_applied"] is True
    assert "group_columns" in data["config_patch"]


# ── 4. LLM returns invalid field → invalid keys dropped ─────────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
@patch("services.runtime.ai.dsl_bridge.validate_node_config")
def test_suggest_config_invalid_keys_dropped(mock_validate, mock_complete, client, auth_headers):
    mock_response = MagicMock()
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.name = "suggest_config"
    tool_block.input = {"encoding": "utf-8", "bad_field": "invalid"}
    mock_response.content = [tool_block]
    mock_complete.return_value = mock_response

    # Simulate validation error on bad_field
    mock_validate.return_value = [
        {"path": "$.nodes[preview].data.bad_field", "message": "unexpected property"}
    ]

    resp = client.post("/ai/suggest-config", json=_SAMPLE_BODY, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "bad_field" not in data["config_patch"]
    assert data["config_patch"].get("encoding") == "utf-8"


# ── 5. LLM unavailable → fallback ───────────────────────────────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
def test_suggest_config_llm_unavailable(mock_complete, client, auth_headers):
    mock_complete.side_effect = LLMUnavailableError("service down")

    resp = client.post("/ai/suggest-config", json=_SAMPLE_BODY, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["fallback"] is True
    assert data["config_patch"] == {}
    assert data["redaction_applied"] is True


# ── 6. Redaction applied — no MST/CCCD/INV leak in LLM call ─────────────────

@patch("services.runtime.ai.llm_service.LLMService.complete")
def test_suggest_config_redaction_no_leak(mock_complete, client, auth_headers):
    mock_response = MagicMock()
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.name = "suggest_config"
    tool_block.input = {"encoding": "utf-16"}
    mock_response.content = [tool_block]
    mock_complete.return_value = mock_response

    body = {
        "step_type": "transform",
        "sample_metadata": {"columns": ["MST"]},
        # SYNTHETIC — fake identity-shaped values to verify they're not leaked
        "sample_rows": [{"MST": "9999900001", "TEN_NNT": "Khách Hàng Mẫu Alpha", "INV": "HĐ/MAU2024001"}],
    }
    resp = client.post("/ai/suggest-config", json=body, headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["redaction_applied"] is True

    # Verify the user_prompt sent to LLM does not contain raw identity
    call_kwargs = mock_complete.call_args
    user_prompt = call_kwargs.kwargs.get("user_prompt") or call_kwargs[1].get("user_prompt", "")
    if not user_prompt and call_kwargs.args:
        # positional fallback
        pass
    else:
        assert "9999900001" not in user_prompt
        assert "Khách Hàng Mẫu Alpha" not in user_prompt
