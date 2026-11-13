"""R6a — the op grounding gate's MISSING-field issues of quoted rule ops join the analyzer's
ONE validation-repair turn (golden round 5, residual group R-A).

The analyzer sometimes emits an op with a verified quote but no ``rule`` / ``params_sketch``;
the gate holds it (R-9). The schema repair turn did not list that omission, so nothing asked
the MODEL to complete it. Now it is a located problem in the same list, the gate re-judges
the repaired output, and what only the person can answer is never sent back to the model.
"""
from __future__ import annotations

import pytest

import services.runtime.ai.job_analyzer as ja
from services.runtime.ai._job_analyzer_repair import gate_problems

_TEXT = ("Hàng tháng em tải file doanh thu từ hệ thống.\n"
         "Bỏ các dòng có Trạng thái là Hủy rồi gửi bảng tổng hợp cho trưởng nhóm.")
_QUOTE = "Bỏ các dòng có Trạng thái là Hủy"
_BASE = {"domain_detected": "finance", "confidence": 0.8, "summary": "Lọc doanh thu."}
_RULE = {"type": "filter", "columns": ["Trạng thái"], "operator": "ne", "values": ["Hủy"]}


def _op(**extra):
    return {"kind": "transform", "description": "Bỏ dòng hủy", "quote": _QUOTE, **extra}


def _answer(*ops, **extra):
    return {**_BASE, "detailed_operations": list(ops), **extra}


def _run(monkeypatch, answers):
    calls: list[str] = []

    def fake(_llm, _system, user, _tenant):
        calls.append(user)
        return answers[len(calls) - 1] if len(calls) <= len(answers) else None

    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm", fake)
    return ja.analyze_requirement(_TEXT, llm=object(), mock=False), calls


def _ops(result):
    assert result["ok"] is True, result.get("error")
    return result["data"]["analysis"]


def test_sketchless_quoted_op_is_completed_by_the_one_repair(monkeypatch):
    result, calls = _run(monkeypatch, [_answer(_op()), _answer(_op(rule=_RULE))])
    analysis = _ops(result)
    assert len(calls) == 2
    assert "/detailed_operations/0: missing required 'rule'" in calls[1]
    op = analysis["detailed_operations"][0]
    assert op["grounded"] is True and op["rule"] == _RULE
    assert analysis["rule_questions"] == []


def test_still_sketchless_after_repair_is_asked_back_and_budget_is_one(monkeypatch):
    result, calls = _run(monkeypatch, [_answer(_op()), _answer(_op()), _answer(_op(rule=_RULE))])
    analysis = _ops(result)
    assert len(calls) == 2  # exactly ONE repair — the gate judges, no second loop
    assert analysis["detailed_operations"][0]["grounded"] is False
    assert [q["reasons"] for q in analysis["rule_questions"]] == [["rule_missing"]]


def test_schema_valid_first_answer_is_not_traded_for_an_invalid_repair(monkeypatch):
    result, calls = _run(monkeypatch, [_answer(_op()), {"summary": "thiếu domain"}])
    analysis = _ops(result)
    assert len(calls) == 2
    assert [q["reasons"] for q in analysis["rule_questions"]] == [["rule_missing"]]
    assert "analysis_repair: repaired output invalid — kept first" in result["security_events"]


def test_what_the_person_must_answer_is_not_sent_to_the_model(monkeypatch):
    unknown_col = _op(rule={**_RULE, "columns": ["Mã kho"]})          # column nobody wrote
    asked = _op(description="Bỏ dòng khác", open_question="Bỏ theo cột nào ạ?")
    result, calls = _run(monkeypatch, [_answer(unknown_col, asked)])
    analysis = _ops(result)
    assert len(calls) == 1
    assert sorted(r for q in analysis["rule_questions"] for r in q["reasons"]) == \
        ["column_unknown", "rule_missing"]


def test_unquoted_op_is_dropped_not_repaired(monkeypatch):
    result, calls = _run(monkeypatch, [_answer({"kind": "transform", "description": "Thêm",
                                                "quote": "chuẩn hoá toàn bộ dữ liệu"})])
    assert len(calls) == 1
    assert _ops(result)["detailed_operations"] == []


def test_gate_problems_are_located_in_schema_words_only():
    ops = [_op(rule={"type": "filter", "operator": "ne", "values": ["Hủy"]}),
           _op(rule={"type": "filter", "columns": ["Trạng thái"]}),
           _op(rule=_RULE),
           {"kind": "report", "description": "Tổng hợp", "quote": "gửi bảng tổng hợp"}]
    problems = gate_problems(_answer(*ops), _TEXT)
    assert problems == ["/detailed_operations/0/rule: missing required 'columns'",
                        "/detailed_operations/1/rule: missing required 'operator'"]
    assert not any("Hủy" in p or "Trạng" in p for p in problems)  # never the model's value
    assert gate_problems(None, _TEXT) == [] and gate_problems({}, _TEXT) == []


@pytest.fixture(autouse=True)
def _one_answer(monkeypatch):
    """These tests pin the contract of ONE answer (call + its one repair); the k-answer
    consensus over answers is pinned in ``test_teach_rec_r6i_consensus.py``."""
    import services.runtime.ai._analysis_consensus as consensus
    monkeypatch.setattr(consensus, "DEFAULT_SAMPLES", 1)
