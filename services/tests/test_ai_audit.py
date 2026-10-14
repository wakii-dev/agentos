"""Tests for AI audit persistence + OTel span attributes (D0.3)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from services.runtime.ai import LLMService, LLMUnavailableError
from services.runtime.ai.llm_service import (
    _breakers, _LLM_INVOCATION_COUNT, _metrics_lock, _breaker_lock,
)


@pytest.fixture(autouse=True)
def _reset_state():
    with _breaker_lock:
        _breakers.clear()
    with _metrics_lock:
        _LLM_INVOCATION_COUNT.clear()
    yield


@pytest.fixture
def store(pg_store):
    """Real PgStore (ai_invocations table) on an isolated cluster-PG database.

    Stage 2 of the PG-only harness: ai_invocations persistence + dict-row reads now
    run against real PostgreSQL (was the SQLite TestStore), so JSONB/CHECK/`%s`
    behaviour is exercised faithfully."""
    return pg_store


def _fake_response(text: str = "hello"):
    return SimpleNamespace(
        content=[SimpleNamespace(text=text)],
        model="claude-haiku-4-5-20251001",
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=2,
            cache_creation_input_tokens=8,
        ),
    )


def _make_svc(monkeypatch):
    svc = LLMService(api_key="test-key")
    fake_client = MagicMock()
    fake_client.messages.create = lambda **kw: _fake_response()
    monkeypatch.setattr(svc, "_client", lambda: fake_client)
    monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")
    return svc


def _get_ai_rows(store):
    with store._conn() as c:
        cur = store._exec(c, "SELECT * FROM ai_invocations")
        return cur.fetchall()


class TestAuditPersistence:
    def test_success_creates_row(self, monkeypatch, store):
        monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: store)

        svc = _make_svc(monkeypatch)
        svc.complete(
            feature="explain", system_prompt="sys", user_prompt="hi",
            metadata={
                "tenant_id": "t1", "domain": "finance", "dataset_kind": "synthetic",
                "provider": "anthropic", "run_id": "run-1", "step_id": "step-1",
                "agent_id": "agent-1", "preflight_input_tokens": 12, "max_input_tokens": 100,
            },
        )

        rows = _get_ai_rows(store)
        assert len(rows) == 1
        row = dict(rows[0])
        assert row["feature"] == "explain"
        assert row["model"] == "claude-haiku-4-5-20251001"
        assert row["status"] == "success"
        assert row["tenant_id"] == "t1"
        assert row["input_tokens"] == 10
        assert row["output_tokens"] == 5
        assert float(row["cost_usd"]) > 0
        assert row["provider"] == "anthropic"
        assert row["run_id"] == "run-1"
        assert row["step_id"] == "step-1"
        assert row["agent_id"] == "agent-1"
        assert row["preflight_input_tokens"] == 12
        assert row["max_input_tokens"] == 100

    def test_failure_creates_row(self, monkeypatch, store):
        monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: store)

        svc = LLMService(api_key="test-key")
        fake_client = MagicMock()
        exc = Exception("HTTP 403")
        exc.status_code = 403
        fake_client.messages.create = MagicMock(side_effect=exc)
        monkeypatch.setattr(svc, "_client", lambda: fake_client)
        monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")

        with pytest.raises(LLMUnavailableError):
            svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")

        rows = _get_ai_rows(store)
        assert len(rows) == 1
        row = dict(rows[0])
        assert row["status"] == "failure"
        assert row["error_code"] == "403"

    def test_tenant_fallback_to_synthetic(self, monkeypatch, store):
        monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: store)

        svc = _make_svc(monkeypatch)
        svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")

        rows = _get_ai_rows(store)
        row = dict(rows[0])
        assert row["tenant_id"] == "synthetic"

    def test_audit_failure_does_not_crash_llm(self, monkeypatch):
        """If DB is down, LLM call still returns successfully."""
        monkeypatch.setattr(
            "services.runtime.store.Store",
            MagicMock(side_effect=RuntimeError("DB down")),
        )

        svc = _make_svc(monkeypatch)
        resp = svc.complete(
            feature="explain", system_prompt="sys", user_prompt="hi",
            metadata={"dataset_kind": "synthetic"},
        )
        assert resp.text == "hello"


class TestOTelAttributes:
    def test_span_attributes_set_on_success(self, monkeypatch, store):
        monkeypatch.setattr("services.runtime.store.Store", lambda *a, **kw: store)

        mock_span = MagicMock()
        mock_span.is_recording.return_value = True

        svc = _make_svc(monkeypatch)
        with patch("services.runtime.ai.audit.trace.get_current_span", return_value=mock_span):
            svc.complete(
                feature="explain", system_prompt="sys", user_prompt="hi",
                metadata={"dataset_kind": "synthetic"},
            )

        mock_span.set_attributes.assert_called_once()
        attrs = mock_span.set_attributes.call_args[0][0]
        assert attrs["gen_ai.system"] == "anthropic"
        assert attrs["gen_ai.operation.name"] == "chat"
        assert attrs["gen_ai.request.model"] == "claude-haiku-4-5-20251001"
        assert attrs["gen_ai.response.model"] == "claude-haiku-4-5-20251001"
        assert attrs["gen_ai.usage.input_tokens"] == 10
        assert attrs["gen_ai.usage.output_tokens"] == 5
