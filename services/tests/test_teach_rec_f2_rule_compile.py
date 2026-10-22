"""Golden round 2 F2 — every rule type of the analyzer schema compiles into REAL executor
params, or is asked (final-measure-2 groups A2 / A3; lane teach_recorded_generic T-1).

Each compiled op is RUN on a small frame by the real executor (``operations.get(kind)``) —
a compiled op that only looks right is not enough. Red when removed:

* ``_rule_compilers._aggregate`` → a "sum X by A, B" rule is asked (A2) / the warehouse
  fixture's W4 step is missing from the composed cleaning step (lane T-1);
* ``_rule_compilers._derive`` → a structured "A − B as C" is asked (A2);
* the column-vs-column branches of ``_filter`` → "Doanh thu < Chỉ tiêu" is asked (A3);
* ``_normalize`` / ``_drop_empty`` / the ``in``/``not_in``/unary branches → asked;
* the refusals → a rule missing its group-by / function / normalizer / output name, or a
  text expression, is composed with a guessed part instead of asked;
* ``rule_params``' kind check → an aggregate's params ride a ``transform`` op (a silent
  no-op: the transform executor reads only ``rules``).
Pure tests — no Postgres, no model.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.ai._rule_compilers import NORMALIZERS
from services.runtime.ai._rule_params import compile_rule, rule_params
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.operations import OpContext, get
from services.runtime.operations._key_normalize import KEY_NORMALIZERS
from services.runtime.specs.expr_engine import ExprEngine

FIXTURES = Path(__file__).parent / "fixtures" / "teach_recorded" / "generic_warehouse"


def _frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Mã kho": ["A", "A", "B", "B"], "Mã hàng": [" x1", "x1", "y2", "y2 "],
        "Số lượng tồn": [1, 2, 5, 4], "Doanh thu": ["1,000", "50", "7", ""],
        "Chỉ tiêu": [500, 100, 1, 3], "Trạng thái": ["ok", "Ngừng", "ok", None]})


HEADER = list(_frame().columns)


def _run(kind: str, params: dict, df: pd.DataFrame | None = None) -> pd.DataFrame:
    return asyncio.run(get(kind)(params, _frame() if df is None else df,
                                 OpContext(expr=ExprEngine())))


def _op(rule: dict, kind: str = "transform") -> dict:
    return {"kind": kind, "description": "d", "rule": rule}


# ── compiled + executed ──────────────────────────────────────────────────────────────────

def test_an_aggregate_with_its_group_by_and_function_runs_as_the_aggregate_op():
    kind, params = compile_rule("transform", _op({
        "type": "aggregate", "group_by": ["mã kho"], "columns": ["Số lượng tồn"],
        "values": ["sum"]}), HEADER)
    assert kind == "aggregate" and params["group_by"] == ["Mã kho"]   # header spelling
    out = _run(kind, params)
    assert out.to_dict("list") == {"Mã kho": ["A", "B"], "sum_Số lượng tồn": [3, 9]}


def test_operand_objects_and_a_named_output_compile_one_aggregation_each():
    kind, params = compile_rule("aggregate", _op({
        "type": "aggregate", "group_by": ["Mã kho"], "values": [
            {"column": "Số lượng tồn", "func": "max", "as": "Tồn lớn nhất"},
            {"column": "Chỉ tiêu", "aggregation": "sum"}]}, "aggregate"), HEADER)
    out = _run(kind, params)
    assert out.to_dict("list") == {"Mã kho": ["A", "B"], "Tồn lớn nhất": [2, 5],
                                   "sum_Chỉ tiêu": [600, 4]}


def test_a_structured_derive_runs_as_derive_column():
    kind, params = compile_rule("transform", _op({
        "type": "derive", "columns": ["Doanh thu", "Chỉ tiêu"], "function": "sub",
        "as": "Chênh lệch"}), HEADER)
    assert kind == "derive_column"
    assert list(_run(kind, params)["Chênh lệch"]) == [500, -50, 6, -3]   # "" → 0 (num)


def test_a_derive_with_a_number_operand_runs():
    kind, params = compile_rule("transform", _op({
        "type": "derive", "columns": ["Chỉ tiêu"], "values": ["2"], "function": "mul",
        "as": "Gấp đôi"}), HEADER)
    assert list(_run(kind, params)["Gấp đôi"]) == [1000, 200, 2, 6]


@pytest.mark.parametrize("rule", [
    {"type": "filter", "keep": True, "columns": ["Doanh thu", "Chỉ tiêu"], "operator": "lt"},
    {"type": "filter", "keep": True, "columns": ["Doanh thu"], "operator": "lt",
     "values": ["Chỉ tiêu"]},
], ids=["two-columns", "column-as-value"])
def test_a_column_compared_with_another_column_runs(rule):
    params = rule_params("transform", _op(rule), HEADER)
    out = _run("transform", params)
    assert list(out["Doanh thu"]) == ["50", ""]          # 50 < 100, blank(0) < 3


def test_column_equality_compares_cell_text_and_removes_when_asked():
    df = pd.DataFrame({"A": ["1", "2", None], "B": [1, 3, None]})
    params = rule_params("transform", _op({"type": "filter", "keep": False, "columns": ["A", "B"],
                                           "operator": "eq"}), ["A", "B"])
    assert list(_run("transform", params, df)["A"]) == ["2"]


def test_in_not_in_and_unary_filters_run():
    keep_in = rule_params("transform", _op({"type": "filter", "keep": True, "columns": [
        "Trạng thái"], "operator": "in", "values": ["ok", "Ngừng"]}), HEADER)
    assert len(_run("transform", keep_in)) == 3
    drop_not_in = rule_params("transform", _op({"type": "filter", "keep": False, "columns": [
        "Trạng thái"], "operator": "not_in", "values": ["ok"]}), HEADER)
    assert list(_run("transform", drop_not_in)["Trạng thái"]) == ["ok", "ok"]
    keep_blank = rule_params("transform", _op({"type": "filter", "keep": True, "columns": [
        "Trạng thái"], "operator": "is_empty"}), HEADER)
    assert len(_run("transform", keep_blank)) == 1


def test_normalize_runs_the_stated_normalizers_per_column():
    params = rule_params("transform", _op({"type": "normalize", "columns": ["Mã hàng"],
                                           "normalizers": ["trim", "upper"]}), HEADER)
    assert list(_run("transform", params)["Mã hàng"]) == ["X1", "X1", "Y2", "Y2"]
    via_values = rule_params("transform", _op({"type": "normalize", "columns": ["Mã hàng"],
                                               "values": ["strip"]}), HEADER)
    assert list(_run("transform", via_values)["Mã hàng"]) == ["x1", "x1", "y2", "y2"]


def test_every_normalizer_is_a_key_normalizer_the_transform_runs():
    assert NORMALIZERS and NORMALIZERS <= set(KEY_NORMALIZERS)
    for norm in sorted(NORMALIZERS):
        params = rule_params("transform", _op({"type": "normalize", "columns": ["Mã hàng"],
                                               "normalizers": [norm]}), HEADER)
        assert len(_run("transform", params)) == 4, norm


def test_drop_empty_on_a_column_and_on_whole_rows_runs():
    one = rule_params("transform", _op({"type": "drop_empty", "columns": ["Trạng thái"]}), HEADER)
    assert len(_run("transform", one)) == 3
    df = pd.DataFrame({"A": ["1", None, ""], "B": ["x", None, None]})
    whole = rule_params("transform", _op({"type": "drop_empty", "columns": []}), ["A", "B"])
    assert list(_run("transform", whole, df)["A"]) == ["1"]


def test_row_rules_of_one_op_chain_in_one_transform():
    op = {"kind": "transform", "params_sketch": {"rules": [
        {"type": "filter", "keep": False, "columns": ["Trạng thái"], "operator": "eq",
         "values": ["Ngừng"]},
        {"type": "normalize", "columns": ["Mã hàng"], "normalizers": ["trim"]},
        {"type": "dedupe", "columns": ["Mã kho", "Mã hàng"]}]}}
    params = rule_params("transform", op, HEADER)
    assert [r["type"] for r in params["rules"]] == ["drop_rows", "normalize", "dedupe"]
    assert _run("transform", params)[["Mã kho", "Mã hàng"]].values.tolist() == [
        ["A", "x1"], ["B", "y2"]]


# ── asked, never guessed ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("rule", [
    {"type": "aggregate", "columns": ["Số lượng tồn"]},                       # no group-by
    {"type": "aggregate", "columns": ["Số lượng tồn"], "values": ["sum"]},    # no group-by
    {"type": "aggregate", "group_by": ["Mã kho"], "columns": ["Số lượng tồn"]},   # no func
    {"type": "aggregate", "group_by": ["Mã kho"], "columns": ["Số lượng tồn"],
     "values": ["tổng"]},                                                   # not a function
    {"type": "aggregate", "group_by": ["Mã kho"], "columns": ["Mã kho"], "values": ["sum"]},
    {"type": "derive", "columns": ["Doanh thu", "Chỉ tiêu"], "values": ["Doanh thu - Chỉ tiêu"],
     "as": "X"},                                                            # text expression
    {"type": "derive", "columns": ["Doanh thu", "Chỉ tiêu"], "function": "sub"},  # no name
    {"type": "derive", "columns": ["Doanh thu"], "function": "sub", "as": "X"},   # 1 operand
    {"type": "normalize", "columns": ["Mã hàng"]},                          # no normalizer
    {"type": "normalize", "columns": ["Mã hàng"], "normalizers": ["digits_only"]},
    {"type": "normalize", "columns": ["Mã hàng"], "normalizers": ["trim", "đẹp"]},
    {"type": "sort", "columns": ["Doanh thu"]},                             # no executor
    {"type": "drop_empty", "columns": ["Trạng thái", "Mã kho"]},            # all? any?
    {"type": "filter", "columns": ["Doanh thu", "Chỉ tiêu"], "operator": "lt"},   # no keep
    {"type": "filter", "keep": True, "columns": ["Doanh thu", "Chỉ tiêu"],
     "operator": "contains"},
    {"type": "filter", "keep": True, "columns": ["Trạng thái", "Mã kho"], "operator": "in",
     "values": ["ok", "A"]},                                                # which value where
    {"type": "filter", "keep": True, "columns": ["Trạng thái"], "operator": "in",
     "values": ["a,b"]},                                                    # separator inside
    {"type": "filter", "keep": True, "columns": ["Doanh thu"], "operator": "lt",
     "values": ["RUN_DATE"]},
], ids=lambda r: f"{r['type']}-{len(r)}-{json.dumps(r, ensure_ascii=False)[-24:]}")
def test_a_rule_missing_what_the_executor_needs_is_not_compiled(rule):
    for kind in ("transform", "aggregate"):
        assert compile_rule(kind, _op(rule, kind), HEADER) is None


def test_whole_row_drop_empty_needs_a_known_header():
    assert compile_rule("transform", _op({"type": "drop_empty", "columns": []}), []) is None


def test_a_reshape_never_rides_an_op_of_another_kind():
    agg = _op({"type": "aggregate", "group_by": ["Mã kho"], "columns": ["Số lượng tồn"],
               "function": "sum"})
    assert compile_rule("transform", agg, HEADER)[0] == "aggregate"
    assert rule_params("transform", agg, HEADER) is None          # never {group_by…} on transform
    assert rule_params("aggregate", {**agg, "kind": "aggregate"}, HEADER) is not None
    filt = _op({"type": "filter", "keep": True, "columns": ["Trạng thái"], "operator": "eq",
                "values": ["ok"]}, "aggregate")
    assert rule_params("aggregate", filt, HEADER) is None
    mixed = {"kind": "transform", "params_sketch": {"rules": [
        {"type": "dedupe", "columns": []}, agg["rule"]]}}
    assert compile_rule("transform", mixed, HEADER) is None       # two kinds in one op


# ── composer + the lane fixture ──────────────────────────────────────────────────────────

def _w4_params() -> dict:
    text = (FIXTURES / "rules.md").read_text(encoding="utf-8")
    block = re.search(r"### W4 · `aggregate`\s+```json\s+(.*?)```", text, flags=re.S)
    return json.loads(block.group(1))


def test_the_warehouse_fixture_composes_w4_exactly_as_the_rule_table():
    analysis = json.loads((FIXTURES / "compose_analysis.json").read_text(encoding="utf-8"))
    data = compose_team_from_analysis(analysis, name="kho")["data"]
    aggregates = [op for s in data["skill_specs"] for op in s.get("operations") or []
                  if op.get("kind") == "aggregate"]
    assert len(aggregates) == 1
    params = {k: v for k, v in aggregates[0]["params"].items() if not k.endswith("_ref")}
    assert params == _w4_params()
    assert not [q for q in data["rule_questions"] if q.get("reason") == "rule_not_executable"]


def test_a_stream_aggregate_runs_on_the_fixture_data_shape():
    out = _run("aggregate", _w4_params(), pd.DataFrame({
        "Mã kho": ["KHO-A", "KHO-A"], "Mã hàng": ["M1", "M1"], "Số lượng tồn": ["3", "4"]}))
    assert out.to_dict("list") == {"Mã kho": ["KHO-A"], "Mã hàng": ["M1"], "Số lượng": [7]}
