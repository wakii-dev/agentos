"""ADR-0092 (spec teach-compose-v2 OQ-2) — endpoint-enforced JSON schema on openai_compat.

A tier declares ``LLM_STRUCTURED_OUTPUT_<TIER>=json_schema`` when its endpoint enforces a
schema sent as ``response_format`` (vLLM guided decoding). A caller that opts in
(``complete_with_tool(json_schema_output=True)`` — teach v2 extraction) then gets the
schema as ``response_format`` (self-contained, strict, schema also shown in the prompt)
instead of a forced tool; the answer is validated against the sent schema and dropped on
mismatch. Every other tier/caller keeps the TD-0310 path. The endpoint answers here are the
REAL answers of the H100 vLLM (fixture ``llm_json_schema_recorded``, synthetic prompts).
"""
from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from services.api import config_llm
from services.runtime.ai import llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.runtime.ai.llm_structured_fallback import (
    json_schema_response_format,
    wire_response_format,
)
from services.runtime.ai.process_ir import prompts
from services.runtime.ai.process_ir.enums import IrElement

_RECORDED = json.loads((Path(__file__).parent / "fixtures" / "llm_json_schema_recorded"
                        / "vllm_json_schema_answers.json").read_text(encoding="utf-8"))
_COLS = ["MST người bán", "Trạng thái", "Tổng tiền", "Ngày lập"]
_META = {"dataset_kind": "synthetic"}


# ── config: the per-tier capability ─────────────────────────────────────────

def test_structured_output_defaults_to_none(monkeypatch):
    monkeypatch.delenv("LLM_STRUCTURED_OUTPUT_STANDARD", raising=False)
    assert config_llm._llm_structured_output("standard") == "none"
    assert config_llm.get_llm_tier_config("standard")["structured_output"] == "none"


def test_structured_output_json_schema_is_read_per_tier(monkeypatch):
    monkeypatch.setenv("LLM_STRUCTURED_OUTPUT_STANDARD", " JSON_SCHEMA ")
    monkeypatch.delenv("LLM_STRUCTURED_OUTPUT_LIGHT", raising=False)
    assert config_llm.get_llm_tier_config("standard")["structured_output"] == "json_schema"
    assert config_llm.get_llm_tier_config("light")["structured_output"] == "none"


@pytest.mark.parametrize("value", ["json_object", "guided", "true"])
def test_structured_output_unknown_value_fails_loud(monkeypatch, value):
    monkeypatch.setenv("LLM_STRUCTURED_OUTPUT_STANDARD", value)
    with pytest.raises(ValueError, match="LLM_STRUCTURED_OUTPUT_STANDARD"):
        config_llm.get_llm_tier_config("standard")


def test_response_format_stays_gateway_owned_in_extra_body(monkeypatch):
    monkeypatch.setenv("LLM_EXTRA_BODY_STANDARD", '{"response_format": {"type": "json_object"}}')
    with pytest.raises(ValueError, match="gateway-owned"):
        config_llm.get_llm_extra_body("standard")


# ── wire shape ──────────────────────────────────────────────────────────────

def test_response_format_is_self_contained_strict_and_named_in_the_openai_alphabet():
    fmt = json_schema_response_format("teach ir/rule!", prompts.rule_schema(columns=_COLS))
    js = fmt["json_schema"]
    assert fmt["type"] == "json_schema" and js["strict"] is True
    assert js["name"] == "teach_ir_rule_"
    assert "$ref" not in json.dumps(js["schema"]) and "$defs" not in js["schema"]


def test_only_a_json_schema_format_to_a_capable_tier_reaches_the_wire():
    fmt = {"type": "json_schema", "json_schema": {"name": "x", "schema": {}}}
    assert wire_response_format({"structured_output": "json_schema"}, fmt) is fmt
    assert wire_response_format({"structured_output": "none"}, fmt) is None
    assert wire_response_format({}, fmt) is None  # tier config without the key (old doubles)
    # json_object (scoring judge) is NOT switched on by the json_schema capability.
    assert wire_response_format({"structured_output": "json_schema"},
                                {"type": "json_object"}) is None


# ── gateway, endpoint replaced at the HTTP seam ─────────────────────────────

@pytest.fixture
def endpoint(monkeypatch):
    """Real ``LLMService`` → ``invoke_openai_compat``; only the HTTP endpoint is scripted."""
    def install(capability: str, answers: list[dict[str, Any]]):
        seen: list[dict[str, Any]] = []
        monkeypatch.setattr(gateway, "_resolve_tier_config", lambda *a, **k: (
            "standard", {"model": "google/gemma-4-26B-A4B-it", "base_url": "http://llm.test/v1",
                         "provider": gateway._LLM_PROVIDER_OPENAI_COMPAT,
                         "structured_output": capability}))
        for name in ("_check_breaker", "_record_success", "_record_failure"):
            monkeypatch.setattr(gateway, name, lambda *_: None)
        monkeypatch.setattr(gateway, "llm_slot", lambda *_: nullcontext())
        monkeypatch.setattr(gateway.LLMService, "_audit", lambda *a, **k: None)

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(json.loads(request.content))
            return httpx.Response(200, json=answers[min(len(seen), len(answers)) - 1])
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(llm_openai_compat, "httpx", SimpleNamespace(
            Client=lambda **kw: httpx.Client(transport=transport, timeout=kw.get("timeout")),
            Timeout=httpx.Timeout))
        return seen
    return install


def _rule_call(**extra: Any):
    return gateway.LLMService().complete_with_tool(
        feature="teach_ir.rule", system_prompt=prompts.system_prompt(IrElement.RULE),
        user_prompt="Step: drop rows whose Trạng thái is 'Huỷ', then sum Tổng tiền.",
        tools=[{"name": "submit_rule", "description": "Submit the rule",
                "input_schema": prompts.rule_schema(columns=_COLS)}],
        tool_choice={"type": "tool", "name": "submit_rule"}, metadata=_META,
        max_tokens=2500, temperature=0.0, **extra)


def _count(mode: str, outcome: str, feature: str = "teach_ir.rule") -> float:
    from services.runtime.ai.metrics import STRUCTURED_OUTPUT
    return STRUCTURED_OUTPUT.labels(feature=feature, mode=mode, outcome=outcome)._value.get()


def test_capability_on_sends_the_schema_as_response_format_and_returns_the_real_answer(endpoint):
    recorded = _RECORDED["gateway"]["rule"]
    seen = endpoint("json_schema", [recorded["response"]])
    before = _count("json_schema", "ok")
    resp = _rule_call(json_schema_output=True)
    body = seen[0]
    assert len(seen) == 1
    assert "tools" not in body and "tool_choice" not in body
    fmt = body["response_format"]
    assert fmt == recorded["request"]["response_format"]  # the shape the real endpoint enforced
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    assert "$ref" not in json.dumps(fmt)
    # the grammar constrains, the prompt informs (else: whitespace runaway, see below)
    assert json.dumps(fmt["json_schema"]["schema"], ensure_ascii=False) in body["messages"][-1]["content"]
    assert resp.tool_input == json.loads(recorded["response"]["choices"][0]["message"]["content"])
    assert resp.tool_input["rule"]["steps"][1]["aggregate"]["measures"][0]["as"]
    assert _count("json_schema", "ok") == before + 1


def test_capability_on_but_caller_not_opted_in_keeps_the_tool_path(endpoint):
    """KB and every other feature: the tier capability alone changes nothing."""
    seen = endpoint("json_schema", [{"choices": [{"message": {"content": None, "tool_calls": [
        {"function": {"name": "submit_rule", "arguments": '{"rule": {"steps": []}}'}}]}}]}])
    resp = _rule_call()
    assert "response_format" not in seen[0] and seen[0]["tool_choice"] == "required"
    assert resp.tool_input == {"rule": {"steps": []}}


def test_capability_off_strips_response_format_and_uses_the_tool_path(endpoint):
    seen = endpoint("none", [{"choices": [{"message": {"content": None, "tool_calls": [
        {"function": {"name": "submit_rule", "arguments": '{"rule": {"steps": []}}'}}]}}]}])
    before = _count("tool", "ok")
    resp = _rule_call(json_schema_output=True)
    assert "response_format" not in seen[0]
    assert seen[0]["tools"][0]["function"]["name"] == "submit_rule"
    assert resp.tool_input == {"rule": {"steps": []}}
    assert _count("tool", "ok") == before + 1


def test_capability_off_drops_a_response_format_passed_to_complete(endpoint):
    seen = endpoint("none", [{"choices": [{"message": {"content": "{}"}}]}])
    gateway.LLMService().complete(
        feature="teach_ir.rule", system_prompt="s", user_prompt="u", metadata=_META,
        response_format=json_schema_response_format("x", {"type": "object"}))
    assert "response_format" not in seen[0]


def test_recorded_whitespace_runaway_is_counted_truncated_and_dropped(endpoint):
    """Real answer of the endpoint to a json_schema request: padded to max_tokens."""
    seen = endpoint("json_schema", [_RECORDED["runaway_without_schema_in_prompt"]["response"]])
    before = _count("json_schema", "truncated")
    resp = _rule_call(json_schema_output=True)
    assert len(seen) == 1  # no silent fallback to the tool path
    assert resp.tool_input is None
    assert _count("json_schema", "truncated") == before + 1


def test_json_that_breaks_the_sent_schema_is_dropped_not_passed_on(endpoint):
    endpoint("json_schema", [{"choices": [{"message": {
        "content": '{"rule": {"steps": [{"aggregate": {"group_by": "x"}}]}}'},
        "finish_reason": "stop"}]}])
    before = _count("json_schema", "schema_mismatch")
    resp = _rule_call(json_schema_output=True)
    assert resp.tool_input is None
    assert _count("json_schema", "schema_mismatch") == before + 1


def test_recorded_source_answer_validates_against_the_full_contract_schema(endpoint):
    recorded = _RECORDED["gateway"]["source"]
    endpoint("json_schema", [recorded["response"]])
    schema = prompts.element_schema(IrElement.SOURCE, turns=1, files=["hoadon.xlsx"],
                                    columns=_COLS)
    resp = gateway.LLMService().complete_with_tool(
        feature="teach_ir.source", system_prompt="s", user_prompt="u", metadata=_META,
        tools=[{"name": "submit_source", "input_schema": schema}],
        tool_choice={"type": "tool", "name": "submit_source"}, json_schema_output=True)
    from services.runtime.ai.process_ir.extract import schema_problems
    assert resp.tool_input and schema_problems(schema, resp.tool_input) == []


# ── teach v2 extraction opts in (and only it) ───────────────────────────────

def test_teach_v2_extraction_asks_for_schema_enforced_output():
    from services.runtime.ai.process_ir import extract

    calls: list[dict[str, Any]] = []

    class _Llm:
        def complete_with_tool(self, **kw):
            calls.append(kw)
            return SimpleNamespace(tool_input={"items": []})

    extract._call(_Llm(), IrElement.OUTPUT, "s", "u", {"type": "object"}, {})
    assert calls[0]["json_schema_output"] is True
