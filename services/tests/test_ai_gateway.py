"""mini-API-Gateway (services/runtime/ai/gateway.py): the single redact→defend→
forced-tool→unredact sequence. Tests the contract every call site relies on."""
from __future__ import annotations

import re

from services.runtime.ai.gateway import ToolCallOutcome, call_tool, capture_spec_policy
from services.runtime.ai.llm_service import LLMResponse

_TOOL = {"name": "submit", "input_schema": {"type": "object"}}


class _StubLLM:
    """Captures the prompt the gateway built + returns a scripted tool_input."""

    def __init__(self, tool_input):
        self._tool_input = tool_input
        self.seen: dict = {}

    def complete_with_tool(self, **kw):
        self.seen = kw
        ti = self._tool_input(kw) if callable(self._tool_input) else self._tool_input
        return LLMResponse(text="", model="stub", usage={}, latency_ms=1, tool_input=ti)


def test_forces_the_tool_and_passes_tenant_metadata():
    llm = _StubLLM({"ok": True})
    out = call_tool(llm, feature="f", system_prompt="sys", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy(), tenant_id="fptshop")
    assert isinstance(out, ToolCallOutcome) and out.data == {"ok": True}
    assert llm.seen["tool_choice"] == {"type": "tool", "name": "submit"}
    assert llm.seen["metadata"]["tenant_id"] == "fptshop"
    assert llm.seen["tools"] == [_TOOL]


def test_redacts_outbound_and_restores_inbound():
    # The payload carries an identity; the model echoes the masked token back. The
    # gateway must (a) not send the raw identity and (b) restore it in the output.
    def echo(kw):
        m = re.search(r"«[A-Z]+_\d+»", kw["user_prompt"])
        return {"summary": f"cho {m.group(0) if m else 'NOPE'}"}
    llm = _StubLLM(echo)
    out = call_tool(llm, feature="f", system_prompt="sys",
                    payload={"instruction": "Đối soát cho Nguyễn Văn An"},
                    tool=_TOOL, policy=capture_spec_policy(), tenant_id="t1")
    assert "Nguyễn Văn An" not in llm.seen["user_prompt"]   # masked on the way out
    assert "«" not in (out.data or {}).get("summary", "")    # restored on the way back
    assert out.leftover_tokens() == []


def test_leftover_gate_flags_unrestorable_sentinel():
    # A paraphrased token the gateway's map can't resolve must be reported, so the
    # caller can fail closed instead of persisting «NAME_9».
    llm = _StubLLM({"summary": "thêm «NAME_9»"})
    out = call_tool(llm, feature="f", system_prompt="sys", payload={"x": "harmless"},
                    tool=_TOOL, policy=capture_spec_policy())
    assert any("NAME_9" in t for t in out.leftover_tokens())


def test_restore_false_leaves_tokens():
    llm = _StubLLM({"summary": "«NAME_1»"})
    out = call_tool(llm, feature="f", system_prompt="sys", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy(), restore=False)
    assert out.data == {"summary": "«NAME_1»"}


def test_none_tool_input_returns_none_data():
    out = call_tool(_StubLLM(None), feature="f", system_prompt="sys", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy())
    assert out.data is None and out.leftover_tokens() == []


def test_locale_appends_language_instruction():
    llm = _StubLLM({"ok": True})
    call_tool(llm, feature="f", system_prompt="SYS", payload={"x": 1},
              tool=_TOOL, policy=capture_spec_policy(), locale="vi")
    assert "Vietnamese" in llm.seen["system_prompt"]


def test_surfaces_cost_usage_latency_model():
    llm = _StubLLM({"ok": True})
    # give the stub response real usage so cost is non-zero
    def _resp(kw):
        from services.runtime.ai.llm_service import LLMResponse
        return LLMResponse(text="", model="claude-sonnet-4-6",
                           usage={"input_tokens": 1000, "output_tokens": 500},
                           latency_ms=42, tool_input={"ok": True})
    llm.complete_with_tool = lambda **kw: _resp(kw)  # type: ignore
    out = call_tool(llm, feature="f", system_prompt="s", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy())
    assert out.model == "claude-sonnet-4-6"
    assert out.usage["input_tokens"] == 1000
    assert out.latency_ms == 42
    assert out.cost_usd == 0.0105   # 1000*3/M + 500*15/M


def test_surfaces_authoritative_cost_from_llm_service():
    """When LLMService (the single door) already stamped cost_usd on the response,
    the gateway must surface THAT figure verbatim — not recompute via the fallback.
    Guards complete_with_tool propagating cost_usd through its wrapping LLMResponse."""
    def _resp(kw):
        # Authoritative cost deliberately != what estimate_cost_usd would compute,
        # so a regression that drops resp.cost_usd (falling back to recompute) fails here.
        return LLMResponse(text="", model="claude-sonnet-4-6",
                           usage={"input_tokens": 1000, "output_tokens": 500},
                           latency_ms=42, tool_input={"ok": True}, cost_usd=0.9999)
    llm = _StubLLM({"ok": True})
    llm.complete_with_tool = lambda **kw: _resp(kw)  # type: ignore
    out = call_tool(llm, feature="f", system_prompt="s", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy())
    assert out.cost_usd == 0.9999   # surfaced, not the 0.0105 recompute


def test_self_hosted_zero_cost_is_not_repriced_by_the_fallback():
    """ADR-0057 / TD-0291: a self-hosted (openai_compat) tool call's authoritative
    cost is 0.0 — a falsy value. The gateway fallback must stay provider-aware and
    keep it zero, not recompute it at Sonnet rates just because `0.0 or …` is falsy."""
    def _resp(kw):
        # Non-empty usage + a standard-priced model id, but provider=openai_compat
        # and an authoritative cost_usd of 0.0 (what LLMService stamps for self-host).
        return LLMResponse(text="", model="gemma4:26b-a4b",
                           usage={"input_tokens": 1_000_000, "output_tokens": 500_000},
                           latency_ms=42, tool_input={"ok": True},
                           cost_usd=0.0, provider="openai_compat")
    llm = _StubLLM({"ok": True})
    llm.complete_with_tool = lambda **kw: _resp(kw)  # type: ignore
    out = call_tool(llm, feature="f", system_prompt="s", payload={"x": 1},
                    tool=_TOOL, policy=capture_spec_policy())
    assert out.cost_usd == 0.0   # NOT the Sonnet-rate recompute (would be 10.5)


def test_stamps_redaction_audit_metadata():
    llm = _StubLLM({"ok": True})
    call_tool(llm, feature="f", system_prompt="s",
              payload={"instruction": "Đối soát cho Nguyễn Văn An"},
              tool=_TOOL, policy=capture_spec_policy(), tenant_id="t1")
    md = llm.seen["metadata"]
    assert md["redaction_applied"] is True        # an identity was masked
    assert md["redaction_policy_key"] == "finance/p2_capture_spec_gen"


def test_no_identity_no_redaction_applied():
    llm = _StubLLM({"ok": True})
    call_tool(llm, feature="f", system_prompt="s", payload={"x": "123"},
              tool=_TOOL, policy=capture_spec_policy())
    assert llm.seen["metadata"]["redaction_applied"] is False


def test_caller_metadata_cannot_override_security_flags():
    # A (mis)behaving caller must not be able to forge the compliance audit fact.
    llm = _StubLLM({"ok": True})
    call_tool(llm, feature="f", system_prompt="s",
              payload={"instruction": "Đối soát cho Nguyễn Văn An"},
              tool=_TOOL, policy=capture_spec_policy(), tenant_id="t1",
              metadata={"redaction_applied": False, "redaction_policy_key": "spoof"})
    md = llm.seen["metadata"]
    assert md["redaction_applied"] is True                      # gateway wins
    assert md["redaction_policy_key"] == "finance/p2_capture_spec_gen"
