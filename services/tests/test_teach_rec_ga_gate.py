"""Fix GA — final measurement 3 groups S1 + R1 (spec ``teach-recorded-workflow-e2e`` R-2 /
R-9, D-2).

* S1 — a pasted sample header is the columns of a declared source even when the model names
  the sample file only in the source's DESCRIPTION (``_sample_sources._names_file`` reads
  every field through ``_text_provenance.file_tokens``), never a second source to merge;
* R1 — a model's ``open_question`` on a rule op holds it only for a reason of the gate's
  own (incomplete / ungrounded, not compilable, or the question names a part the rule
  lacks); a complete, grounded, compilable rule with a stray question is released and the
  question kept as a non-blocking ``note`` (``analysis.rule_notes``) — at analysis time
  (``ground_operations``) and with the definitive header (``regate_rule_ops``).

Synthetic, generic analyses (warehouse / HR words); pure tests — no network, no model.
Red when reverted (each verified by restoring the HEAD code in place):
* ``_sample_sources._names_file`` file-token branch → the sample stays a source (S1 tests);
* ``_op_grounding.ground_operations`` step 2b → the stray question holds the rule;
* ``_op_grounding.regate_rule_ops`` step 2b branch → a model-only hold is never re-decided;
* ``_model_question_holds`` consensus marker (``question_by``) → a split vote is released by the
  representative.
"""
from __future__ import annotations

import pytest

from services.runtime.ai._compose_sources import hold_open_questions
from services.runtime.ai._op_grounding import (
    CONSENSUS_BY,
    NOTE_KEY,
    ground_operations,
    question_for,
    regate_rule_ops,
)
from services.runtime.ai._sample_sources import fold_sample_sources
from services.runtime.ai._text_provenance import file_tokens
from services.runtime.ai.team_compose import compose_team_from_analysis

GROUNDED = {"version": 1, "period": None}
OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _analysis(sources: list[dict], ops: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kho",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops, **extra}


# ── S1: the sample is matched by the FILE it declares, in any field ─────────

DEV = {"name": "Cổng nhân sự nội bộ", "type": "file", "role": "input",
       "access_method": "device_recording", "description": "Tải danh sách nhân viên trên máy"}


def _upload(description: str, name: str = "File danh sách nhân viên mẫu") -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "upload",
            "description": description}


def _sample_case(upload: dict, **header) -> dict:
    return _analysis(
        [DEV, upload],
        [{"kind": "fetch", "description": "tải danh sách"},
         {"kind": "transform", "description": "giữ nhân viên đang làm"},
         {"kind": "report", "description": "xuất file"}],
        grounding={**GROUNDED, "headers": [{"file": "nhan_vien.xlsx",
                                            "columns": ["Mã NV", "Họ tên", "Trạng thái"],
                                            "instructed": False, **header}]})


def test_file_tokens_reads_file_names_not_numbers():
    assert file_tokens("Mẫu cột (nhan_vien.xlsx), xem thêm Bảng-kê.2026.CSV") == [
        "nhan_vien.xlsx", "bảng-kê.2026.csv"]
    assert file_tokens("lệch 1.25 hoặc 3.5 triệu, bản v1.2") == []


def test_a_sample_named_only_in_a_description_is_folded_into_the_declared_source():
    case = _sample_case(_upload("Danh sách nhân viên mẫu (nhan_vien.xlsx)."))
    folded, questions = fold_sample_sources(case)
    inputs = [d for d in folded["data_sources"] if d.get("role") != "output"]
    assert [d["name"] for d in inputs] == [DEV["name"]]
    assert inputs[0]["columns"] == ["Mã NV", "Họ tên", "Trạng thái"]
    assert "nhan_vien.xlsx" in inputs[0]["sample_names"]
    assert [(q["kind"], q["reason"]) for q in questions] == [("sample_source", "sample_not_source")]
    result = compose_team_from_analysis(case, name="Thử")
    assert result["ok"], result
    types = [n["type"] for n in result["data"]["current_graph"]["nodes"]]
    assert types.count("form_upload") == 0 and types.count("fetch") == 1
    assert not any("merge" in s["skill_id"] for s in result["data"]["skill_specs"])


@pytest.mark.parametrize("upload, header", [
    (_upload("Bảng lương tháng (bang_luong.xlsx)."), {}),           # another file
    (_upload("Danh sách nhân viên mẫu (nhan_vien.xlsx)."), {"instructed": True}),  # said
    (_upload("Hồ sơ theo nhan_vien bản in", name="Hồ sơ"), {}),     # no file token
])
def test_a_source_declaring_another_or_an_instructed_file_stays_a_source(upload, header):
    folded, questions = fold_sample_sources(_sample_case(upload, **header))
    assert len([d for d in folded["data_sources"] if d.get("role") != "output"]) == 2
    assert questions == []


# ── R1: a model question holds a rule only for the gate's own reason ─────────

TEXT = ("Cuối tháng em tải file xuất nhập kho, cộng số lượng theo mã kho, sắp xếp theo mã "
        "kho rồi xuất báo cáo.\n"
        "- xuat_nhap.xlsx: Mã kho | Tên kho | Mã hàng | Số lượng | Ghi chú")
QUOTE = "cộng số lượng theo mã kho"
AGG = {"type": "aggregate", "columns": ["Số lượng"], "function": "sum",
       "group_by": ["Mã kho"], "as": "Tổng số lượng"}


def _rule_op(question: str, rule: dict | None = None, quote: str = QUOTE) -> dict:
    return {"kind": "transform", "description": "Cộng số lượng theo mã kho", "quote": quote,
            "rule": dict(rule or AGG), "open_question": question}


def _gate(op: dict) -> dict:
    return ground_operations(_analysis([], [op]), TEXT)[0]


def test_a_stray_question_on_a_complete_compilable_rule_is_a_note_not_a_hold():
    echoed = question_for(_rule_op(""), {"code": "operator_missing"})  # a turn echoed it
    out = _gate(_rule_op(echoed))
    op = out["detailed_operations"][0]
    assert op["grounded"] is True and "open_question" not in op
    assert op[NOTE_KEY] == echoed
    assert out["rule_questions"] == []
    assert out["rule_notes"] == [{"op_index": 0, "kind": "transform", "reason": "model_note",
                                  "blocking": False, "question": echoed,
                                  "rule": "Cộng số lượng theo mã kho"}]
    assert out["grounding"]["ops"]["noted"] == 1 and out["grounding"]["ops"]["held"] == 0
    held, kept = hold_open_questions(out)                  # the composer builds it
    assert held == [] and kept["detailed_operations"] == out["detailed_operations"]


@pytest.mark.parametrize("question", [
    "Có cộng cả hàng trả lại không?",                      # words of its own: a new part
    "Quy tắc “cộng số lượng”",                             # a quoted term the rule lacks
    "Quy tắc “cộng số lượng theo mã kho” áp lên cột nào của dữ liệu 2?",   # a new number
])
def test_a_question_naming_a_part_the_rule_lacks_still_holds(question):
    op = _gate(_rule_op(question))["detailed_operations"][0]
    assert op["grounded"] is False and op["question_by"] == "model"
    assert op["open_question"] == question and NOTE_KEY not in op


def test_a_consensus_split_ask_on_a_complete_rule_still_holds():
    # The k-sample vote split on this rule (``_analysis_consensus._ask`` stamps
    # ``question_by: consensus``): never the vote. Its description shares every word of the
    # generic copy, so only the structural marker (not the vocabulary check) can hold it.
    base = {**_rule_op(""), "description": "Cụ thể là lọc / đổi cột nào, theo giá trị nào"}
    split = question_for(base, {"code": "consensus_split"})
    op = _gate({**base, "open_question": split, "question_by": CONSENSUS_BY}
               )["detailed_operations"][0]
    assert op["grounded"] is False and op["open_question"] == split and NOTE_KEY not in op
    assert op["question_by"] == CONSENSUS_BY
    assert op["grounding_issues"] == [{"code": "consensus_split"}]


def test_an_uncompilable_or_incomplete_rule_with_a_question_still_holds():
    echoed = question_for(_rule_op(""), {"code": "column_missing"})
    sort = _gate(_rule_op(echoed, {"type": "sort", "columns": ["Mã kho"]},
                          quote="sắp xếp theo mã kho"))
    assert sort["detailed_operations"][0]["grounded"] is False      # no executor for sort
    bare = _gate(_rule_op(echoed, {"type": "aggregate", "columns": []}))
    assert bare["detailed_operations"][0]["grounded"] is False      # step 2 issue
    assert {q["op_index"] for q in sort["rule_questions"] + bare["rule_questions"]} == {0}


def _held_by_model(question: str) -> dict:
    op = {**_rule_op(question), "grounded": False, "question_by": "model",
          "grounding_issues": [{"code": "open_question"}]}
    return _analysis([], [op], grounding={**GROUNDED, "ops": {"version": 1}})


def test_the_sample_header_re_decides_a_hold_made_only_by_a_stray_question():
    echoed = question_for(_rule_op(""), {"code": "operator_missing"})
    out = regate_rule_ops(_held_by_model(echoed), headers=["Mã kho", "Tên kho", "Số lượng"])
    op = out["detailed_operations"][0]
    assert op["grounded"] is True and op[NOTE_KEY] == echoed and "open_question" not in op
    assert out["rule_questions"] == [] and [n["reason"] for n in out["rule_notes"]] == [
        "model_note"]
    asked = regate_rule_ops(_held_by_model("Cộng theo cả Tên kho không?"),
                            headers=["Mã kho", "Tên kho", "Số lượng"])
    assert asked["detailed_operations"][0]["grounded"] is False
    assert [q["op_index"] for q in asked["rule_questions"]] == [0] and asked["rule_notes"] == []


def test_clip_quote_keeps_the_suggestion_and_cuts_on_a_word_boundary():
    """cowork-teach-ux-3 R-A4: một quy tắc dài không được cắt cụt mất vế gợi ý,
    và trích phải cắt theo RANH GIỚI TỪ (không giữa chữ). RED khi hạ _QUOTE_CHARS
    về 120 hoặc bỏ cắt-theo-từ."""
    from services.runtime.ai._op_grounding import _QUOTE_CHARS, question_for
    from services.runtime.ai._text_provenance import clip_on_word_boundary

    long_rule = (
        "Duyệt qua từng nhân viên và từng ngày trong tuần, đối chiếu giá trị ca "
        "làm việc trong ô để chuyển đổi thành Mã ca hệ thống theo quy tắc rất dài "
    ) * 3
    clipped = clip_on_word_boundary(long_rule, _QUOTE_CHARS)
    assert len(clipped) <= _QUOTE_CHARS + 1  # +1 cho dấu '…'
    assert clipped.endswith("…")
    assert not clipped.endswith(" …")  # đã trim khoảng trắng trước khi thêm '…'
    # Vế gợi ý sau quote KHÔNG bị mất dù quote bị cắt.
    q = question_for({"quote": long_rule}, {"code": "column_unknown", "column": "Mã nhân viên"})
    assert q.endswith("anh chị muốn áp lên cột nào?")
    # Quote ngắn giữ nguyên, không thêm '…'.
    assert clip_on_word_boundary("Lọc dòng có số tiền > 0", _QUOTE_CHARS) == "Lọc dòng có số tiền > 0"
