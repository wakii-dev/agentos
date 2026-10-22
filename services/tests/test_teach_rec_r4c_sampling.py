"""R4c — the requirement analysis (structured extraction) runs with DETERMINISTIC sampling.

Model variance (golden round 3: tc05/tc09/tc14) came from the analysis call carrying
no ``temperature``: the endpoint then applied its own default (vLLM → the model's
generation_config) and the same requirement yielded different sources/approvals run
to run. These tests pin the request parameters at each hop of the ONE gateway path:
job_analyzer → LLMService.complete_with_tool → LLMService.complete → openai_compat payload.
"""
from __future__ import annotations

import pytest

from typing import Any

import services.runtime.ai.job_analyzer as ja
import services.runtime.ai.llm_service as svc_mod
from services.runtime.ai.llm_service import LLMResponse, LLMService

_GOOD = {"domain_detected": "hr", "confidence": 0.8, "summary": "Ghi nhận giờ tăng ca."}


class _RecordingLLM:
    """Stands in for LLMService at the job_analyzer boundary; records every call."""

    def __init__(self, answers: list[dict | None]):
        self.answers, self.calls = answers, []

    def complete_with_tool(self, **kw: Any):
        self.calls.append(kw)
        out = self.answers[len(self.calls) - 1] if len(self.calls) <= len(self.answers) else None

        class _R:
            tool_input = out
        return _R()


def test_analysis_temperature_is_zero():
    assert ja.ANALYSIS_TEMPERATURE == 0.0


def test_every_analysis_call_sends_temperature_zero(monkeypatch):
    # first answer invalid → the ONE repair call; empty → the same-prompt retry.
    llm = _RecordingLLM([None, {"summary": "thiếu domain"}, _GOOD])
    monkeypatch.setenv("LLM_MOCK", "0")
    result = ja.analyze_requirement("Ghi nhận giờ công tăng ca hàng tháng.", llm=llm, mock=False)
    assert result["ok"] is True, result.get("error")
    assert len(llm.calls) == 3  # empty-retry + repair all went through _call_llm
    assert all(c.get("feature") == "analyze_requirement" for c in llm.calls)
    assert [c.get("temperature") for c in llm.calls] == [0.0, 0.0, 0.0]


def test_complete_with_tool_forwards_temperature_to_complete(monkeypatch):
    seen: list[dict] = []

    def _fake_complete(self, **kw):
        seen.append(kw)
        return LLMResponse(text="", model="m", usage={}, latency_ms=1.0, fallback=False,
                           raw_response={"tool_input": {"a": 1}}, provider="anthropic")

    monkeypatch.setattr(svc_mod.LLMService, "complete", _fake_complete)
    svc = LLMService(api_key="test")
    svc.complete_with_tool(feature="analyze_requirement", system_prompt="s", user_prompt="u",
                           tools=[{"name": "t"}], temperature=0.0)
    svc.complete_with_tool(feature="analyze_requirement", system_prompt="s", user_prompt="u",
                           tools=[{"name": "t"}])
    assert seen[0]["temperature"] == 0.0
    assert seen[1]["temperature"] is None  # unchanged default for every other caller


def test_openai_compat_payload_carries_temperature_zero(monkeypatch):
    import services.runtime.ai.llm_openai_compat as oc

    captured: dict = {}

    def _fake_invoke(**kw):
        captured.update(kw)
        return "", {"input_tokens": 0, "output_tokens": 0}, {"tool_input": dict(_GOOD)}

    monkeypatch.setattr(oc, "invoke_openai_compat", _fake_invoke)
    monkeypatch.setattr(svc_mod, "_resolve_tier_config", lambda *_a, **_k: (
        "standard", {"provider": "openai_compat", "model": "m", "base_url": "http://x/v1"}))
    monkeypatch.setattr(svc_mod.LLMService, "_audit", lambda self, **_k: None)
    resp = LLMService(api_key="test").complete_with_tool(
        feature="analyze_requirement", system_prompt="s", user_prompt="u",
        tools=[ja.ANALYSIS_TOOL_SCHEMA], metadata={"dataset_kind": "synthetic"},
        temperature=ja.ANALYSIS_TEMPERATURE)
    assert captured["temperature"] == 0.0
    assert resp.tool_input == _GOOD


@pytest.fixture(autouse=True)
def _one_answer(monkeypatch):
    """These tests pin the contract of ONE answer (call + its one repair); the k-answer
    consensus over answers is pinned in ``test_teach_rec_r6i_consensus.py``."""
    import services.runtime.ai._analysis_consensus as consensus
    monkeypatch.setattr(consensus, "DEFAULT_SAMPLES", 1)
