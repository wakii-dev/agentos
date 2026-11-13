"""Golden round 2 · R2-Y — the op grounding gate (spec ``teach-recorded-workflow-e2e`` R-2 /
R-9; cause groups G4 "ambiguous rule still becomes an op" and "extra steps nobody asked for").

Synthetic, generic analyses (warehouse / HR / sales words); pure tests — no network, no model.

Red when removed (each verified by reverting the named fix in place):
* ``_analysis_grounding.ground_analysis`` → ``ground_operations`` call: unquoted / invented ops
  are composed, a vague rule is built, ``rule_questions`` is empty;
* ``_op_grounding.rule_issues`` (column / operator / value checks): a rule with no column, an
  invented threshold or a column nobody wrote becomes an op;
* ``_op_grounding.fold`` diacritics folding: "hóa đơn hủy" no longer matches "hoá đơn huỷ";
* ``_op_grounding._numbers``: "1.000 đ" / "1,5 triệu" no longer ground 1000 / 1500000;
* ``job_analyzer._OUTPUT_SCHEMA`` quote/rule tolerance: an op without ``quote`` or with an
  off-vocabulary ``rule`` makes the analysis 503 (``INVALID_ANALYSIS_OUTPUT``);
* ``_job_analyzer_output.repair_shape`` quote/rule slips: a non-string quote fails validation;
* ``prior=`` in ``chat_requirement_change.prepare_analysis``: a chat turn drops verified ops
  whose quote came from text the chat cannot see;
* ``regate_rule_ops``: sample headers neither release a gate-held rule nor hold a rule on a
  missing column.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.ai._analysis_grounding import ground_analysis
from services.runtime.ai._job_analyzer_output import repair_shape
from services.runtime.ai._op_grounding import (
    fold,
    ground_operations,
    quote_in_text,
    regate_rule_ops,
)

TEXT = ("Cuối tuần em tải file tồn kho từ phần mềm kho, bỏ các mặt hàng có trạng thái Ngừng "
        "kinh doanh, lọc các dòng lạ, báo những mã có số lượng lệch quá 1.000 cái so với sổ "
        "kho, đơn quá hạn thì đánh dấu, rồi xuất file chênh lệch.\n"
        "File mẫu đính kèm (dòng tiêu đề):\n"
        "- ton_kho.csv: Mã hàng | Tên hàng | Trạng thái | Số lượng | Ngày hẹn | Ghi chú")


def _op(kind: str, quote: str | None, desc: str = "", **extra) -> dict:
    op = {"kind": kind, "description": desc or kind, **extra}
    if quote is not None:
        op["quote"] = quote
    return op


def _filter(column: str | None, operator: str | None, *values: str) -> dict:
    rule: dict = {"type": "filter", "columns": [column] if column else []}
    if operator:
        rule["operator"] = operator
    if values:
        rule["values"] = list(values)
    return rule


def _analysis(ops: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.8, "summary": "Đối chiếu tồn kho",
            "data_sources": [{"name": "Tồn kho", "type": "file", "role": "input",
                              "access_method": "upload", "description": "File tồn kho"},
                             {"name": "Kết quả", "type": "file", "role": "output",
                              "format": "xlsx", "description": "File chênh lệch"}],
            "business_rules": [], "decision_points": [], "human_gates": [],
            "detailed_operations": ops, **extra}


# ── 1. Evidence: every op carries the person's words ────────────────────────


def test_quote_is_a_normalised_substring_of_the_text():
    assert quote_in_text("bỏ các mặt hàng có trạng thái ngừng kinh doanh", TEXT)
    assert quote_in_text("Bỏ các mặt hàng — có trạng thái “Ngừng kinh doanh”!", TEXT)
    assert quote_in_text("tải file tồn kho … xuất file chênh lệch", TEXT)   # segments
    assert fold("hóa đơn hủy") == fold("hoá đơn huỷ")                       # diacritics
    assert not quote_in_text("chuẩn hoá mã hàng", TEXT)                     # invented
    assert not quote_in_text("kho bỏ tải", TEXT)                           # reordered words
    assert not quote_in_text("", TEXT)


def test_ops_without_the_persons_words_are_dropped_and_counted():
    ops = [_op("fetch", "tải file tồn kho"),
           _op("transform", None, "chuẩn hoá mã hàng"),                     # no quote
           _op("detect", "kiểm tra dữ liệu bất thường"),                    # not in the text
           _op("transform", "tồn"),                                         # not a phrase
           _op("report", "xuất file chênh lệch")]
    out, events = ground_operations(_analysis(ops), TEXT)
    assert [o["kind"] for o in out["detailed_operations"]] == ["fetch", "report"]
    assert all(o["grounded"] is True for o in out["detailed_operations"])
    stats = out["grounding"]["ops"]
    assert stats["sketched"] == 5 and stats["kept"] == 2 and stats["held"] == 0
    assert [(d["index"], d["reason"]) for d in stats["dropped"]] == [
        (1, "quote_missing"), (2, "quote_not_in_text"), (3, "quote_not_in_text")]
    assert events and "chuẩn" not in " ".join(events)   # counts only, no user text


# ── 2. Rule parameters: concrete ⇒ op, vague ⇒ asked back (R-9) ─────────────


def test_a_concrete_rule_is_grounded():
    ops = [_op("transform", "bỏ các mặt hàng có trạng thái Ngừng kinh doanh",
               rule=_filter("Trạng thái", "ne", "Ngừng kinh doanh")),
           _op("detect", "số lượng lệch quá 1.000 cái",
               rule={"type": "flag", "columns": ["Số lượng"], "operator": "gt",
                     "values": ["1000"]}),
           _op("detect", "đơn quá hạn thì đánh dấu",
               rule={"type": "flag", "columns": ["Ngày hẹn"], "operator": "lt",
                     "values": ["RUN_DATE"]}),
           _op("transform", "bỏ các mặt hàng có trạng thái",          # no rule, sketch only
               params_sketch={"rules": [{"type": "x", "column": "Trạng thái", "op": "is_empty"}]})]
    out, _ = ground_operations(_analysis(ops), TEXT)
    assert [o["grounded"] for o in out["detailed_operations"]] == [True] * 4
    assert out["rule_questions"] == []


@pytest.mark.parametrize("rule, reason", [
    ({"type": "filter", "columns": []}, "column_missing"),                    # no column
    (_filter("Ghi chú", None), "operator_missing"),                            # no comparison
    (_filter("Ghi chú", "eq"), "value_missing"),                               # no value
    (_filter("Số lượng", "gt", "500"), "value_not_literal"),                   # invented value
    (_filter("Mức độ nghiêm trọng", "eq", "lạ"), "column_unknown"),            # column nobody wrote
    (None, "rule_missing"),                                                    # no evidence at all
])
def test_an_ungrounded_rule_is_held_and_asked(rule, reason):
    op = _op("transform", "lọc các dòng lạ", "Lọc dòng lạ")
    if rule is not None:
        op["rule"] = rule
    out, events = ground_operations(_analysis([_op("fetch", "tải file tồn kho"), op]), TEXT)
    held = out["detailed_operations"][1]
    assert held["grounded"] is False and held["question_by"] == "gate"
    assert reason in [i["code"] for i in held["grounding_issues"]]
    assert held["open_question"].startswith("Quy tắc “lọc các dòng lạ”")
    assert out["rule_questions"] == [{
        "op_index": 1, "kind": "transform", "question": held["open_question"],
        "rule": "Lọc dòng lạ", "reasons": [i["code"] for i in held["grounding_issues"]]}]
    assert out["grounding"]["ops"]["held"] == 1 and any("asked back" in e for e in events)


def test_the_models_own_question_holds_even_a_grounded_rule():
    op = _op("transform", "bỏ các mặt hàng có trạng thái Ngừng kinh doanh",
             rule=_filter("Trạng thái", "ne", "Ngừng kinh doanh"),
             open_question="Bỏ cả hàng tạm ngừng không?")
    held = ground_operations(_analysis([op]), TEXT)[0]["detailed_operations"][0]
    assert held["grounded"] is False and held["question_by"] == "model"
    assert held["open_question"] == "Bỏ cả hàng tạm ngừng không?"


def test_numbers_are_compared_as_numbers():
    text = "Báo các dòng chênh trên 1,5 triệu hoặc lệch quá 1.000 đ, giảm 5% thì bỏ."
    for value in ("1500000", "1.500.000", "1000", "0.05"):
        op = _op("detect", text[:-1], rule={"type": "flag", "columns": ["amount_diff"],
                                             "operator": "gt", "values": [value]})
        assert ground_operations(_analysis([op]), text)[0]["detailed_operations"][0][
            "grounded"] is True, value
    op = _op("detect", text[:-1], rule={"type": "flag", "columns": ["amount_diff"],
                                         "operator": "gt", "values": ["2000"]})
    assert ground_operations(_analysis([op]), text)[0]["detailed_operations"][0][
        "grounded"] is False


def test_sample_headers_are_definitive_at_compose_time():
    text = "Bỏ đơn huỷ rồi lọc đơn của khách VIP."
    ops = [_op("transform", "Bỏ đơn huỷ", rule=_filter("Trạng thái", "eq", "huỷ")),
           _op("transform", "lọc đơn của khách VIP", rule=_filter("Hạng khách", "eq", "VIP")),
           _op("transform", "lọc đơn của khách VIP", rule=_filter("Ghi chú", "contains", "VIP"),
               open_question="VIP theo hạng hay theo doanh số?")]
    analysis, _ = ground_operations(_analysis(ops), text)
    # Analysis time: no header in the text → the columns are not grounded → asked.
    assert [o["grounded"] for o in analysis["detailed_operations"]] == [False, False, False]
    rows = [{"Trạng thái": "Huỷ", "Hạng": "Vàng"}, {"Trạng thái": "Đã giao", "Hạng": "VIP"}]
    out = regate_rule_ops(analysis, headers=["Mã đơn", "Trạng thái", "Hạng", "Ghi chú"],
                          rows=rows)
    first, second, third = out["detailed_operations"]
    assert first["grounded"] is True and "open_question" not in first   # released
    assert second["grounded"] is False                                   # still unknown column
    assert third["question_by"] == "model" and third["grounded"] is False
    assert [q["op_index"] for q in out["rule_questions"]] == [1, 2]
    # A legacy (unstamped) analysis is never touched.
    legacy = _analysis(copy.deepcopy(ops))
    assert regate_rule_ops(legacy, headers=["x"]) is legacy


# ── 3. The analyzer boundary (one mechanism, never a 503) ───────────────────


def _fake_llm(monkeypatch, output: dict) -> list[int]:
    import services.runtime.ai.job_analyzer as ja

    calls: list[int] = []
    monkeypatch.setenv("LLM_MOCK", "0")
    monkeypatch.setattr(ja, "_call_llm",
                        lambda *a, **k: calls.append(1) or copy.deepcopy(output))
    return calls


def test_analyzer_drops_unasked_ops_and_asks_vague_rules(monkeypatch):
    import services.runtime.ai.job_analyzer as ja

    calls = _fake_llm(monkeypatch, _analysis([
        _op("fetch", "tải file tồn kho"),
        _op("transform", "bỏ các mặt hàng có trạng thái Ngừng kinh doanh",
            rule=_filter("Trạng thái", "ne", "Ngừng kinh doanh")),
        _op("transform", "lọc các dòng lạ", "Lọc dòng lạ",
            rule={"type": "drop_rows_by_condition", "columns": []}),      # off-vocabulary
        _op("detect", None, "Kiểm tra trùng mã"),                           # nobody asked
        _op("report", 42, "Xuất file"),                                     # quote slip
    ]))
    result = ja.analyze_requirement(TEXT, llm=object(), mock=False)
    assert result["ok"] is True, result
    # Unquoted ops never ask for a repair; the QUOTED rule without a column gets the ONE
    # repair turn (R6a) — the fake repeats itself, so the gate still asks the person.
    assert len(calls) == 2
    analysis = result["data"]["analysis"]
    assert [(o["kind"], o["grounded"]) for o in analysis["detailed_operations"]] == [
        ("fetch", True), ("transform", True), ("transform", False)]
    assert [q["rule"] for q in analysis["rule_questions"]] == ["Lọc dòng lạ"]
    assert len(analysis["grounding"]["ops"]["dropped"]) == 2
    assert any("quote: wrong type" in e for e in result["security_events"])
    # The rule heuristic (mock) is a deterministic reading of the text: not gated.
    assert "rule_questions" not in ja.analyze_requirement(TEXT, mock=True)["data"]["analysis"]


def test_shape_slips_on_evidence_are_repaired_not_refused():
    raw = {"detailed_operations": [{"kind": "transform", "quote": ["x"], "rule": "filter"},
                                   {"kind": "report", "quote": "xuất file"}]}
    out, fixed = repair_shape(raw)
    assert out["detailed_operations"] == [{"kind": "transform"},
                                          {"kind": "report", "quote": "xuất file"}]
    assert len(fixed) == 2


def test_the_composer_asks_instead_of_building_a_held_rule(monkeypatch):
    from services.runtime.ai.team_compose import compose_team_from_analysis

    grounded, _ = ground_analysis(_analysis([
        _op("fetch", "tải file tồn kho"),
        _op("transform", "lọc các dòng lạ", "Lọc dòng lạ", rule={"type": "filter"}),
        _op("report", "xuất file chênh lệch")]), TEXT)
    result = compose_team_from_analysis(grounded, name="Thử")
    assert result["ok"], result
    data = result["data"]
    assert [q["rule"] for q in data["rule_questions"]] == ["Lọc dòng lạ"]
    kinds = [str(s.get("skill_type")) for s in data["skills"]]
    assert "transform" not in kinds, kinds


# ── 4. Chat turns keep verified ops (their quote may be in an uploaded document) ──


def test_a_chat_turn_keeps_verified_ops_and_regrounds_new_ones(monkeypatch):
    import services.api.routes_teams as rt
    from services.runtime.ai.chat_requirement_change import prepare_analysis

    monkeypatch.setattr(rt, "_detect_required_sessions", lambda *a, **k: [])
    document_text = TEXT   # the uploaded requirement document — not visible to the chat turn
    snapshot, _ = ground_analysis(_analysis([
        _op("fetch", "tải file tồn kho"),
        _op("transform", "bỏ các mặt hàng có trạng thái Ngừng kinh doanh",
            rule=_filter("Trạng thái", "ne", "Ngừng kinh doanh")),
    ]), document_text)
    refined = copy.deepcopy(snapshot)
    refined["detailed_operations"][1].pop("quote")       # the model dropped the quote
    refined["detailed_operations"].append(
        _op("detect", "báo mã có số lượng âm", rule={"type": "flag", "columns": ["Số lượng"],
                                                     "operator": "lt", "values": ["0"]}))
    refined["detailed_operations"].append(_op("transform", "gộp theo nhóm hàng"))
    sess = {"analysis": snapshot, "typed_description": "",
            "chat_history": [{"role": "user", "content": "Thêm: báo mã có số lượng âm"}]}
    out, error = prepare_analysis({"analysis": refined}, sess, "t1", "và báo luôn nhé",
                                  ("data_sources",))
    assert error is None
    kinds = [(o["kind"], o["grounded"]) for o in out["detailed_operations"]]
    # fetch + cleaning kept (verified before; the quote is lent back), the new check is in
    # the chat words but "0" is not → asked; the invented grouping is dropped.
    assert kinds == [("fetch", True), ("transform", True), ("detect", False)]
    assert out["detailed_operations"][1]["quote"].startswith("bỏ các mặt hàng")
    assert out["grounding"]["ops"]["dropped"][0]["reason"] == "quote_not_in_text"


@pytest.mark.parametrize("name", ["compose_analysis.json",
                                  "generic_warehouse/compose_analysis.json"])
def test_fixture_doubles_quote_their_own_description(name):
    """The lane doubles stay truthful: every op quotes the fixture's own description."""
    import json
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "teach_recorded" / name
    double = json.loads(path.read_text(encoding="utf-8"))
    assert all(quote_in_text(op.get("quote"), double["_description"])
               for op in double["detailed_operations"])


@pytest.fixture(autouse=True)
def _one_answer(monkeypatch):
    """These tests pin the contract of ONE answer (call + its one repair); the k-answer
    consensus over answers is pinned in ``test_teach_rec_r6i_consensus.py``."""
    import services.runtime.ai._analysis_consensus as consensus
    monkeypatch.setattr(consensus, "DEFAULT_SAMPLES", 1)
