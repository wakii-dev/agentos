"""Item A (architecture-honest-gaps-closeout, R-A1/R-A2, T-A3) — builder_copilot.

Covers the de-stubbed Builder-v3 copilot:
  - deterministic mock (LLM_MOCK=1) is responsive to the message: add/remove-step
    intent mutates the step count;
  - the real path (fake LLMService injected) runs the PEC loop: a critic that
    rejects drives a 2nd cycle and its reasons surface;
  - LLMUnavailableError falls back to the deterministic mock assembler.

All assertions are on mock/fake-injected output — never a real model.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.builder_copilot import (
    CRITIC_TOOL_SCHEMA,
    DRAFT_TOOL_SCHEMA,
    draft_workflow_copilot,
)
from services.runtime.ai.llm_service import LLMResponse, LLMUnavailableError


# ── Mock branch (LLM_MOCK=1) — deterministic + responsive ────────────────────

class TestMockBranchResponsive:
    @pytest.fixture(autouse=True)
    def _mock_env(self, monkeypatch):
        monkeypatch.setenv("LLM_MOCK", "1")

    def test_default_skeleton(self):
        dsl, cycles, critique, events = draft_workflow_copilot("Tạo workflow đối soát thuế")
        steps = dsl["steps"]
        assert len(steps) == 3
        assert cycles == 1
        assert critique["approved"] is True
        assert events == []
        # Step ids form a coherent linear chain (no orphan depends_on).
        assert steps[0]["depends_on"] == []
        assert steps[1]["depends_on"] == [steps[0]["id"]]

    def test_add_step_intent_increases_count(self):
        base, *_ = draft_workflow_copilot("Tạo workflow đối soát")
        added, *_ = draft_workflow_copilot(
            "Thêm bước gửi email thông báo", last_dsl=base,
        )
        assert len(added["steps"]) == len(base["steps"]) + 1
        # The added step honors the intent (email → notify).
        assert added["steps"][-1]["type"] == "notify"

    def test_remove_step_intent_decreases_count(self):
        base, *_ = draft_workflow_copilot("Tạo workflow đối soát")
        removed, *_ = draft_workflow_copilot("Bỏ bước cuối", last_dsl=base)
        assert len(removed["steps"]) == len(base["steps"]) - 1

    def test_remove_keeps_at_least_one_step(self):
        one_step = {"steps": [{"id": "s1", "type": "transform", "title": "T", "config": {}}]}
        removed, *_ = draft_workflow_copilot("Xóa bước", last_dsl=one_step)
        assert len(removed["steps"]) >= 1

    def test_multi_turn_accumulates(self):
        d1, *_ = draft_workflow_copilot("Tạo workflow")
        d2, *_ = draft_workflow_copilot("Thêm bước kiểm tra", last_dsl=d1)
        d3, *_ = draft_workflow_copilot("Thêm bước gửi email", last_dsl=d2)
        assert len(d3["steps"]) == len(d1["steps"]) + 2


# ── Auto-mock when no API key (keyless tests stay green) ──────────────────────

class TestAutoMockWhenKeyless:
    def test_no_key_uses_mock(self, monkeypatch):
        # Neither LLM_MOCK nor an Anthropic key → auto-mock branch.
        monkeypatch.delenv("LLM_MOCK", raising=False)
        from services.api import config as cfg
        monkeypatch.setattr(cfg.settings, "anthropic_api_key", "", raising=False)
        dsl, cycles, critique, events = draft_workflow_copilot("Tạo workflow")
        assert dsl["steps"]
        assert critique["approved"] is True
        assert cycles == 1


# ── Real path (fake LLMService) — PEC loop with a real critic ────────────────

def _draft_tool_input(n_steps: int = 3) -> dict:
    steps = []
    for i in range(n_steps):
        steps.append({
            "id": f"s{i + 1}", "type": "transform", "title": f"Step {i + 1}",
            "config": {}, "depends_on": [f"s{i}"] if i > 0 else [],
        })
    return {"steps": steps}


class _FakeLLM:
    """Routes tool calls by the forced tool name: draft vs critique.

    ``critic_verdicts`` is a list of (approved, reasons) consumed per critic call,
    so a test can make the critic reject on cycle 1 and approve on cycle 2.
    """

    def __init__(self, critic_verdicts):
        self._critic_verdicts = list(critic_verdicts)
        self.draft_calls = 0
        self.critic_calls = 0
        self.seen_user_prompts: list[str] = []

    def complete_with_tool(self, **kw):
        self.seen_user_prompts.append(kw.get("user_prompt", ""))
        tool_name = kw["tools"][0]["name"]
        if tool_name == DRAFT_TOOL_SCHEMA["name"]:
            self.draft_calls += 1
            tool_input = _draft_tool_input()
        elif tool_name == CRITIC_TOOL_SCHEMA["name"]:
            approved, reasons = self._critic_verdicts[self.critic_calls]
            self.critic_calls += 1
            tool_input = {"approved": approved, "reasons": reasons, "fixes": ["Sửa lại bước"]}
        else:  # pragma: no cover — defensive
            raise AssertionError(f"unexpected tool {tool_name}")
        return LLMResponse(
            text="", model="fake", usage={"input_tokens": 1, "output_tokens": 1},
            latency_ms=1.0, tool_input=tool_input, cost_usd=0.0,
        )


class TestRealPathPEC:
    def test_planner_tool_input_becomes_draft(self):
        fake = _FakeLLM(critic_verdicts=[(True, [])])
        dsl, cycles, critique, events = draft_workflow_copilot(
            "Tạo workflow đối soát", mock=False, llm=fake, tenant_id="fptshop",
        )
        assert fake.draft_calls == 1
        assert len(dsl["steps"]) == 3
        assert critique["approved"] is True
        assert cycles == 1

    def test_critic_reject_runs_second_cycle_and_surfaces_reasons(self):
        # Cycle 1: reject with a reason; cycle 2: approve.
        fake = _FakeLLM(critic_verdicts=[(False, ["Thiếu bước báo cáo"]), (True, [])])
        dsl, cycles, critique, events = draft_workflow_copilot(
            "Tạo workflow", mock=False, llm=fake, tenant_id="fptshop",
        )
        assert cycles == 2, "critic rejection must drive a 2nd PEC cycle"
        assert fake.draft_calls == 2
        assert fake.critic_calls == 2
        assert critique["approved"] is True

    def test_critic_reject_all_cycles_surfaces_reasons(self):
        fake = _FakeLLM(critic_verdicts=[(False, ["Lỗi A"]), (False, ["Lỗi B"])])
        dsl, cycles, critique, events = draft_workflow_copilot(
            "Tạo workflow", mock=False, llm=fake, tenant_id="fptshop",
        )
        assert cycles == 2
        assert critique["approved"] is False
        assert critique["reasons"], "reasons must surface when not approved"
        assert "Lỗi B" in critique["reasons"]

    def test_pii_in_message_redacted_before_send(self):
        """The draft goes through gateway.call_tool — identity is masked on send."""
        fake = _FakeLLM(critic_verdicts=[(True, [])])
        draft_workflow_copilot(
            "Đối soát cho công ty Nguyễn Văn An", mock=False, llm=fake, tenant_id="fptshop",
        )
        # The planner's user prompt must not contain the raw identity.
        planner_prompt = fake.seen_user_prompts[0]
        assert "Nguyễn Văn An" not in planner_prompt


# ── Leftover-sentinel fail-closed gate ───────────────────────────────────────

class _LeakyLLM:
    """Planner emits a step title carrying an unrestored redaction sentinel
    («NAME_9») — i.e. the model paraphrased a masked token so unredact can't
    restore it. The copilot must NOT surface it; it falls back to the PII-free
    deterministic assembler."""

    def __init__(self):
        self.draft_calls = 0
        self.critic_calls = 0

    def complete_with_tool(self, **kw):
        tool_name = kw["tools"][0]["name"]
        if tool_name == DRAFT_TOOL_SCHEMA["name"]:
            self.draft_calls += 1
            tool_input = {"steps": [
                {"id": "s1", "type": "transform", "title": "Đối soát «NAME_9»",
                 "config": {}, "depends_on": []},
            ]}
        else:
            self.critic_calls += 1
            tool_input = {"approved": True, "reasons": [], "fixes": []}
        return LLMResponse(
            text="", model="fake", usage={"input_tokens": 1, "output_tokens": 1},
            latency_ms=1.0, tool_input=tool_input, cost_usd=0.0,
        )


class TestLeftoverSentinelGate:
    def test_leaked_sentinel_in_draft_is_not_surfaced(self):
        import json as _json

        fake = _LeakyLLM()
        dsl, cycles, critique, events = draft_workflow_copilot(
            "Đối soát cho công ty Nguyễn Văn An", mock=False, llm=fake, tenant_id="fptshop",
        )
        # The leaked sentinel must never appear in the returned (and soon-persisted) DSL.
        assert "«NAME_9»" not in _json.dumps(dsl, ensure_ascii=False)
        assert "«NAME" not in _json.dumps(dsl, ensure_ascii=False)
        # The fallback assembler produced a usable, structurally-valid draft.
        assert dsl["steps"]


# ── LLMUnavailableError → mock fallback ───────────────────────────────────────

class _UnavailableLLM:
    def complete_with_tool(self, **kw):
        raise LLMUnavailableError("model down")


class TestUnavailableFallback:
    def test_falls_back_to_mock_assembler(self, monkeypatch):
        monkeypatch.delenv("LLM_MOCK", raising=False)
        from services.api import config as cfg
        # Force the real branch (key configured) but the LLM raises → fallback.
        monkeypatch.setattr(cfg.settings, "anthropic_api_key", "sk-test", raising=False)
        dsl, cycles, critique, events = draft_workflow_copilot(
            "Tạo workflow", mock=False, llm=_UnavailableLLM(), tenant_id="fptshop",
        )
        assert dsl["steps"], "fallback must still produce a usable draft"
        assert critique["approved"] is True
        assert cycles == 1
