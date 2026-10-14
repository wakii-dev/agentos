"""T-13 / TD-0310 — gateway recovery of forced-tool structured output on
openai_compat (ollama returns an empty tool turn for large schemas).

Pure-logic, no real network/DB: the openai_compat path mocks ``httpx.Client``
to script the sequence of responses, so the two-stage recovery (parse JSON from
the message content, then one schema-in-prompt retry) is exercised deterministically.

    bash tmp/pgtest.sh services/tests/test_llm_structured_fallback.py -q -p no:cacheprovider
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai.llm_structured_fallback import (
    extract_json_object,
    extract_tool_input,
)


# -- extract_json_object (the shared tolerant parser) -------------------------


@pytest.mark.parametrize("text,expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('```\n{"a": 1}\n```', {"a": 1}),
    ('Sure! {"a": 1, "b": "x"} done', {"a": 1, "b": "x"}),
    ('prefix {"a": {"n": 2}} suffix', {"a": {"n": 2}}),
])
def test_extract_json_object_tolerates_fences_and_prose(text, expected):
    assert extract_json_object(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "no json here at all", "[1, 2, 3]", "null"])
def test_extract_json_object_returns_none_when_no_object(text):
    assert extract_json_object(text) is None


# -- extract_tool_input (both providers) --------------------------------------


def test_extract_tool_input_from_openai_compat_dict():
    assert extract_tool_input({"tool_input": {"ok": True}}) == {"ok": True}
    assert extract_tool_input({"tool_input": None}) is None
    assert extract_tool_input({}) is None


def test_extract_tool_input_from_anthropic_blocks():
    raw = SimpleNamespace(content=[
        SimpleNamespace(type="text", text="hi"),
        SimpleNamespace(type="tool_use", input={"x": 1}),
    ])
    assert extract_tool_input(raw) == {"x": 1}


def test_extract_tool_input_none_when_no_tool_block():
    raw = SimpleNamespace(content=[SimpleNamespace(type="text", text="hi")])
    assert extract_tool_input(raw) is None
    assert extract_tool_input(None) is None


# -- gateway integration: complete_with_tool recovery on openai_compat --------


def _scripted_httpx_client(capture, bodies):
    """A fake ``httpx.Client`` that records each POST payload and returns the next
    scripted JSON body (the last body repeats if called more times)."""
    class _Resp:
        def __init__(self, body):
            self._body = body

        def raise_for_status(self):
            return self

        def json(self):
            return self._body

    class _Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            capture.append(json)
            return _Resp(bodies[min(len(capture) - 1, len(bodies) - 1)])

    return _Client


def _oai_body(content="", usage=None):
    return {
        "choices": [{"message": {"content": content, "tool_calls": []}}],
        "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5},
    }


_TOOL = {"name": "submit_analysis",
         "input_schema": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}


@pytest.fixture
def _openai_compat_env(monkeypatch):
    """Route the standard tier to a self-hosted openai_compat endpoint and reset
    the breaker state between tests."""
    from services.runtime.ai.llm_service import _breaker_lock, _breakers
    monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_STANDARD", "http://ollama.local:11434/v1")
    monkeypatch.setenv("LLM_MODEL_STANDARD", "gemma4-test")
    with _breaker_lock:
        _breakers.clear()
    yield


def _fallback_count(feature, stage):
    from services.runtime.ai.metrics import STRUCTURED_OUTPUT_FALLBACK
    return STRUCTURED_OUTPUT_FALLBACK.labels(feature=feature, stage=stage)._value.get()


def test_empty_tool_input_recovers_json_from_content(monkeypatch, _openai_compat_env):
    """Stage 1 (content_json): the model emitted the JSON as plain content instead
    of a tool call -> one HTTP call, recovered without a retry."""
    import httpx

    from services.runtime.ai.llm_service import LLMService

    cap = []
    monkeypatch.setattr(httpx, "Client",
                        _scripted_httpx_client(cap, [_oai_body(content='{"ok": true, "n": 5}')]))
    before = _fallback_count("analyze_requirement", "content_json")

    svc = LLMService(api_key="unused")
    resp = svc.complete_with_tool(
        feature="analyze_requirement", system_prompt="sys", user_prompt="hi",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_analysis"},
        model_tier="standard",
    )
    assert resp.tool_input == {"ok": True, "n": 5}
    assert len(cap) == 1                                   # NO retry needed
    assert _fallback_count("analyze_requirement", "content_json") == before + 1


def test_empty_tool_input_recovers_via_schema_retry(monkeypatch, _openai_compat_env):
    """Stage 2 (retry): the first turn is empty AND its content is not JSON, so a
    single schema-in-prompt retry (no tools) recovers the object."""
    import httpx

    from services.runtime.ai.llm_service import LLMService

    cap = []
    bodies = [_oai_body(content="Xin loi, toi chua chac."),   # 1st: no JSON
              _oai_body(content='{"ok": true}')]               # retry: JSON only
    monkeypatch.setattr(httpx, "Client", _scripted_httpx_client(cap, bodies))
    before = _fallback_count("extract_intake", "retry")

    svc = LLMService(api_key="unused")
    resp = svc.complete_with_tool(
        feature="extract_intake", system_prompt="sys", user_prompt="describe this",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_analysis"},
        model_tier="standard",
    )
    assert resp.tool_input == {"ok": True}
    assert len(cap) == 2                                     # original + one retry
    # The retry carries the schema in the prompt and sends NO tools (the thing
    # ollama drops) -- that is what makes it reliable.
    retry_payload = cap[1]
    assert "tools" not in retry_payload
    retry_prompt = retry_payload["messages"][-1]["content"]
    assert '"ok"' in retry_prompt          # the tool's input_schema is inlined
    assert "JSON" in retry_prompt
    assert _fallback_count("extract_intake", "retry") == before + 1


def test_unrecoverable_tool_input_marks_failed_and_returns_none(monkeypatch, _openai_compat_env):
    """Both stages miss -> stage=failed, tool_input=None (never WORSE than the
    pre-TD-0310 graceful degradation)."""
    import httpx

    from services.runtime.ai.llm_service import LLMService

    cap = []
    monkeypatch.setattr(httpx, "Client",
                        _scripted_httpx_client(cap, [_oai_body(content="no structured output")]))
    before = _fallback_count("generate_agent_specs", "failed")

    svc = LLMService(api_key="unused")
    resp = svc.complete_with_tool(
        feature="generate_agent_specs", system_prompt="sys", user_prompt="hi",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_analysis"},
        model_tier="standard",
    )
    assert resp.tool_input is None
    assert len(cap) == 2                                     # original + one retry
    assert _fallback_count("generate_agent_specs", "failed") == before + 1


def test_present_tool_call_is_not_touched_by_fallback(monkeypatch, _openai_compat_env):
    """When ollama DID emit the tool_call, the fallback must not fire (one call)."""
    import httpx

    from services.runtime.ai.llm_service import LLMService

    body = {
        "choices": [{"message": {"content": "",
                                 "tool_calls": [{"function": {"name": "submit_analysis",
                                                              "arguments": '{"ok": true}'}}]}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    cap = []
    monkeypatch.setattr(httpx, "Client", _scripted_httpx_client(cap, [body]))

    svc = LLMService(api_key="unused")
    resp = svc.complete_with_tool(
        feature="analyze_requirement", system_prompt="sys", user_prompt="hi",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_analysis"},
        model_tier="standard",
    )
    assert resp.tool_input == {"ok": True}
    assert len(cap) == 1                                     # no recovery call


def test_anthropic_empty_tool_is_not_recovered(monkeypatch):
    """The fallback is openai_compat-only: anthropic always emits the tool, so an
    (hypothetical) empty tool_input is returned as-is, with no extra call."""
    monkeypatch.setenv("AGENTOPS_AI_SYNTHETIC_ONLY", "false")
    monkeypatch.setenv("LLM_PROVIDER_STANDARD", "anthropic")
    monkeypatch.setenv("LLM_MODEL_STANDARD", "claude-sonnet-4-6")

    from services.runtime.ai.llm_service import LLMService

    calls = {"n": 0}

    def fake_create(**kwargs):
        calls["n"] += 1
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="no tool here")],
            usage=SimpleNamespace(input_tokens=5, output_tokens=3,
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0),
        )

    svc = LLMService(api_key="k")
    monkeypatch.setattr(svc, "_client", lambda: SimpleNamespace(
        messages=SimpleNamespace(create=fake_create)))
    resp = svc.complete_with_tool(
        feature="analyze_requirement", system_prompt="sys", user_prompt="hi",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_analysis"},
        model_tier="standard",
    )
    assert resp.tool_input is None
    assert calls["n"] == 1   # NO recovery retry for anthropic
