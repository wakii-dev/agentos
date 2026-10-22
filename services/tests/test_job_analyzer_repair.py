"""INVALID_ANALYSIS_OUTPUT → ONE validation-driven repair turn (the validator stays the gate)."""
from __future__ import annotations

import pytest

import services.runtime.ai.job_analyzer as ja

_GOOD = {"domain_detected": "hr", "confidence": 0.8, "summary": "Ghi nhận giờ tăng ca."}


def _run(monkeypatch, answers):
    calls: list[str] = []

    def fake(_llm, _system, user, _tenant):
        calls.append(user)
        return answers[len(calls) - 1] if len(calls) <= len(answers) else None

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm", fake)
    return ja.analyze_requirement("Ghi nhận giờ công tăng ca hàng tháng.", llm=object(), mock=False), calls


def test_an_invalid_first_answer_is_repaired_with_the_violations(monkeypatch):
    result, calls = _run(monkeypatch, [{"summary": "thiếu domain + confidence"}, _GOOD])
    assert result["ok"] is True, result.get("error")
    assert len(calls) == 2
    assert "REJECTED by the output-schema validator" in calls[1]


def test_a_valid_first_answer_is_not_retried(monkeypatch):
    result, calls = _run(monkeypatch, [_GOOD])
    assert result["ok"] is True and len(calls) == 1


def test_still_invalid_after_one_repair_fails_loud(monkeypatch):
    result, calls = _run(monkeypatch, [{"summary": "x"}, {"summary": "y"}])
    assert result["ok"] is False and result["error"] == "INVALID_ANALYSIS_OUTPUT"
    assert len(calls) == 2  # exactly one repair — no retry storm


@pytest.fixture(autouse=True)
def _one_answer(monkeypatch):
    """These tests pin the contract of ONE answer (call + its one repair); the k-answer
    consensus over answers is pinned in ``test_teach_rec_r6i_consensus.py``."""
    import services.runtime.ai._analysis_consensus as consensus
    monkeypatch.setattr(consensus, "DEFAULT_SAMPLES", 1)
