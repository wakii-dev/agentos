"""Golden round 2 FI — the reshape parts of a rule are structured evidence end to end
(F2 requests 1–3; F1 request).

Red when removed:
* ``RULE_EVIDENCE_SCHEMA`` slots ``group_by`` / ``function`` / ``as`` / ``normalizers`` (enums =
  the compilers' own vocabularies) → the schema test fails (the model has no structured slot);
* ``_rule_evidence._from_mapping`` reading them → the evidence test fails, and the consensus
  key cannot tell "group by A, sum B" from "group by B, sum A" (two answers agree wrongly);
* ``compile_rule`` adopted by ``team_compose`` / ``_compose_sources`` → a ``transform`` analysis
  op whose rule is an aggregate / derive is ASKED instead of composed as its executor kind;
* ``_op_columns`` aggregate / derive_column models → the op after a reshape gets no header;
* the consensus notify split asks ``skill_labels.NOTIFY_CONFIRM_QUESTION`` (one copy).
Pure tests — no Postgres, no network, no model.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd

import services.runtime.ai._analysis_consensus as cons
from services.runtime.ai._job_analyzer_schema_parts import RULE_EVIDENCE_SCHEMA
from services.runtime.ai._op_columns import columns_after_op
from services.runtime.ai._op_grounding import ground_operations
from services.runtime.ai._rule_compilers import NORMALIZERS, RULE_FUNCTIONS
from services.runtime.ai._rule_evidence import rule_evidence
from services.runtime.ai.skill_labels import NOTIFY_CONFIRM_QUESTION
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.operations import OpContext, get
from services.runtime.operations.aggregate import _AGG_FUNCS
from services.runtime.specs.expr_engine import ExprEngine

WAREHOUSE = (Path(__file__).parent / "fixtures" / "teach_recorded" / "generic_warehouse"
             / "compose_analysis.json")
AGG_RULE = {"type": "aggregate", "group_by": ["Kho"], "columns": ["Lãi"], "function": "sum"}
DERIVE_RULE = {"type": "derive", "columns": ["Doanh thu", "Chi phí"], "function": "sub",
               "as": "Lãi"}


# ── schema slots (F2 request 1) ─────────────────────────────────────────────────────

def test_the_schema_has_a_structured_slot_for_every_reshape_part():
    props = RULE_EVIDENCE_SCHEMA["properties"]
    assert props["group_by"]["type"] == "array"
    assert set(props["function"]["enum"]) == set(RULE_FUNCTIONS)
    assert set(_AGG_FUNCS) <= set(props["function"]["enum"])
    assert {"add", "sub", "mul", "div", "concat"} <= set(props["function"]["enum"])
    assert props["as"]["type"] == "string"
    assert set(props["normalizers"]["items"]["enum"]) == set(NORMALIZERS)


def test_the_one_reader_carries_the_reshape_parts_and_never_grounds_the_output_name():
    ev, = rule_evidence({"kind": "transform", "rule": {**AGG_RULE, "as": "Tổng lãi"}})
    assert ev["group_by"] == ["Kho"] and ev["function"] == ["sum"]
    assert ev["as"] == ["Tổng lãi"] and "Tổng lãi" not in ev["columns"]
    ev, = rule_evidence({"kind": "transform", "rule": {
        "type": "normalize", "columns": ["Mã"], "normalizers": ["TRIM", "upper"]}})
    assert ev["normalizers"] == ["trim", "upper"]
    # a new column's name is not a column of the data: the rule is still grounded
    text = "Cộng lãi theo kho thành cột Tổng lãi"
    analysis = {"detailed_operations": [{
        "kind": "transform", "description": "cộng", "quote": "Cộng lãi theo kho",
        "rule": {**AGG_RULE, "as": "Tổng lãi"}}]}
    out, _ = ground_operations(analysis, text, headers=["Kho", "Lãi"])
    assert out["detailed_operations"][0]["grounded"] is True and out["rule_questions"] == []


# ── consensus key ───────────────────────────────────────────────────────────────────

TEXT = "Em tải bảng lãi.\nCộng lãi theo kho cho em.\nXuất file kết quả cho em."


def _answer(rule: dict | None, notify: dict | None = None) -> dict:
    out = {"domain_detected": "ops", "confidence": 0.8, "summary": "Lãi",
           "data_sources": [{"name": "Bảng", "type": "file", "role": "input",
                             "access_method": "upload", "description": "Bảng lãi"},
                            {"name": "Kết quả", "type": "file", "role": "output",
                             "description": "File"}],
           "business_rules": [], "decision_points": [], "human_gates": [],
           "detailed_operations": [
               {"kind": "fetch", "description": "tải", "quote": "Em tải bảng lãi"},
               {"kind": "transform", "description": "cộng", "quote": "Cộng lãi theo kho",
                "rule": rule},
               {"kind": "report", "description": "xuất", "quote": "Xuất file kết quả cho em"}]}
    if notify is not None:
        out["notify"] = notify
    return out


def test_answers_that_group_by_different_columns_do_not_agree():
    swapped = {"type": "aggregate", "group_by": ["Lãi"], "columns": ["Kho"], "function": "sum"}
    out, stats = cons.consensus([_answer(AGG_RULE), _answer(swapped)], TEXT)
    assert out["detailed_operations"][1]["open_question"] and stats["asked"] == 1
    out, _ = cons.consensus([_answer(AGG_RULE), _answer({**AGG_RULE, "function": "max"})], TEXT)
    assert out["detailed_operations"][1]["open_question"]
    out, _ = cons.consensus([_answer(AGG_RULE), _answer(dict(AGG_RULE))], TEXT)
    assert not out["detailed_operations"][1].get("open_question")


def test_a_split_notify_asks_the_one_labels_copy():
    ask = {"requested": True, "recipients": [], "quote": "gửi qua FPT Chat"}
    out, _ = cons.consensus([_answer(AGG_RULE, notify=ask), _answer(AGG_RULE)], TEXT)
    assert NOTIFY_CONFIRM_QUESTION in out["clarification_needed"]


# ── callers compile the rule into its executor kind (F2 request 2) ──────────────────

def _main_chain(*rules: dict) -> dict:
    return {"domain_detected": "ops", "summary": "x", "business_rules": [],
            "decision_points": [], "human_gates": [],
            "data_sources": [{"name": "Bảng", "type": "file", "role": "input",
                              "access_method": "upload"},
                             {"name": "Báo cáo", "type": "file", "role": "output",
                              "format": "xlsx"}],
            "detailed_operations": [
                {"kind": "transform", "description": f"bước {i}", "quote": f"bước số {i}",
                 "rule": r} for i, r in enumerate(rules)]}


def _rule_ops(data: dict) -> list[dict]:
    return [o for s in data["skill_specs"] for o in s.get("operations") or []
            if o["kind"] in ("transform", "aggregate", "derive_column")]


def test_main_chain_runs_a_derive_then_an_aggregate_as_their_executor_kinds():
    result = compose_team_from_analysis(_main_chain(DERIVE_RULE, AGG_RULE), name="t")
    assert result["ok"], result
    data = result["data"]
    ops = _rule_ops(data)
    assert [o["kind"] for o in ops] == ["derive_column", "aggregate"]
    assert [q for q in data["rule_questions"] if q.get("reason") == "rule_not_executable"] == []
    frame = pd.DataFrame({"Kho": ["A", "A", "B"], "Doanh thu": [10, 20, 5],
                          "Chi phí": [1, 2, 3]})
    for op in ops:
        params = {k: v for k, v in op["params"].items() if not k.endswith("_ref")}
        frame = asyncio.run(get(op["kind"])(params, frame, OpContext(expr=ExprEngine())))
    assert frame.to_dict("list") == {"Kho": ["A", "B"], "sum_Lãi": [27.0, 2.0]}
    build_workflow_definition(data["current_graph"], data["skill_specs"],
                              workflow_id="wf_fi", name="t")


def test_a_stream_preparation_aggregate_written_as_transform_composes_like_aggregate():
    analysis = json.loads(WAREHOUSE.read_text(encoding="utf-8"))
    as_transform = copy.deepcopy(analysis)
    op = next(o for o in as_transform["detailed_operations"] if o["kind"] == "aggregate")
    op["kind"] = "transform"                     # the analyzer's kind enum has no aggregate

    def prep(a: dict) -> tuple[list, list]:
        data = compose_team_from_analysis(a, name="t")["data"]
        kinds = [[o["kind"] for o in s["operations"]] for s in data["skill_specs"]
                 if "prep" in s["skill_id"]]
        return kinds, [q for q in data["rule_questions"]
                       if q.get("reason") == "rule_not_executable"]

    kinds, asked = prep(as_transform)
    assert asked == [] and ["transform", "aggregate"] in kinds
    assert kinds == prep(analysis)[0]


# ── exact columns after a reshape (F2 request 3) ────────────────────────────────────

def test_columns_after_an_aggregate_and_a_derive_are_exact():
    agg = {"kind": "aggregate", "params": {"group_by": ["Kho"], "aggregations": [
        {"field": "Lãi", "func": "sum", "as": "Tổng"}]}}
    assert columns_after_op(agg, [["Kho", "Lãi", "Ghi chú"]]) == ["Kho", "Tổng"]
    bad = {"kind": "aggregate", "params": {"group_by": ["Kho"], "aggregations": [
        {"field": "Không có", "func": "sum", "as": "Tổng"}]}}
    assert columns_after_op(bad, [["Kho", "Lãi"]]) is None
    collide = {"kind": "aggregate", "params": {"group_by": ["Kho"], "aggregations": [
        {"field": "Lãi", "func": "sum", "as": "Kho"}]}}
    assert columns_after_op(collide, [["Kho", "Lãi"]]) is None
    derive = {"kind": "derive_column", "params": {"derivations": [
        {"as": "Lãi", "expr": "a - b"}, {"as": "Doanh thu", "expr": "a"}]}}
    assert columns_after_op(derive, [["Doanh thu", "Chi phí"]]) == [
        "Doanh thu", "Chi phí", "Lãi"]
    assert columns_after_op({"kind": "derive_column", "params": {"derivations": [
        {"expr": "a"}]}}, [["a"]]) is None
