"""Unit tests for LLMService — no real API calls."""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.runtime.ai import LLMService, LLMUnavailableError, BreakerOpenError, get_invocation_stats
from services.runtime.ai.llm_service import (
    _resolve_model,
    _breakers,
    _LLM_INVOCATION_COUNT,
    _metrics_lock,
    _breaker_lock,
    MODEL_LIGHT,
    MODEL_STANDARD,
    MODEL_HEAVY,
)


@pytest.fixture(autouse=True)
def _reset_state():
    """Reset global state between tests."""
    with _breaker_lock:
        _breakers.clear()
    with _metrics_lock:
        _LLM_INVOCATION_COUNT.clear()
    yield


def _fake_response(text: str = "hello"):
    return SimpleNamespace(
        content=[SimpleNamespace(text=text)],
        model="claude-haiku-4-5-20251001",
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=8,
        ),
    )


def _make_api_error(status_code: int):
    """Create an exception with status_code attribute mimicking anthropic SDK errors."""
    exc = Exception(f"HTTP {status_code}")
    exc.status_code = status_code
    return exc


# ── Test model routing ──────────────────────────────────────────────────────


def test_routing_explain_uses_haiku():
    assert _resolve_model("explain", "auto") == MODEL_LIGHT


def test_routing_summary_uses_haiku():
    assert _resolve_model("summary", "auto") == MODEL_LIGHT


def test_routing_draft_workflow_uses_sonnet():
    assert _resolve_model("draft_workflow", "auto") == MODEL_STANDARD


def test_routing_explicit_heavy_uses_opus():
    assert _resolve_model("anything", "heavy") == MODEL_HEAVY


def test_routing_unknown_feature_defaults_standard():
    assert _resolve_model("unknown_feature", "auto") == MODEL_STANDARD


# ── Test retry with 429 ────────────────────────────────────────────────────


def test_retry_429_succeeds_on_second_attempt(monkeypatch):
    call_count = {"n": 0}

    def fake_create(**kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise _make_api_error(429)
        return _fake_response("retry success")

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    resp = svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")

    assert resp.text == "retry success"
    assert call_count["n"] == 2


# ── Test fallback chain (5xx 3 times → LLMUnavailableError) ─────────────────


def test_3_failures_raises_unavailable(monkeypatch):
    def fake_create(**kwargs):
        raise _make_api_error(500)

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(time, "sleep", lambda _: None)
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    with pytest.raises(LLMUnavailableError):
        svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")


# ── Test cache breakpoint ───────────────────────────────────────────────────


def test_cache_control_on_static_blocks_only(monkeypatch):
    captured_kwargs = {}

    def fake_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _fake_response("cached")

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    svc.complete(
        feature="explain",
        system_prompt="You are helpful.",
        user_prompt="What is 2+2?",
        cache_static=True,
    )

    # System prompt should have cache_control
    system = captured_kwargs["system"]
    assert isinstance(system, list)
    assert system[0]["cache_control"] == {"type": "ephemeral"}

    # User message should NOT have cache_control
    messages = captured_kwargs["messages"]
    user_msg = messages[0]
    assert "cache_control" not in user_msg


def test_no_cache_when_disabled(monkeypatch):
    captured_kwargs = {}

    def fake_create(**kwargs):
        captured_kwargs.update(kwargs)
        return _fake_response("no cache")

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    svc.complete(
        feature="explain",
        system_prompt="sys",
        user_prompt="hi",
        cache_static=False,
    )

    # System should be plain string when cache disabled
    assert captured_kwargs["system"] == "sys"


# ── Test circuit breaker ────────────────────────────────────────────────────


def test_circuit_breaker_opens_after_5_failures(monkeypatch):
    def fake_create(**kwargs):
        raise _make_api_error(500)

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(time, "sleep", lambda _: None)
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    # Trigger 5 failures to open breaker
    for _ in range(5):
        with pytest.raises(LLMUnavailableError):
            svc.complete(
                feature="explain",
                system_prompt="sys",
                user_prompt="hi",
                metadata={"tenant_id": "t1"},
            )

    # 6th call should raise BreakerOpenError immediately
    with pytest.raises(BreakerOpenError):
        svc.complete(
            feature="explain",
            system_prompt="sys",
            user_prompt="hi",
            metadata={"tenant_id": "t1"},
        )


# ── Test metrics ────────────────────────────────────────────────────────────


def test_metrics_increment_on_success(monkeypatch):
    def fake_create(**kwargs):
        return _fake_response("ok")

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")

    stats = get_invocation_stats()
    assert stats[("explain", MODEL_LIGHT, "ok")] == 1


def test_metrics_increment_on_error(monkeypatch):
    def fake_create(**kwargs):
        raise _make_api_error(403)  # non-retryable

    fake_client = MagicMock()
    fake_client.messages.create = fake_create

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)

    with pytest.raises(LLMUnavailableError):
        svc.complete(feature="explain", system_prompt="sys", user_prompt="hi")

    stats = get_invocation_stats()
    assert stats[("explain", MODEL_LIGHT, "error")] == 1


def test_complete_sets_cost_usd_on_response(monkeypatch):
    """Cost is computed at the single door (LLMService.complete), so EVERY caller —
    text or tool, gateway or specialized — gets a cost figure with no migration."""
    fake_client = MagicMock()
    fake_client.messages.create = lambda **kw: _fake_response()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    s = LLMService(api_key="test-key")
    monkeypatch.setattr(s, "_client", lambda: fake_client)
    resp = s.complete(feature="explain", system_prompt="s", user_prompt="hi")
    # haiku: in 1/M, out 5/M, cache_write 1.25/M → 10*1 + 5*5 + 8*1.25 = 45 / 1e6
    assert resp.cost_usd == round(45 / 1_000_000, 6)
    assert resp.usage["input_tokens"] == 10


def test_complete_with_tool_propagates_cost_usd(monkeypatch):
    """complete_with_tool wraps complete() in a FRESH LLMResponse — it must carry the
    inner cost_usd through, else the 4 forced-tool callers + the gateway lose the
    authoritative figure measured at the single door."""
    def _tool_response(**kw):
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", input={"ok": True})],
            model="claude-haiku-4-5-20251001",
            usage=SimpleNamespace(
                input_tokens=10, output_tokens=5,
                cache_read_input_tokens=0, cache_creation_input_tokens=8,
            ),
        )
    fake_client = MagicMock()
    fake_client.messages.create = _tool_response
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    s = LLMService(api_key="test-key")
    monkeypatch.setattr(s, "_client", lambda: fake_client)
    resp = s.complete_with_tool(
        feature="explain", system_prompt="s", user_prompt="hi",
        tools=[{"name": "submit", "input_schema": {"type": "object"}}],
    )
    assert resp.tool_input == {"ok": True}
    assert resp.cost_usd == round(45 / 1_000_000, 6)   # NOT dropped to 0.0 by the wrap
