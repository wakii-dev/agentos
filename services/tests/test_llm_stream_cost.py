"""Streamed LLM calls must record token usage AND cost (TD-0286).

Evidence that motivated these tests: ``ai_invocations`` held 1 443 ``kb_answer``
rows (the streamed T2 answer path) with 4 492 948 input tokens and
``sum(cost_usd) = 0``, while the blocking ``kb_rewrite`` / ``kb_derive`` features
recorded real money. The stream's audit call omitted ``cost_usd``.

Covered here:
- the audit row for a streamed call carries the SAME cost the final event reports;
- usage survives ``Optional[int]`` cache counters (``None`` must not reach the
  cost arithmetic) and a final message with no usage at all (fallback to the
  cumulative ``message_start`` / ``message_delta`` counts);
- the ``openai_compat`` provider streams through its own wire path with
  ``stream_options.include_usage`` so ollama / vLLM calls are costed too.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from services.runtime.ai import LLMService
from services.runtime.ai import llm_openai_compat_stream as oai_stream
from services.runtime.ai.llm_cost import estimate_cost_usd
from services.runtime.ai.llm_service import (
    MODEL_STANDARD,
    _LLM_INVOCATION_COUNT,
    _breaker_lock,
    _breakers,
    _metrics_lock,
)
from services.runtime.ai.llm_stream_usage import (
    merge_delta_usage,
    normalise_usage,
    usage_from_openai,
)


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)
    with _breaker_lock:
        _breakers.clear()
    with _metrics_lock:
        _LLM_INVOCATION_COUNT.clear()
    yield


@pytest.fixture()
def audit_rows(monkeypatch):
    """Capture every ``ai_invocations`` write (the DB writer is the boundary)."""
    rows: list[dict] = []
    import services.runtime.ai.audit as audit_mod

    monkeypatch.setattr(audit_mod, "record_ai_invocation",
                        lambda **kw: rows.append(kw))
    return rows


class _FakeStreamCM:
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


def _usage(**kw):
    base = {"input_tokens": 0, "output_tokens": 0,
            "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    base.update(kw)
    return SimpleNamespace(**base)


def _service(monkeypatch, stream_fn):
    fake_client = MagicMock()
    fake_client.messages.stream = stream_fn
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: fake_client)
    return svc


# ── The TD-0286 regression: cost reaches ai_invocations ─────────────────────


def test_stream_audit_row_carries_cost_usd(monkeypatch, audit_rows):
    final_msg = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="xin chào")],
        usage=_usage(input_tokens=1200, output_tokens=300, cache_read_input_tokens=400),
        stop_reason="end_turn",
    )
    svc = _service(monkeypatch, lambda **kw: _FakeStreamCM(
        [SimpleNamespace(type="text", text="xin chào")], final_msg))

    events = list(svc.complete_stream(
        feature="kb_answer", system_prompt="s", user_prompt="u", mock=False))
    final = events[-1]

    expected = estimate_cost_usd(MODEL_STANDARD, {
        "input_tokens": 1200, "output_tokens": 300,
        "cache_read": 400, "cache_creation": 0})
    assert expected > 0
    assert final["cost_usd"] == expected

    assert len(audit_rows) == 1
    row = audit_rows[0]
    assert row["status"] == "success"
    # The bug: this was 0.0 (kwarg omitted) while tokens were recorded.
    assert row["cost_usd"] == expected
    assert row["input_tokens"] == 1200
    assert row["output_tokens"] == 300
    assert row["cache_read_tokens"] == 400


def test_stream_usage_with_null_cache_counters_still_costs(monkeypatch, audit_rows):
    """``cache_read_input_tokens`` is ``Optional[int]`` — ``None`` must become 0."""
    final_msg = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="ok")],
        usage=SimpleNamespace(input_tokens=100, output_tokens=20,
                              cache_read_input_tokens=None,
                              cache_creation_input_tokens=None),
        stop_reason="end_turn",
    )
    svc = _service(monkeypatch, lambda **kw: _FakeStreamCM([], final_msg))

    final = list(svc.complete_stream(
        feature="kb_answer", system_prompt="s", user_prompt="u", mock=False))[-1]

    assert final["usage"] == {"input_tokens": 100, "output_tokens": 20,
                              "cache_read": 0, "cache_creation": 0}
    assert final["cost_usd"] > 0
    assert audit_rows[0]["cost_usd"] == final["cost_usd"]


def test_stream_usage_falls_back_to_message_delta_events(monkeypatch, audit_rows):
    """No usage on the final message → use the cumulative streamed counts."""
    events = [
        SimpleNamespace(type="message_start",
                        message=SimpleNamespace(usage=_usage(input_tokens=900,
                                                             output_tokens=1))),
        SimpleNamespace(type="text", text="a"),
        # Cumulative totals (overwrite, not add) per the SDK accumulator.
        SimpleNamespace(type="message_delta", usage=SimpleNamespace(
            output_tokens=40, input_tokens=None,
            cache_read_input_tokens=None, cache_creation_input_tokens=None)),
    ]
    final_msg = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="a")],
        usage=None, stop_reason="end_turn")
    svc = _service(monkeypatch, lambda **kw: _FakeStreamCM(events, final_msg))

    final = list(svc.complete_stream(
        feature="kb_answer", system_prompt="s", user_prompt="u", mock=False))[-1]

    assert final["usage"]["input_tokens"] == 900   # survived the delta (None)
    assert final["usage"]["output_tokens"] == 40   # overwritten, not summed
    assert final["cost_usd"] > 0
    assert audit_rows[0]["cost_usd"] == final["cost_usd"]


def test_failed_stream_audits_zero_cost(monkeypatch, audit_rows):
    """A failure row must still be written, with no cost (no tokens billed)."""
    def boom(**kw):
        exc = Exception("HTTP 403")
        exc.status_code = 403  # non-retryable
        raise exc

    svc = _service(monkeypatch, boom)
    with pytest.raises(Exception):
        list(svc.complete_stream(feature="kb_answer", system_prompt="s",
                                 user_prompt="u", mock=False))

    assert audit_rows[-1]["status"] == "failure"
    assert audit_rows[-1]["cost_usd"] == 0.0


# ── Usage normalisation helpers ─────────────────────────────────────────────


def test_normalise_usage_handles_missing_object():
    assert normalise_usage(None) == {"input_tokens": 0, "output_tokens": 0,
                                     "cache_read": 0, "cache_creation": 0}


def test_merge_delta_usage_overwrites_and_preserves():
    acc = {"input_tokens": 50, "output_tokens": 1,
           "cache_read": 7, "cache_creation": 3}
    merge_delta_usage(acc, SimpleNamespace(
        output_tokens=99, input_tokens=None,
        cache_read_input_tokens=None, cache_creation_input_tokens=None))
    assert acc == {"input_tokens": 50, "output_tokens": 99,
                   "cache_read": 7, "cache_creation": 3}


def test_usage_from_openai_maps_cached_prompt_tokens():
    usage = usage_from_openai({"prompt_tokens": 1000, "completion_tokens": 120,
                               "prompt_tokens_details": {"cached_tokens": 400}})
    # prompt_tokens INCLUDES cached ones on this wire shape → do not bill twice.
    assert usage == {"input_tokens": 600, "output_tokens": 120,
                     "cache_read": 400, "cache_creation": 0}


def test_usage_from_openai_tolerates_junk():
    assert usage_from_openai(None)["input_tokens"] == 0
    assert usage_from_openai({"prompt_tokens": "x"})["input_tokens"] == 0


# ── openai_compat streaming (ollama / vLLM) ─────────────────────────────────


class _FakeSSEResponse:
    status_code = 200

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):  # pragma: no cover - only used on an error status
        return b""

    def raise_for_status(self):
        return None

    def iter_lines(self):
        return iter(self._lines)


def _fake_httpx_client(lines, captured):
    class _Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, json=None, headers=None):
            captured.update({"method": method, "url": url,
                             "payload": json, "headers": headers})
            return _FakeSSEResponse(lines)

    return _Client


def _sse(obj):
    return f"data: {json.dumps(obj)}"


def test_openai_compat_stream_requests_usage_and_costs_it(monkeypatch, audit_rows):
    captured: dict = {}
    lines = [
        _sse({"choices": [{"delta": {"content": "Chào "}}]}),
        "",  # keep-alive
        _sse({"choices": [{"delta": {"content": "bạn"}, "finish_reason": "stop"}]}),
        _sse({"choices": [], "usage": {"prompt_tokens": 700,
                                       "completion_tokens": 90}}),
        "data: [DONE]",
    ]
    monkeypatch.setattr(oai_stream.httpx, "Client",
                        _fake_httpx_client(lines, captured))
    monkeypatch.setattr(
        "services.runtime.ai.llm_service.get_llm_tier_config",
        lambda tier: {"provider": "openai_compat", "model": "qwen3:30b",
                      "base_url": "http://ollama.test/v1", "api_key": "",
                      "image_mode": "auto"},
    )
    svc = LLMService(api_key="unused")

    events = list(svc.complete_stream(
        feature="kb_answer", system_prompt="s", user_prompt="u", mock=False))

    assert [e["text"] for e in events[:-1]] == ["Chào ", "bạn"]
    # Without stream_options.include_usage a streamed response carries NO usage.
    assert captured["payload"]["stream_options"] == {"include_usage": True}
    assert captured["payload"]["stream"] is True
    assert captured["url"] == "http://ollama.test/v1/chat/completions"

    final = events[-1]
    assert final["model"] == "qwen3:30b"
    assert final["text"] == "Chào bạn"
    # Normalised to the ANTHROPIC vocabulary every caller branches on: this module
    # promises a provider-agnostic envelope, and the anthropic path yields
    # `end_turn`/`tool_use`/`max_tokens`. Leaking the raw OpenAI `finish_reason`
    # here is what made `_agentic_turn`'s `stop_reason != "tool_use"` test always
    # true on this provider, so no streamed tool call ever ran — see
    # test_llm_openai_compat_tool_stream.py.
    assert final["stop_reason"] == "end_turn"
    assert final["usage"]["input_tokens"] == 700
    assert final["usage"]["output_tokens"] == 90
    # Self-hosted (ADR-0057 / TD-0291): tokens are recorded, but carry no price.
    assert final["cost_usd"] == 0.0
    assert audit_rows[0]["cost_usd"] == 0.0
    assert audit_rows[0]["input_tokens"] == 700


def test_openai_compat_stream_emits_tool_use_deltas(monkeypatch):
    captured: dict = {}
    lines = [
        _sse({"choices": [{"delta": {"tool_calls": [
            {"function": {"name": "search", "arguments": '{"q"'}}]}}]}),
        _sse({"choices": [{"delta": {"tool_calls": [
            {"function": {"arguments": ': "x"}'}}]}}]}),
        _sse({"choices": [], "usage": {"prompt_tokens": 10,
                                       "completion_tokens": 2}}),
    ]
    monkeypatch.setattr(oai_stream.httpx, "Client",
                        _fake_httpx_client(lines, captured))

    out = list(oai_stream.stream_openai_compat(
        base_url="http://ollama.test/v1", model="m",
        system_prompt="s", user_prompt="u",
        tools=[{"name": "search", "input_schema": {"type": "object"}}]))

    assert out[0] == {"type": "tool_use", "name": "search",
                      "partial_json": "", "started": True}
    assert out[1] == {"type": "tool_use", "name": "search",
                      "partial_json": '{"q"', "started": False}
    assert out[2] == {"type": "tool_use", "name": "search",
                      "partial_json": ': "x"}', "started": False}
    assert out[-1]["type"] == oai_stream.END_EVENT
    assert out[-1]["usage"]["input_tokens"] == 10
    assert captured["payload"]["tools"][0]["function"]["name"] == "search"


def test_openai_compat_stream_skips_malformed_frames(monkeypatch):
    lines = ["data: {not json", _sse({"choices": [{"delta": {"content": "ok"}}]})]
    monkeypatch.setattr(oai_stream.httpx, "Client", _fake_httpx_client(lines, {}))

    out = list(oai_stream.stream_openai_compat(
        base_url="http://ollama.test/v1", model="m",
        system_prompt="s", user_prompt="u"))

    assert out[0] == {"type": "text", "text": "ok"}
    assert out[-1]["type"] == oai_stream.END_EVENT


def test_openai_compat_stream_requires_base_url():
    with pytest.raises(ValueError):
        list(oai_stream.stream_openai_compat(
            base_url="", model="m", system_prompt="s", user_prompt="u"))


def test_openai_compat_stream_http_error_is_retryable_shape(monkeypatch):
    """A non-2xx must raise httpx.HTTPStatusError so the gateway can classify it."""
    class _ErrResponse(_FakeSSEResponse):
        status_code = 503

        def raise_for_status(self):
            raise httpx.HTTPStatusError(
                "503", request=httpx.Request("POST", "http://ollama.test/v1"),
                response=httpx.Response(503))

    class _Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, *a, **kw):
            return _ErrResponse([])

    monkeypatch.setattr(oai_stream.httpx, "Client", _Client)
    with pytest.raises(httpx.HTTPStatusError) as ei:
        list(oai_stream.stream_openai_compat(
            base_url="http://ollama.test/v1", model="m",
            system_prompt="s", user_prompt="u"))
    assert ei.value.response.status_code == 503
