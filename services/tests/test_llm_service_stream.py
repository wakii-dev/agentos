"""LLMService.complete_stream() — streaming twin of complete(), no real API calls.

Covers T-1.1 (teams-new-ai-native-redesign · AC-1.1 streaming + AC-1.4 mock):
- text deltas + final event with audit/cost/usage bookkeeping
- tool_use input_json deltas
- retry ONLY before first token; mid-stream failure raises as-is (no retry)
- mock mode: deterministic chunked stream, NO API call, mock=True on final
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.runtime.ai import LLMService, LLMUnavailableError, get_invocation_stats
from services.runtime.ai.llm_service import (
    MODEL_STANDARD,
    _LLM_INVOCATION_COUNT,
    _breaker_lock,
    _breakers,
    _metrics_lock,
)
from services.runtime.ai.llm_streaming import MOCK_CHUNK_CHARS, MOCK_MODEL_ID


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch):
    """Reset breaker/metric globals; force real-path default (no ambient LLM_MOCK)."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    with _breaker_lock:
        _breakers.clear()
    with _metrics_lock:
        _LLM_INVOCATION_COUNT.clear()
    yield


def _make_api_error(status_code: int):
    exc = Exception(f"HTTP {status_code}")
    exc.status_code = status_code
    return exc


def _final_message(text: str = "Hello world"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=8,
        ),
        stop_reason="end_turn",
    )


class _FakeStreamCM:
    """Stands in for the SDK MessageStreamManager/MessageStream pair."""

    def __init__(self, events, final):
        self._events = events
        self._final = final

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._events)

    def get_final_message(self):
        return self._final


class _ExplodingStreamCM(_FakeStreamCM):
    """Yields one text delta, then fails mid-stream."""

    def __iter__(self):
        def gen():
            yield SimpleNamespace(type="text", text="Hi")
            raise _make_api_error(500)

        return gen()


def _service(monkeypatch, stream_fn):
    fake_client = MagicMock()
    fake_client.messages.stream = stream_fn
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)
    return svc


# ── Real path: text deltas + final ──────────────────────────────────────────


def test_stream_yields_text_deltas_then_final(monkeypatch):
    captured: dict = {}

    def fake_stream(**kwargs):
        captured.update(kwargs)
        events = [
            SimpleNamespace(type="text", text="Hel"),
            SimpleNamespace(type="text", text="lo "),
            SimpleNamespace(type="text", text="world"),
        ]
        return _FakeStreamCM(events, _final_message("Hello world"))

    svc = _service(monkeypatch, fake_stream)
    events = list(svc.complete_stream(
        feature="chat", system_prompt="sys", user_prompt="hi", mock=False,
    ))

    assert [e["text"] for e in events[:-1]] == ["Hel", "lo ", "world"]
    assert all(e["type"] == "text" for e in events[:-1])

    final = events[-1]
    assert final["type"] == "final"
    assert final["mock"] is False
    assert final["model"] == MODEL_STANDARD  # feature 'chat' routes standard tier
    assert final["text"] == "Hello world"
    assert final["stop_reason"] == "end_turn"
    assert final["usage"]["input_tokens"] == 10
    assert final["usage"]["output_tokens"] == 5
    assert final["cost_usd"] > 0  # cost computed from get_final_message usage

    # Same bookkeeping as complete(): ok metric bumped at the single door.
    assert get_invocation_stats()[("chat", MODEL_STANDARD, "ok")] == 1

    # cache_control placement mirrors complete(): system block cached, user msg not.
    assert captured["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert captured["messages"][-1] == {"role": "user", "content": "hi"}


def test_stream_history_prepended_and_tools_cached(monkeypatch):
    captured: dict = {}

    def fake_stream(**kwargs):
        captured.update(kwargs)
        return _FakeStreamCM([], _final_message(""))

    svc = _service(monkeypatch, fake_stream)
    history = [{"role": "user", "content": "before"}, {"role": "assistant", "content": "ok"}]
    tools = [
        {"name": "a", "input_schema": {"type": "object"}},
        {"name": "b", "input_schema": {"type": "object"}},
    ]
    list(svc.complete_stream(
        feature="chat", system_prompt="sys", user_prompt="now",
        history=history, tools=tools, mock=False,
    ))

    assert captured["messages"][:2] == history
    assert captured["messages"][-1] == {"role": "user", "content": "now"}
    # Only the LAST tool carries the cache breakpoint (one breakpoint, all tools cached).
    assert "cache_control" not in captured["tools"][0]
    assert captured["tools"][-1]["cache_control"] == {"type": "ephemeral"}


# ── Real path: tool_use input_json deltas ────────────────────────────────────


def test_stream_tool_use_yields_input_json_deltas(monkeypatch):
    events_in = [
        SimpleNamespace(
            type="content_block_start",
            content_block=SimpleNamespace(type="tool_use", name="list_workers", id="tu_1"),
        ),
        SimpleNamespace(type="input_json", partial_json='{"query"', snapshot=None),
        SimpleNamespace(type="input_json", partial_json=': "x"}', snapshot={"query": "x"}),
        SimpleNamespace(type="text", text="done"),
    ]
    svc = _service(monkeypatch, lambda **kw: _FakeStreamCM(events_in, _final_message("done")))

    out = list(svc.complete_stream(
        feature="chat", system_prompt="s", user_prompt="u",
        tools=[{"name": "list_workers", "input_schema": {"type": "object"}}], mock=False,
    ))

    assert out[0] == {"type": "tool_use", "name": "list_workers", "partial_json": "", "started": True}
    assert out[1] == {"type": "tool_use", "name": "list_workers", "partial_json": '{"query"', "started": False}
    assert out[2] == {"type": "tool_use", "name": "list_workers", "partial_json": ': "x"}', "started": False}
    assert out[3] == {"type": "text", "text": "done"}
    assert out[-1]["type"] == "final"


# ── Retry policy: before first token only ────────────────────────────────────


def test_stream_retries_before_first_token(monkeypatch):
    calls = {"n": 0}

    def fake_stream(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _make_api_error(429)
        return _FakeStreamCM([SimpleNamespace(type="text", text="ok")], _final_message("ok"))

    svc = _service(monkeypatch, fake_stream)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    out = list(svc.complete_stream(
        feature="chat", system_prompt="s", user_prompt="u", mock=False,
    ))

    assert calls["n"] == 2
    assert out[0] == {"type": "text", "text": "ok"}
    assert out[-1]["type"] == "final"


def test_stream_no_retry_after_first_token(monkeypatch):
    calls = {"n": 0}

    def fake_stream(**kwargs):
        calls["n"] += 1
        return _ExplodingStreamCM([], None)

    svc = _service(monkeypatch, fake_stream)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    received = []
    with pytest.raises(Exception) as ei:
        for ev in svc.complete_stream(
            feature="chat", system_prompt="s", user_prompt="u", mock=False,
        ):
            received.append(ev)

    # The delta already reached the caller; the ORIGINAL error surfaces, unretried.
    assert received == [{"type": "text", "text": "Hi"}]
    assert calls["n"] == 1
    assert getattr(ei.value, "status_code", None) == 500
    assert not isinstance(ei.value, LLMUnavailableError)
    assert get_invocation_stats()[("chat", MODEL_STANDARD, "error")] == 1


def test_stream_non_retryable_raises_unavailable(monkeypatch):
    calls = {"n": 0}

    def fake_stream(**kwargs):
        calls["n"] += 1
        raise _make_api_error(403)  # non-retryable

    svc = _service(monkeypatch, fake_stream)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    with pytest.raises(LLMUnavailableError):
        list(svc.complete_stream(
            feature="chat", system_prompt="s", user_prompt="u", mock=False,
        ))
    assert calls["n"] == 1


def test_stream_retryable_exhaustion_raises_unavailable(monkeypatch):
    calls = {"n": 0}

    def fake_stream(**kwargs):
        calls["n"] += 1
        raise _make_api_error(503)

    svc = _service(monkeypatch, fake_stream)
    monkeypatch.setattr(time, "sleep", lambda _: None)

    with pytest.raises(LLMUnavailableError):
        list(svc.complete_stream(
            feature="chat", system_prompt="s", user_prompt="u", mock=False,
        ))
    assert calls["n"] == 3  # _MAX_RETRIES — all before any token


# ── Mock mode (AC-1.4): deterministic, no API call ───────────────────────────


def _never_call_client():
    raise AssertionError("mock mode must NOT construct an API client")


def test_mock_stream_is_deterministic_and_offline(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", _never_call_client)

    mock_text = "Hello! This is a deterministic mock reply for streaming tests."

    def run():
        return list(svc.complete_stream(
            feature="chat", system_prompt="s", user_prompt="u",
            mock=True, mock_text=mock_text,
        ))

    first, second = run(), run()

    texts = [e["text"] for e in first[:-1]]
    assert all(e["type"] == "text" for e in first[:-1])
    assert "".join(texts) == mock_text
    assert len(texts) > 1  # actually chunked, not one blob
    assert all(len(t) <= MOCK_CHUNK_CHARS for t in texts)

    final = first[-1]
    assert final["type"] == "final"
    assert final["mock"] is True
    assert final["model"] == MOCK_MODEL_ID
    assert final["cost_usd"] == 0.0
    assert final["message"] is None
    assert final["text"] == mock_text

    # Deterministic: identical chunking + identical final payload (minus latency).
    assert [e["text"] for e in second[:-1]] == texts

    def _strip_latency(f: dict) -> dict:
        return {k: v for k, v in f.items() if k != "latency_ms"}

    assert _strip_latency(second[-1]) == _strip_latency(final)


def test_mock_mode_via_env_flag(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", _never_call_client)

    out = list(svc.complete_stream(
        feature="chat", system_prompt="s", user_prompt="u", mock_text="abc",
    ))
    assert [e["text"] for e in out[:-1]] == ["abc"]
    assert out[-1]["mock"] is True


def test_mock_text_fallback_when_caller_omits_it(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", _never_call_client)

    out = list(svc.complete_stream(
        feature="chat", system_prompt="s", user_prompt="u", mock=True,
    ))
    final = out[-1]
    assert final["mock"] is True
    assert final["text"]  # deterministic non-empty fallback
    assert "".join(e["text"] for e in out[:-1]) == final["text"]
