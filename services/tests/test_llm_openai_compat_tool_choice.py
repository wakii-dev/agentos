"""openai_compat wire shape for ``tool_choice``.

Callers build the anthropic shape ``{"type": "tool", "name": X}``. A strict
OpenAI-compatible server (vLLM behind the FPT Cloud marketplace) rejects it with
HTTP 400 ("data did not match any variant of ChatCompletionToolChoiceOption"), and
ollama silently ignores it. The provider adapter must translate it to the OpenAI
named-function form on BOTH the blocking and the streaming path.
"""
from __future__ import annotations

import json

import httpx
import pytest

from services.runtime.ai import llm_openai_compat, llm_openai_compat_stream as oai_stream
from services.runtime.ai.llm_openai_compat import anthropic_tool_choice_to_openai

_TOOL = {"name": "submit_x", "description": "d",
         "input_schema": {"type": "object", "properties": {"a": {"type": "string"}}}}
_NAMED = {"type": "function", "function": {"name": "submit_x"}}


@pytest.mark.parametrize("given, expected", [
    ({"type": "tool", "name": "submit_x"}, _NAMED),
    (_NAMED, _NAMED),                    # already OpenAI → unchanged
    ({"type": "auto"}, "auto"),
    ({"type": "any"}, "required"),
    ({"type": "none"}, "none"),
    ("required", "required"),
    (None, None),
])
def test_translation(given, expected):
    assert anthropic_tool_choice_to_openai(given) == expected


@pytest.mark.parametrize("bad", [{"type": "tool"}, {"type": "bogus"}, 42])
def test_unknown_shape_fails_loud(bad):
    with pytest.raises(ValueError, match="tool_choice"):
        anthropic_tool_choice_to_openai(bad)


_OTHER = {"name": "other", "description": "d", "input_schema": {"type": "object"}}


def test_stream_payload_uses_openai_named_function():
    payload = oai_stream._build_payload(
        model="m", system_prompt="s", user_prompt="u", history=None, max_tokens=7,
        tools=[_TOOL, _OTHER], tool_choice={"type": "tool", "name": "submit_x"},
        temperature=None)
    assert payload["tool_choice"] == _NAMED


def test_single_offered_tool_is_forced_with_required_on_both_paths():
    """TD-0350 — RED when a force on the ONLY offered tool is sent in the named form
    (the self-hosted runaway/empty-turn trigger). ``required`` is equivalent there."""
    assert anthropic_tool_choice_to_openai(
        {"type": "tool", "name": "submit_x"},
        llm_openai_compat.anthropic_tools_to_openai([_TOOL])) == "required"
    payload = oai_stream._build_payload(
        model="m", system_prompt="s", user_prompt="u", history=None, max_tokens=7,
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_x"}, temperature=None)
    assert payload["tool_choice"] == "required"
    # A force naming a tool that is not the single offered one keeps the named form.
    assert anthropic_tool_choice_to_openai(
        {"type": "tool", "name": "other"},
        llm_openai_compat.anthropic_tools_to_openai([_TOOL])) == {
            "type": "function", "function": {"name": "other"}}


def test_blocking_call_sends_openai_named_function(monkeypatch):
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": None, "tool_calls": [{
                "id": "c1", "type": "function",
                "function": {"name": "submit_x", "arguments": '{"a": "1"}'}}]},
                "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    real = httpx.Client
    monkeypatch.setattr(llm_openai_compat.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler)))
    llm_openai_compat.invoke_openai_compat(
        base_url="http://vllm.test/v1", model="m", system_prompt="s", user_prompt="u",
        tools=[_TOOL], tool_choice={"type": "tool", "name": "submit_x"})
    assert seen["tool_choice"] == "required"  # single offered tool (TD-0350)


def test_wire_schema_drops_grammar_unsupported_keywords_only_at_keyword_positions():
    """vLLM/xgrammar rejects uniqueItems/contains/propertyNames/minProperties
    (whole request 400/500). Strip them from the wire copy, keep everything else —
    including a PROPERTY named like a keyword — and never mutate the caller's schema."""
    schema = {
        "type": "object", "minProperties": 1, "propertyNames": {"pattern": "^a"},
        "properties": {
            "contains": {"type": "string"},            # a field NAME, must survive
            "tags": {"type": "array", "uniqueItems": True, "minItems": 1,
                     "contains": {"type": "string"}, "items": {"type": "string"}},
        },
        "$defs": {"x": {"type": "array", "uniqueItems": True}},
        "anyOf": [{"type": "object", "minProperties": 2}, {"$ref": "#/$defs/x"}],
    }
    before = json.dumps(schema, sort_keys=True)
    [tool] = llm_openai_compat.anthropic_tools_to_openai(
        [{"name": "t", "description": "", "input_schema": schema}])
    wire = tool["function"]["parameters"]
    assert json.dumps(schema, sort_keys=True) == before          # caller untouched
    assert "minProperties" not in wire and "propertyNames" not in wire
    assert wire["properties"]["contains"] == {"type": "string"}
    assert wire["properties"]["tags"] == {"type": "array", "minItems": 1,
                                          "items": {"type": "string"}}
    # Default tool path: local $defs/$ref stay as the caller wrote them (keyword-stripped
    # only) — the ADR-0092 inlining is opt-in, so no other feature's wire changes.
    assert wire["$defs"]["x"] == {"type": "array"}
    assert wire["anyOf"] == [{"type": "object"}, {"$ref": "#/$defs/x"}]


def test_wire_schema_is_self_contained_refs_inlined_recursion_cut_once():
    """teach-compose-v2 Stage 3 rc1: the kind vLLM endpoint answers a tool whose fields sit
    behind ``$ref`` as if they did not exist. For an opt-in caller (``inline_tool_refs``,
    ADR-0092) the wire copy inlines every local ``$defs``
    reference; a recursive definition is expanded once, its nested use is a described
    placeholder (the caller's validator still checks the full schema)."""
    schema = {
        "type": "object", "required": ["items"],
        "properties": {"items": {"type": "array", "items": {"$ref": "#/$defs/Item"}},
                       "cond": {"$ref": "#/$defs/Cond", "description": "top"}},
        "$defs": {
            "Item": {"type": "object", "properties": {"id": {"type": "string",
                                                              "pattern": "^src_"}}},
            "Cond": {"anyOf": [{"type": "object",
                                "properties": {"not": {"$ref": "#/$defs/Cond"}}},
                               {"type": "string"}]},
        },
    }
    before = json.dumps(schema, sort_keys=True)
    [tool] = llm_openai_compat.anthropic_tools_to_openai(llm_openai_compat.inline_tool_refs(
        [{"name": "t", "description": "", "input_schema": schema}]))
    wire = tool["function"]["parameters"]
    assert json.dumps(schema, sort_keys=True) == before          # caller untouched
    assert "$ref" not in json.dumps(wire) and "$defs" not in wire
    assert wire["properties"]["items"]["items"]["properties"]["id"]["pattern"] == "^src_"
    cond = wire["properties"]["cond"]
    assert cond["description"] == "top" and cond["anyOf"][1] == {"type": "string"}
    nested = cond["anyOf"][0]["properties"]["not"]
    assert "anyOf" not in nested and "Cond" in nested["description"]


def test_default_tool_path_keeps_refs_but_opt_in_complete_with_tool_inlines(monkeypatch):
    """Merge default-safety (MR !25): only ``complete_with_tool(json_schema_output=True)``
    pre-inlines ``$ref``; a plain call (every v1/chat/MCP feature) sends the schema's
    ``$defs`` exactly as before. Red if inlining moves back into the shared tool path."""
    from services.runtime.ai import llm_service as svc_mod
    from services.runtime.ai import llm_structured_fallback

    schema = {"type": "object", "properties": {"a": {"$ref": "#/$defs/A"}},
              "$defs": {"A": {"type": "string"}}}
    tools = [{"name": "t", "description": "", "input_schema": schema}]
    sent: list = []

    def fake_complete(self, **kw):
        sent.append(kw["tools"])
        return svc_mod.LLMResponse(text="", model="m", usage={}, latency_ms=0.0,
                                   fallback=False, raw_response={}, provider="anthropic")

    monkeypatch.setattr(svc_mod.LLMService, "complete", fake_complete)
    monkeypatch.setattr(llm_structured_fallback, "complete_json_schema", lambda *a, **k: None)
    svc = svc_mod.LLMService.__new__(svc_mod.LLMService)
    common = dict(feature="f", system_prompt="s", user_prompt="u", tools=tools,
                  tool_choice={"type": "tool", "name": "t"})
    svc.complete_with_tool(**common)
    svc.complete_with_tool(**common, json_schema_output=True)
    assert sent[0] is tools                                      # default: untouched
    assert sent[1][0]["input_schema"] == {"type": "object",
                                          "properties": {"a": {"type": "string"}}}
