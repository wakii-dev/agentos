"""#2306 (ADR-0084): an anthropic tier declared ``LLM_TOOL_CHOICE_<TIER>=auto`` (a model that
answers forced tool use with HTTP 400, e.g. claude-opus-5-5) is sent ``tool_choice: auto``
instead of a forced tool; a reply without the tool goes through the shared recovery and a
terminal miss fails loud. A ``forced`` tier (the default — CI's Sonnet) is sent the same
request as before. Each test is red when its piece is reverted. No network: the SDK client
is a stub that records the request kwargs.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.api.config_llm import LLMTierNotConfiguredError, get_llm_tier_config
from services.runtime.ai.llm_cost import estimate_cost_usd
from services.runtime.ai.llm_errors import StructuredOutputMissingError
from services.runtime.ai.llm_service import LLMService, _breaker_lock, _breakers

OPUS55 = "claude-opus-5-5"
TOOL = {"name": "submit", "input_schema": {"type": "object"}}
FORCED = {"type": "tool", "name": "submit"}


def _usage() -> SimpleNamespace:
    return SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0)


def _msg(*blocks: SimpleNamespace, stop: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(content=list(blocks), model=OPUS55, usage=_usage(), stop_reason=stop)


def _thinking() -> SimpleNamespace:
    return SimpleNamespace(type="thinking", thinking="", signature="sig")


def _text(t: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=t)


def _tool_use(data: dict) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name="submit", input=data)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.setenv("LLM_MODEL_STANDARD", OPUS55)
    monkeypatch.delenv("LLM_TOOL_CHOICE_STANDARD", raising=False)
    with _breaker_lock:
        _breakers.clear()
    yield
    with _breaker_lock:
        _breakers.clear()


def _service(monkeypatch, *replies: SimpleNamespace) -> tuple[LLMService, list[dict]]:
    sent: list[dict] = []
    queue = list(replies)

    def _create(**kw):
        sent.append(kw)
        return queue.pop(0)

    client = SimpleNamespace(messages=SimpleNamespace(create=_create))
    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client", lambda: client)
    monkeypatch.setattr(svc, "_audit", lambda **kw: None)
    return svc, sent


def _call(svc: LLMService):
    return svc.complete_with_tool(feature="explain", system_prompt="sys", user_prompt="hi",
                                  tools=[TOOL], tool_choice=FORCED, model_tier="standard",
                                  cache_static=False)


# ── config: a declared capability, fail-loud on anything else ───────────────────

def test_tool_choice_capability_is_config(monkeypatch):
    assert get_llm_tier_config("standard")["tool_choice"] == "forced"
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    assert get_llm_tier_config("standard")["tool_choice"] == "auto"
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "sometimes")
    with pytest.raises(ValueError):
        get_llm_tier_config("standard")
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    with pytest.raises(ValueError):  # a dead knob on a non-anthropic tier
        get_llm_tier_config("standard")


def test_explicit_faq_tier_reads_the_capability(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_FAQ", "anthropic")
    monkeypatch.setenv("LLM_MODEL_FAQ", OPUS55)
    monkeypatch.setenv("LLM_TOOL_CHOICE_FAQ", "auto")
    assert get_llm_tier_config("faq")["tool_choice"] == "auto"
    monkeypatch.setenv("LLM_TOOL_CHOICE_FAQ", "nope")
    with pytest.raises(LLMTierNotConfiguredError):
        get_llm_tier_config("faq")


# ── request shape ───────────────────────────────────────────────────────────────

def test_forced_tier_request_is_unchanged(monkeypatch):
    svc, sent = _service(monkeypatch, _msg(_tool_use({"ok": 1})))
    assert _call(svc).tool_input == {"ok": 1}
    (kw,) = sent
    assert kw == {"model": OPUS55, "max_tokens": 4096, "system": "sys",
                  "messages": [{"role": "user", "content": "hi"}], "tools": [TOOL],
                  "tool_choice": FORCED}


def test_auto_tier_sends_no_forced_tool_choice(monkeypatch):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_thinking(), _tool_use({"ok": 1})))
    assert _call(svc).tool_input == {"ok": 1}
    (kw,) = sent
    assert kw["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert kw["system"].startswith("sys") and "`submit`" in kw["system"]
    assert kw["tools"] == [TOOL]  # no strict: the FAQ schema's array bounds would 400
    assert "temperature" not in kw


def test_auto_tier_tool_call_is_counted(monkeypatch):
    from services.runtime.ai import llm_structured_fallback as fb

    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    seen: list[tuple] = []
    monkeypatch.setattr(fb, "_record", lambda *a: seen.append(a))
    svc, _ = _service(monkeypatch, _msg(_tool_use({"ok": 1})))
    _call(svc)
    assert seen == [("explain", "tool", "ok")]


def test_text_after_a_thinking_block_is_read(monkeypatch):
    svc, _ = _service(monkeypatch, _msg(_thinking(), _text("xin chào")))
    resp = svc.complete(feature="explain", system_prompt="s", user_prompt="u",
                        model_tier="standard", cache_static=False)
    assert resp.text == "xin chào"


# ── a reply without the tool on an auto tier ────────────────────────────────────

def test_auto_tier_recovers_with_a_retry_that_keeps_the_callers_sampling(monkeypatch):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_thinking(), _text("Tôi sẽ trả lời sau.")),
                         _msg(_text('{"ok": 2}')))
    assert _call(svc).tool_input == {"ok": 2}
    assert len(sent) == 2
    retry = sent[1]
    assert "tools" not in retry and "tool_choice" not in retry
    assert "temperature" not in retry  # Opus 5.5 answers temperature with a 400


def test_auto_tier_terminal_miss_fails_loud(monkeypatch):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_text("không")), _msg(_text("vẫn không")))
    with pytest.raises(StructuredOutputMissingError):
        _call(svc)
    assert len(sent) == 2


def test_auto_tier_empty_tool_input_is_not_a_result(monkeypatch):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_tool_use({})), _msg(_text("không")))
    with pytest.raises(StructuredOutputMissingError):
        _call(svc)
    assert len(sent) == 2


def test_auto_tier_failed_retry_fails_loud(monkeypatch):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_text("không")))
    real = svc._invoke_anthropic
    calls = {"n": 0}

    def _second_call_400(**kw):
        calls["n"] += 1
        if calls["n"] == 2:
            exc = Exception("HTTP 400")
            exc.status_code = 400
            raise exc
        return real(**kw)

    monkeypatch.setattr(svc, "_invoke_anthropic", _second_call_400)
    with pytest.raises(StructuredOutputMissingError):
        _call(svc)
    assert calls["n"] == 2


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "model_context_window_exceeded"])
def test_auto_tier_refusal_or_cut_raises_without_a_retry(monkeypatch, stop):
    monkeypatch.setenv("LLM_TOOL_CHOICE_STANDARD", "auto")
    svc, sent = _service(monkeypatch, _msg(_thinking(), stop=stop))
    with pytest.raises(StructuredOutputMissingError, match=stop):
        _call(svc)
    assert len(sent) == 1


def test_forced_tier_without_the_tool_keeps_none(monkeypatch):
    svc, sent = _service(monkeypatch, _msg(_text("plain")))
    assert _call(svc).tool_input is None
    assert len(sent) == 1


# ── price ───────────────────────────────────────────────────────────────────────

def test_opus_5_5_price():
    u = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
         "cache_read": 1_000_000, "cache_creation": 1_000_000}
    assert estimate_cost_usd(OPUS55, u, provider="anthropic") == pytest.approx(29.20)
    assert estimate_cost_usd("claude-opus-4-7", {"input_tokens": 1_000_000}) == 15.0
