"""analysis_refiner routes through the gateway so identity in the analysis AND the
user message is redacted before the LLM and restored in the output (PII no-leak)."""
from __future__ import annotations

import re

import services.runtime.ai.analysis_refiner as refiner
from services.runtime.ai.llm_service import LLMResponse


class _CaptureLLM:
    """Captures what reaches complete_with_tool and echoes back an analysis whose
    summary carries the first masked sentinel it sees — so the gateway's unredact
    step has a token to restore."""

    def __init__(self):
        self.seen: dict = {}

    def complete_with_tool(self, **kw):
        self.seen = kw
        m = re.search(r"«[A-Z]+_\d+»", kw["user_prompt"])
        sentinel = m.group(0) if m else "NO_SENTINEL"
        analysis = {**_ANALYSIS, "summary": f"Đối soát cho {sentinel}"}
        return LLMResponse(
            text="", model="stub", usage={"input_tokens": 10, "output_tokens": 5},
            latency_ms=1,
            tool_input={"analysis": analysis, "reply": f"Đã cập nhật cho {sentinel}"},
        )


_ANALYSIS = {
    "domain_detected": "finance",
    "confidence": 0.9,
    "data_sources": [{"name": "Hoá đơn", "type": "csv", "description": "x"}],
    "business_rules": [],
    "decision_points": [],
    "human_gates": [],
    "summary": "Đối soát cho công ty Nguyễn Văn An",
}


def test_redacts_identity_before_llm_and_restores_in_output(monkeypatch):
    monkeypatch.setattr("services.api.config.llm_mock_enabled", lambda *a, **k: False)
    captured = _CaptureLLM()
    monkeypatch.setattr(refiner, "LLMService", lambda *a, **k: captured)

    res = refiner.refine_analysis(
        _ANALYSIS, "thêm rule cho Nguyễn Văn An", tenant_id="t1"
    )

    # (a) raw identity never reached the model (redacted on the way out)
    assert "Nguyễn Văn An" not in captured.seen["user_prompt"]
    assert "«" in captured.seen["user_prompt"]  # a sentinel was substituted
    # (b) redaction audit metadata was stamped (gateway compliance trail)
    assert captured.seen["metadata"]["redaction_applied"] is True
    assert captured.seen["metadata"]["redaction_policy_key"] == "finance/p2_capture_spec_gen"
    # (c) the forced tool was used
    assert captured.seen["tool_choice"]["name"] == "submit_refined_analysis"
    # (d) output restored — user sees the real name, never a «NAME_n» sentinel
    assert res["ok"] is True
    assert "«" not in res["data"]["reply"]
    assert "«" not in res["data"]["analysis"]["summary"]
    assert "Nguyễn Văn An" in res["data"]["analysis"]["summary"]


def test_mock_path_unchanged(monkeypatch):
    monkeypatch.setattr("services.api.config.llm_mock_enabled", lambda *a, **k: True)
    res = refiner.refine_analysis(_ANALYSIS, "hello", tenant_id="t1")
    assert res["ok"] is True
    assert res["data"]["analysis"]["domain_detected"] == "finance"
