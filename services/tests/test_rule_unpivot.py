"""Spec ``teach-unpivot-honest-build`` R-1 — the classic analysis lane builds a wide → long
reshape (``unpivot``) through the SAME executor the intake lane uses
(``operations/unpivot.py``), never a per-case step.

Synthetic, generic data (a wide table whose columns each hold one dated value). Pure tests —
no network, no model. Red when removed:

* ``_rule_evidence.RULE_REQUIREMENTS["unpivot"]`` → the schema enum has no ``unpivot`` and
  the grounding gate cannot judge its identifier columns;
* ``_rule_evidence`` ``value_columns`` / ``var_name`` / ``value_name`` reading +
  ``CREATE_KEYS`` → the compiled op loses its names / a later rule on a created column is
  held as ``column_unknown``;
* ``_rule_compilers._unpivot`` → the rule is not compiled and the step is left out of the
  team (asked as "chưa dựng được");
* ``_op_columns._unpivot_output_columns`` → the columns after the reshape are unknown;
* ``_job_analyzer_schema_parts`` ``value_columns`` / ``var_name`` / ``value_name`` → a
  model cannot write the reshape's parts.
"""
from __future__ import annotations

import asyncio

import jsonschema
import pandas as pd

from services.runtime.ai._job_analyzer_schema_parts import RULE_EVIDENCE_SCHEMA
from services.runtime.ai._op_columns import columns_after_op
from services.runtime.ai._op_grounding import RULE_TYPES, created_columns, regate_rule_ops
from services.runtime.ai._rule_params import compile_rule
from services.runtime.ai.sample_source_binding import UploadedSample
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.operations import OpContext, get
from services.runtime.specs.expr_engine import ExprEngine

HEADER = ["Mã NV", "Họ tên", "T2 06/07/2026", "T3 07/07/2026"]
RULE = {"type": "unpivot", "columns": ["mã nv", "họ tên"], "var_name": "Ngày",
        "value_name": "Giá trị"}


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"Mã NV": ["A1", "B2"], "Họ tên": ["An", "Bình"],
                         "T2 06/07/2026": ["X", None], "T3 07/07/2026": ["Y", "Z"]})


def _op(rule: dict, **extra) -> dict:
    return {"kind": "transform", "description": "Chuyển bảng ngang sang dọc",
            "quote": "mỗi ngày một dòng", "rule": rule, **extra}


def _run(kind: str, params: dict) -> pd.DataFrame:
    return asyncio.run(get(kind)(params, _frame(), OpContext(expr=ExprEngine())))


# ── vocabulary ───────────────────────────────────────────────────────────────────────────

def test_the_schema_accepts_an_unpivot_rule_with_its_parts():
    assert "unpivot" in RULE_TYPES
    jsonschema.validate({**RULE, "value_columns": ["T2 06/07/2026"]}, RULE_EVIDENCE_SCHEMA)
    for part in ("value_columns", "var_name", "value_name"):
        assert part in RULE_EVIDENCE_SCHEMA["properties"]


def test_the_two_created_columns_are_known_as_created():
    assert set(created_columns(_op(RULE))) == {"Ngày", "Giá trị"}


# ── compile + run on the real executor ───────────────────────────────────────────────────

def test_an_unpivot_rule_compiles_to_the_unpivot_op_and_runs():
    kind, params = compile_rule("transform", _op(RULE), HEADER)
    assert kind == "unpivot"
    assert params == {"id_vars": ["Mã NV", "Họ tên"], "var_name": "Ngày",
                      "value_name": "Giá trị", "dropna": True}    # header spelling
    out = _run(kind, params)
    assert list(out.columns) == ["Mã NV", "Họ tên", "Ngày", "Giá trị"]
    assert out[["Mã NV", "Ngày", "Giá trị"]].to_dict("list") == {
        "Mã NV": ["A1", "A1", "B2"],
        "Ngày": ["T2 06/07/2026", "T3 07/07/2026", "T3 07/07/2026"],
        "Giá trị": ["X", "Y", "Z"]}                               # blank cell dropped


def test_listed_value_columns_compile_and_a_placeholder_means_every_other_column():
    _, listed = compile_rule("transform", _op({**RULE, "value_columns": ["t3 07/07/2026"]}),
                             HEADER)
    assert listed["value_vars"] == ["T3 07/07/2026"]
    _, wild = compile_rule("transform", _op({**RULE, "value_columns": ["<tất cả cột ngày>"]}),
                           HEADER)
    assert "value_vars" not in wild


def test_an_unpivot_missing_what_the_executor_needs_is_not_compiled():
    for rule in ({"type": "unpivot"},                                      # no identifier
                 {**RULE, "value_columns": ["Cột không có"]},              # unknown column
                 {**RULE, "value_columns": ["Mã NV"]},                     # id is a value
                 {**RULE, "var_name": "Mã NV"},                            # name collides
                 {**RULE, "var_name": "Giá trị"}):                         # same two names
        assert compile_rule("transform", _op(rule), HEADER) is None, rule


def test_columns_after_an_unpivot_are_the_ids_then_the_two_created_names():
    op = {"kind": "unpivot", "params": {"id_vars": ["Mã NV"], "var_name": "Ngày"}}
    assert columns_after_op(op, [HEADER]) == ["Mã NV", "Ngày", "value"]
    bad = {"kind": "unpivot", "params": {"id_vars": ["Không có"]}}
    assert columns_after_op(bad, [HEADER]) is None


# ── grounding against the real header ────────────────────────────────────────────────────

def _stamped(ops: list[dict]) -> dict:
    return {"detailed_operations": ops, "grounding": {"ops": {"version": 1}}}


def test_grounding_holds_an_unknown_identifier_and_releases_a_known_one():
    absent = _op({**RULE, "columns": ["Mã khách"]}, grounded=True)
    present = _op(RULE, grounded=False, grounding_issues=[      # held by the gate earlier
        {"code": "column_unknown", "column": "mã nv"}])
    out = regate_rule_ops(_stamped([absent, present]), headers=HEADER)
    held, released = out["detailed_operations"]
    assert held["grounded"] is False and released["grounded"] is True
    assert [q["op_index"] for q in out["rule_questions"]] == [0]


def test_a_later_rule_on_a_created_column_is_grounded():
    rename = {"kind": "transform", "description": "Đổi tên", "quote": "đổi tên cột",
              "rule": {"type": "rename", "columns": ["Giá trị"], "values": ["Mã ca"]},
              "grounded": True}
    out = regate_rule_ops(_stamped([_op(RULE, grounded=True), rename]), headers=HEADER)
    assert all(op["grounded"] is True for op in out["detailed_operations"])


# ── composed through the ONE op→skill path ───────────────────────────────────────────────

def test_the_composed_team_carries_the_unpivot_step_before_the_report():
    analysis = {
        "domain_detected": "ops", "confidence": 0.9, "summary": "Bảng ngang thành dọc",
        "data_sources": [
            {"name": "Bảng theo ngày", "type": "file", "role": "input",
             "access_method": "upload", "description": "File bảng theo ngày"},
            {"name": "Kết quả", "type": "file", "role": "output", "format": "xlsx",
             "description": "File kết quả"}],
        "business_rules": [], "decision_points": [], "human_gates": [],
        "detailed_operations": [_op(RULE), {"kind": "report", "description": "Xuất file"}]}
    sample = UploadedSample("s1", "bang_theo_ngay.xlsx", tuple(HEADER))
    result = compose_team_from_analysis(analysis, name="Thử", samples=[sample])
    assert result["ok"], result
    data = result["data"]
    ops = [op for s in data["skill_specs"] for op in s.get("operations") or []]
    [unpivot] = [op for op in ops if op.get("kind") == "unpivot"]
    assert unpivot["params"]["id_vars"] == ["Mã NV", "Họ tên"]
    assert not [q for q in data.get("rule_questions") or [] if q.get("kind") == "transform"]
    kinds = [s["skill_type"] for s in data["skill_specs"]]
    assert kinds.index("transform") < kinds.index("report")
