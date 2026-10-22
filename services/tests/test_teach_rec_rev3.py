"""Senior review Pass 3 (spec ``teach-recorded-workflow-e2e`` R-7 / R-9) — silent-wrong guards.

* REV3-1 — ``_rule_evidence._inherit``: a part stated once at the ``params_sketch`` level
  reaches only an item whose type READS it (``PART_READERS``). A sketch-level group-by is
  never a filter's second column (column-vs-column compare nobody stated), a dedupe key
  or a derive operand.
* REV3-2 — ``_device_map.settle_iterate``: a list of ≥ 2 items is a fan-out whatever its
  label says; only a < 2-item iterate that reads as one period becomes the run period.
* REV3-4 — ``_compose_sources.drop_write_targets``: a source removed as a write target is
  recorded (``grounding.write_targets``) and shown as a ``blocking: false`` card.
* REV3-6 — ``eval.teach_compose_extract._clarify_source``: a ``blocking: false`` note is not
  "a question surfaced" (the golden's clarification check is not satisfied by a note).

Synthetic generic analyses (warehouse / partner-portal words), pure — no network, no model.
Each test is red when its fix is reverted.
"""
from __future__ import annotations

from services.runtime.ai._compose_sources import drop_write_targets, write_target_cards
from services.runtime.ai._device_map import settle_iterate
from services.runtime.ai._rule_evidence import rule_evidence
from services.runtime.ai._rule_params import compile_rule
from services.runtime.ai.eval.teach_compose_extract import _clarify_source
from services.runtime.ai.team_compose import compose_team_from_analysis

HEADER = ["Mã kho", "Số lượng", "Hạn mức"]


def _sketch(items: list[dict], **sketch) -> dict:
    return {"kind": "transform", "params_sketch": {"rules": items, **sketch}}


# ── REV3-1: a sketch-level part reaches only the items that read it ──────────────────────


def test_a_sketch_level_group_by_is_not_a_filters_second_column():
    # "giữ dòng Số lượng < …" with its operand missing: asked — never "Số lượng < Mã kho".
    op = _sketch([{"type": "filter", "columns": ["Số lượng"], "operator": "lt", "keep": True}],
                 group_by=["Mã kho"])
    assert compile_rule("transform", op, HEADER) is None
    assert rule_evidence(op)[0]["columns"] == ["Số lượng"]


def test_a_sketch_level_group_by_is_not_a_dedupe_key_nor_a_derive_operand():
    dedupe = _sketch([{"type": "dedupe"}], group_by=["Mã kho"])
    assert compile_rule("transform", dedupe, HEADER) == ("transform", {"rules": [{"type": "dedupe"}]})
    derive = _sketch([{"type": "derive", "columns": ["Số lượng"], "function": "mul",
                       "as": "Thành tiền"}], group_by=["Hạn mức"])
    assert compile_rule("transform", derive, HEADER) is None     # one operand: asked


def test_aggregate_items_still_inherit_the_sketch_level_parts():
    op = _sketch([{"type": "aggregate", "columns": ["Số lượng"], "as": "Tổng SL"},
                  {"columns": ["Hạn mức"], "function": "max", "as": "HM"}],
                 group_by=["Mã kho"], function="sum")
    kind, params = compile_rule("transform", op, HEADER)
    assert kind == "aggregate" and params["group_by"] == ["Mã kho"]
    assert [(a["field"], a["func"]) for a in params["aggregations"]] == [
        ("Số lượng", "sum"), ("Hạn mức", "max")]


# ── REV3-2: a ≥ 2-item list is a fan-out, whatever its label says ───────────────────────


def _dev(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy", **extra}


def _analysis(sources: list[dict], ops: list[dict] | None = None, **extra) -> dict:
    out = {"name": "Báo cáo", "type": "file", "role": "output", "format": "xlsx",
           "description": "File kết quả"}
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Tổng hợp tồn kho",
            "data_sources": [*sources, out], "business_rules": [], "decision_points": [],
            "human_gates": [], "grounding": {"version": 1, "period": None},
            "detailed_operations": ops if ops is not None else [
                {"kind": "transform", "description": "lọc"}], **extra}


def test_a_two_item_list_labelled_with_a_period_keeps_its_map():
    ds = _dev("Cổng kho", iterate={"key": "kho", "label": "Từng kho tháng trước",
                                   "values": [{"label": "Kho A", "value": "WH-A"},
                                              {"label": "Kho B", "value": "WH-B"}]})
    assert settle_iterate(ds) is ds
    result = compose_team_from_analysis(_analysis([ds]), name="Thử")
    assert result["ok"], result
    maps = [n for n in result["data"]["current_graph"]["nodes"] if n["type"] == "map"]
    assert len(maps) == 1


# ── REV3-4: a write target removed from the sources is recorded and shown ───────────────


def test_a_dropped_write_target_is_recorded_and_shown_as_a_non_blocking_card():
    upload = {"name": "Danh sách đề xuất", "type": "file", "role": "input",
              "access_method": "upload", "filename": "de_xuat.xlsx"}
    analysis = _analysis(
        [upload, _dev("Cổng đối tác")], [{"kind": "transform", "applies_to": "Danh sách đề xuất"}],
        system_actions=[{"access_method": "device_recording", "name": "Gửi phiếu",
                         "description": "Bấm Gửi phiếu trên cổng đối tác"}])
    dropped = drop_write_targets(analysis)
    assert dropped["grounding"]["write_targets"] == ["Cổng đối tác"]
    [card] = write_target_cards(dropped)
    assert card["blocking"] is False and card["kind"] == "write_target"
    assert "Cổng đối tác" in card["question"]
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    assert card in result["data"]["rule_questions"]


# ── REV3-6: a non-blocking note is not a question surfaced (golden scorer) ───────────────


def test_a_non_blocking_note_is_not_scored_as_a_question():
    note = {"op_index": None, "kind": "write_target", "reason": "write_target_not_source",
            "blocking": False, "question": "“Cổng” được hiểu là nơi ghi kết quả.", "rule": "Cổng"}
    asked = {"op_index": 0, "kind": "transform", "reason": "rule_not_executable",
             "question": "Cột nào?", "rule": "lọc"}
    assert _clarify_source({"team_proposal": {"rule_questions": [note]}}, None) is None
    assert _clarify_source({"team_proposal": {"rule_questions": [note, asked]}}, None) \
        == "team_proposal.rule_questions"
