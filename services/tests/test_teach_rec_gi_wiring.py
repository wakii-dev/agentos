"""Fix GI — the cross-owner requests of fixes GA / GB / GC (final measurement 3; spec
``teach-recorded-workflow-e2e`` R-2 / R-9, D-2).

* GC → ``team_compose``: a system the flow only WRITES to is dropped from the sources
  (``_compose_sources.drop_write_targets``) BEFORE the sample fold counts the acquiring
  sources — so the composed team has no read step on it and the upload stays the source;
* GA → ``team_compose``: ``analysis.rule_notes`` (a model's note on a rule that WAS built)
  reach the proposal as ``blocking: false`` cards;
* GA → ``_analysis_consensus``: the consensus ask is marked structurally
  (``question_by: consensus``) and the op gate holds it by that marker, never by its copy;
* GA / GB → consensus vote: aggregate items sharing a group-by are read as the ONE aggregate
  they compile to (``_rule_params.merged_aggregate`` — GB's merge), so answers that differ
  only in item layout agree instead of splitting into an ask.

Synthetic generic analyses (store revenue / warehouse words), pure — no network, no model.
Red when reverted: the ``drop_write_targets`` call in ``compose_team_from_analysis``; the
``rule_notes`` term of ``rule_questions``; the ``question_by`` stamp in ``_ask``; the
``merged_aggregate`` branch of ``_analysis_consensus._op_key``.
"""
from __future__ import annotations

import services.runtime.ai._analysis_consensus as cons
from services.runtime.ai._analysis_grounding import ground_analysis
from services.runtime.ai._op_grounding import (
    CONSENSUS_BY, NOTE_KEY, ground_operations, question_for,
)
from services.runtime.ai._rule_params import merged_aggregate
from services.runtime.ai.team_compose import compose_team_from_analysis

GROUNDED = {"version": 1, "period": None}
OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}
UPLOAD = {"name": "Danh sách đề xuất", "type": "file", "role": "input",
          "access_method": "upload", "filename": "de_xuat.xlsx"}


def _analysis(sources: list[dict], ops: list[dict], **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Tổng hợp số liệu",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops, **extra}


def _compose(analysis: dict) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    return result["data"]


# ── GC request: the write target leaves the sources before the sample fold ───────────


def test_a_written_portal_is_no_read_step_of_the_composed_team():
    portal = {"name": "Cổng đối tác", "type": "file", "role": "input",
              "access_method": "device_recording", "description": "Cổng nhập phiếu của đối tác"}
    analysis = _analysis(
        [UPLOAD, portal], [{"kind": "transform", "applies_to": "Danh sách đề xuất"}],
        grounding={**GROUNDED, "headers": [{"file": "de_xuat.xlsx", "instructed": False,
                                            "columns": ["Mã", "Số lượng"]}]},
        system_actions=[{"access_method": "device_recording", "name": "Gửi phiếu",
                         "description": "Bấm Gửi phiếu trên cổng đối tác"}])
    data = _compose(analysis)
    bound = [c.get("sources") for c in data["skills"] if c.get("sources")]
    assert ["Cổng đối tác"] not in bound              # no read step on the written portal
    assert ["Danh sách đề xuất"] in bound              # the upload is the source, not a sample
    assert not [q for q in data["rule_questions"] if q.get("reason") == "sample_not_source"]


# ── GA request 1: rule notes are non-blocking cards of the proposal ───────────────────

TEXT = ("Hằng tháng em tải file tồn kho từ cổng kho.\n"
        "Em cộng số lượng theo mã kho.\nXuất file kết quả cho em.")
AGG = {"type": "aggregate", "columns": ["Số lượng"], "function": "sum",
       "group_by": ["Mã kho"], "as": "Tổng số lượng"}


def test_a_note_on_a_built_rule_reaches_the_proposal_as_a_non_blocking_card():
    op = {"kind": "transform", "description": "Cộng số lượng theo mã kho",
          "quote": "Em cộng số lượng theo mã kho", "rule": dict(AGG)}
    echoed = question_for(op, {"code": "operator_missing"})     # a stray copy: released
    source = {"name": "Tồn kho", "type": "file", "role": "input", "access_method": "upload",
              "filename": "ton_kho.xlsx"}
    gated = ground_operations(_analysis([source], [{**op, "open_question": echoed}],
                                        grounding=dict(GROUNDED)), TEXT)[0]
    assert gated["detailed_operations"][0][NOTE_KEY] == echoed
    data = _compose(gated)
    assert data["rule_questions"] == [{"op_index": 0, "kind": "transform",
                                       "reason": "model_note", "blocking": False,
                                       "question": echoed, "rule": op["description"]}]
    built = [o["kind"] for s in data["skill_specs"] for o in s.get("operations") or []]
    assert "aggregate" in built                       # a note never holds the step


# ── GA request 2: the consensus ask is marked structurally ─────────────────────────────

V_TEXT = ("Hằng tháng em tải file doanh thu từ cổng bán hàng.\n"
          "Em cộng Doanh thu và Số đơn theo Mã cửa hàng.\n"
          "Xuất file kết quả cho em.")
V_QUOTE = "Em cộng Doanh thu và Số đơn theo Mã cửa hàng"


def _answer(**op_parts) -> dict:
    device = {"name": "Doanh thu", "type": "file", "role": "input",
              "access_method": "device_recording", "description": "Tải doanh thu"}
    ops = [{"kind": "fetch", "description": "tải",
            "quote": "em tải file doanh thu từ cổng bán hàng"},
           {"kind": "transform", "description": "cộng theo cửa hàng", "quote": V_QUOTE,
            **op_parts},
           {"kind": "report", "description": "xuất", "quote": "Xuất file kết quả cho em"}]
    return {"domain_detected": "finance", "confidence": 0.8, "summary": "Doanh thu",
            "data_sources": [device, {**OUT}], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops}


def _item(column: str, function: str = "sum", **extra) -> dict:
    return {"type": "aggregate", "columns": [column], "function": function, **extra}


GB = ["Mã cửa hàng"]
PER_MEASURE = _answer(params_sketch={"rules": [_item("Doanh thu", group_by=GB),
                                               _item("Số đơn", group_by=GB)]})
ONE_ITEM = _answer(rule={"type": "aggregate", "columns": ["Doanh thu", "Số đơn"],
                         "function": "sum", "group_by": GB})
SKETCH_GB = _answer(params_sketch={"group_by": GB, "rules": [_item("Doanh thu"),
                                                             _item("Số đơn")]})
OPERANDS = _answer(rule={"type": "aggregate", "group_by": GB, "values": [
    {"column": "Doanh thu", "function": "sum"}, {"column": "Số đơn", "function": "sum"}]})


def test_the_consensus_ask_carries_its_structural_marker_and_is_held():
    other = _answer(rule={"type": "aggregate", "columns": ["Doanh thu", "Số đơn"],
                          "function": "mean", "group_by": GB})
    out, stats = cons.consensus([ONE_ITEM, other], V_TEXT)              # 1:1 — a real split
    op = out["detailed_operations"][1]
    assert stats["asked"] == 1 and op["question_by"] == CONSENSUS_BY
    grounded, _ = ground_analysis(out, V_TEXT)
    held = grounded["detailed_operations"][1]
    assert held["grounded"] is False and held["question_by"] == CONSENSUS_BY
    assert [q["reasons"] for q in grounded["rule_questions"]] == [["consensus_split"]]


# ── GA request 3 / GB merge: one canonical aggregate before the vote ───────────────────


def test_equivalent_aggregate_layouts_compile_to_one_canonical_aggregate():
    merged = [merged_aggregate(a["detailed_operations"][1])
              for a in (PER_MEASURE, ONE_ITEM, SKETCH_GB, OPERANDS)]
    assert merged[0] is not None and all(m == merged[0] for m in merged)
    assert [a["field"] for a in merged[0]["aggregations"]] == ["Doanh thu", "Số đơn"]


def test_answers_differing_only_in_aggregate_layout_agree_in_the_vote():
    # three layouts, no two with the same item evidence: without the canonical read 1:1:1
    out, stats = cons.consensus([PER_MEASURE, ONE_ITEM, OPERANDS], V_TEXT)
    op = out["detailed_operations"][1]
    assert stats["asked"] == 0 and not op.get("open_question") and "question_by" not in op
    grounded, _ = ground_analysis(out, V_TEXT)
    assert grounded["rule_questions"] == []


def test_aggregates_that_really_differ_still_split():
    mean = _answer(rule={"type": "aggregate", "columns": ["Doanh thu", "Số đơn"],
                         "function": "mean", "group_by": GB})
    by_day = _answer(rule={"type": "aggregate", "columns": ["Doanh thu", "Số đơn"],
                           "function": "sum", "group_by": ["Ngày"]})
    _out, stats = cons.consensus([PER_MEASURE, mean, by_day], V_TEXT)    # 1:1:1
    assert stats["asked"] == 1
