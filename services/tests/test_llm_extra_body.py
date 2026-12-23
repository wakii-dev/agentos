"""ADR-0057: per-tier ``LLM_EXTRA_BODY_<TIER>`` for self-hosted openai_compat endpoints.

The knob exists so the KB can run an open-weight model with thinking OFF
(ollama ``reasoning_effort: none`` / vLLM ``chat_template_kwargs``) by config only.
These tests pin: parse + fail-loud, gateway-owned fields cannot be overridden, and
the value actually reaches the wire on BOTH the streaming and the blocking path.
"""
from __future__ import annotations

import json

import httpx
import pytest

from services.api.config import llm as config_llm
from services.runtime.ai import llm_openai_compat, llm_openai_compat_stream as oai_stream


def test_unset_is_empty_and_tier_config_carries_it(monkeypatch):
    monkeypatch.delenv("LLM_EXTRA_BODY_STANDARD", raising=False)
    assert config_llm.get_llm_extra_body("standard") == {}
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv("LLM_EXTRA_BODY_STANDARD", '{"reasoning_effort": "none"}')
    assert config_llm.get_llm_tier_config("standard")["extra_body"] == {
        "reasoning_effort": "none"}


@pytest.mark.parametrize("raw", ["{not json", "[1,2]", '"none"'])
def test_malformed_value_fails_loud(monkeypatch, raw):
    monkeypatch.setenv("LLM_EXTRA_BODY_LIGHT", raw)
    with pytest.raises(ValueError, match="LLM_EXTRA_BODY_LIGHT"):
        config_llm.get_llm_extra_body("light")


@pytest.mark.parametrize("field", ["model", "messages", "stream", "max_tokens", "tools"])
def test_gateway_owned_fields_are_rejected(monkeypatch, field):
    monkeypatch.setenv("LLM_EXTRA_BODY_LIGHT", json.dumps({field: "x"}))
    with pytest.raises(ValueError, match="gateway-owned"):
        config_llm.get_llm_extra_body("light")


def test_stream_payload_carries_extra_body_but_gateway_keys_win():
    payload = oai_stream._build_payload(
        model="m", system_prompt="s", user_prompt="u", history=None, max_tokens=7,
        tools=None, tool_choice=None, temperature=None,
        extra_body={"reasoning_effort": "none", "max_tokens": 999})
    assert payload["reasoning_effort"] == "none"
    assert payload["max_tokens"] == 7 and payload["stream"] is True


def test_blocking_call_sends_extra_body(monkeypatch):
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    real = httpx.Client
    monkeypatch.setattr(llm_openai_compat.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler)))
    text, _usage, _raw = llm_openai_compat.invoke_openai_compat(
        base_url="http://ollama.test/v1", model="m", system_prompt="s", user_prompt="u",
        extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    assert text == "ok"
    assert seen["chat_template_kwargs"] == {"enable_thinking": False}
    assert seen["model"] == "m" and seen["stream"] is False


def test_self_hosted_calls_carry_no_token_price():
    """TD-0291: an ollama/vLLM call must not be priced at Sonnet rates."""
    from services.runtime.ai.llm_cost import estimate_cost_usd

    usage = {"input_tokens": 1_000_000, "output_tokens": 0}
    assert estimate_cost_usd("gemma4:26b-a4b", usage, provider="openai_compat") == 0.0
    assert estimate_cost_usd("claude-sonnet-4-6", usage, provider="anthropic") == 3.0
