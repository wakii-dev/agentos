"""Final measure 3, group R2 — the aggregate SHAPES a model writes compile into ONE real
``aggregate`` op, or are asked (tc08 / tc23 / ho03 shapes; synthetic data, no golden file).

Each compiled op is RUN on a small frame by the real executor (``operations.get(kind)``).
Red when removed:

* ``_rule_params._one_aggregate`` (+ its branch in ``compile_rule``) → "sum A and B by K"
  written as one item per measure (same group-by) is asked instead of composed (R2a);
* ``_rule_evidence._inherit`` → a group-by / function stated once at the sketch level is
  lost for every item ⇒ asked (R2b) — and the grounding gate no longer sees that column;
* ``_rule_evidence.implied_type`` → an untyped item with a group-by and an aggregate
  function has type ``""`` ⇒ no compiler ⇒ asked (R2c);
* the refusals → aggregates over DIFFERENT group-bys, colliding output names, a derive
  function or a comparison operator next to a group-by are merged / typed by a guess
  instead of asked.
Pure tests — no Postgres, no model.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.ai._rule_evidence import implied_type, rule_evidence
from services.runtime.ai._rule_params import compile_rule, rule_items
from services.runtime.operations import OpContext, get
from services.runtime.specs.expr_engine import ExprEngine


def _frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Khu vực": ["Bắc", "Bắc", "Nam", "Nam", "Nam"],
        "Nhóm": ["x", "x", "y", "y", "z"],
        "Số lượng": [1, 2, 3, 4, 5],
        "Giá trị": [10, 20, 30, 40, 50],
        "Trạng thái": ["mở", "đóng", "mở", "mở", "đóng"]})


HEADER = list(_frame().columns)


def _run(kind: str, params: dict) -> pd.DataFrame:
    return asyncio.run(get(kind)(params, _frame(), OpContext(expr=ExprEngine())))


def _sketch(sketch: dict, kind: str = "transform") -> dict:
    return {"kind": kind, "description": "d", "rule": None, "params_sketch": sketch}


def _item(col: str, out: str, **extra) -> dict:
    return {"type": "aggregate", "columns": [col], "function": "sum", "as": out, **extra}


# ── R2a: one item per measure, same group-by ⇒ ONE aggregate op ───────────────────────────

def test_items_split_per_measure_with_one_group_by_compile_to_one_aggregate_op():
    op = _sketch({"rules": [_item("Số lượng", "Tổng SL", group_by=["Khu vực"]),
                            _item("Giá trị", "Tổng GT", group_by=["Khu vực"])]})
    kind, params = compile_rule("transform", op, HEADER)
    assert kind == "aggregate" and params["group_by"] == ["Khu vực"]
    assert [a["as"] for a in params["aggregations"]] == ["Tổng SL", "Tổng GT"]
    out = _run(kind, params).set_index("Khu vực")
    assert out.loc["Bắc", "Tổng SL"] == 3 and out.loc["Nam", "Tổng GT"] == 120


def test_same_group_by_written_in_another_order_is_the_same_grouping():
    op = _sketch({"rules": [_item("Số lượng", "SL", group_by=["Khu vực", "Nhóm"]),
                            _item("Giá trị", "GT", group_by=["nhóm", "Khu vực"])]})
    kind, params = compile_rule("transform", op, HEADER)
    assert kind == "aggregate" and params["group_by"] == ["Khu vực", "Nhóm"]
    assert len(_run(kind, params)) == 3


def test_aggregates_over_different_group_bys_are_asked_never_merged():
    op = _sketch({"rules": [_item("Số lượng", "SL", group_by=["Khu vực"]),
                            _item("Giá trị", "GT", group_by=["Nhóm"])]})
    assert compile_rule("transform", op, HEADER) is None


def test_colliding_output_names_across_items_are_asked():
    op = _sketch({"rules": [_item("Số lượng", "Tổng", group_by=["Khu vực"]),
                            _item("Giá trị", "tổng", group_by=["Khu vực"])]})
    assert compile_rule("transform", op, HEADER) is None
    out_is_key = _sketch({"rules": [_item("Số lượng", "Khu vực", group_by=["Khu vực"])]})
    assert compile_rule("transform", out_is_key, HEADER) is None


def test_an_aggregate_mixed_with_a_row_rule_is_still_asked():
    op = _sketch({"rules": [_item("Số lượng", "SL", group_by=["Khu vực"]),
                            {"type": "dedupe", "columns": []}]})
    assert compile_rule("transform", op, HEADER) is None


# ── R2b: sketch-level reshape parts are inherited by every item ───────────────────────────

def test_a_group_by_stated_once_at_the_sketch_level_reaches_every_item():
    op = _sketch({"rules": [_item("Số lượng", "Tổng SL"), _item("Giá trị", "Tổng GT")],
                  "group_by": ["Khu vực"]})
    assert [ev["group_by"] for ev in rule_evidence(op)] == [["Khu vực"], ["Khu vực"]]
    assert all("Khu vực" in ev["columns"] for ev in rule_evidence(op))  # the gate grounds it
    kind, params = compile_rule("transform", op, HEADER)
    assert kind == "aggregate" and params["group_by"] == ["Khu vực"]
    assert _run(kind, params).set_index("Khu vực").loc["Nam", "Tổng SL"] == 12


def test_a_function_stated_at_the_sketch_level_is_inherited_and_the_item_own_part_wins():
    op = _sketch({"rules": [{"type": "aggregate", "columns": ["Số lượng"], "as": "SL",
                             "group_by": ["Nhóm"]},
                            {"type": "aggregate", "columns": ["Giá trị"], "as": "GT",
                             "function": "max", "group_by": ["Nhóm"]}],
                  "function": "sum", "group_by": ["Khu vực"]})
    kind, params = compile_rule("transform", op, HEADER)
    assert params["group_by"] == ["Nhóm"]                          # item's own group-by
    assert [a["func"] for a in params["aggregations"]] == ["sum", "max"]
    out = _run(kind, params).set_index("Nhóm")
    assert out.loc["y", "SL"] == 7 and out.loc["y", "GT"] == 40


def test_raw_items_and_evidence_stay_paired_one_for_one():
    op = _sketch({"rules": [_item("Số lượng", "SL"), {"note": "nothing"},
                            _item("Giá trị", "GT")], "group_by": ["Khu vực"]})
    pairs = rule_items(op)
    assert [raw.get("as") for raw, _ in pairs] == ["SL", "GT"]
    assert all(raw.get("group_by") == ["Khu vực"] for raw, _ in pairs)


# ── R2c: an untyped item takes the one type its parts name ────────────────────────────────

def test_an_untyped_item_with_group_by_and_aggregate_function_is_an_aggregate():
    op = _sketch({"rules": [{"columns": ["Số lượng"], "function": "sum", "as": "SL",
                             "group_by": ["Khu vực"]},
                            {"columns": ["Giá trị"], "function": "mean", "as": "GT",
                             "group_by": ["Khu vực"]}]})
    assert [ev["type"] for ev in rule_evidence(op)] == ["aggregate", "aggregate"]
    kind, params = compile_rule("transform", op, HEADER)
    out = _run(kind, params).set_index("Khu vực")
    assert out.loc["Nam", "SL"] == 12 and out.loc["Nam", "GT"] == 40


def test_an_untyped_item_on_an_aggregate_op_takes_the_op_kind():
    op = _sketch({"rules": [{"columns": ["Số lượng"], "function": "sum", "as": "SL",
                             "group_by": ["Khu vực"]}]}, kind="aggregate")
    kind, params = compile_rule("aggregate", op, HEADER)
    assert kind == "aggregate" and _run(kind, params)["SL"].tolist() == [3, 12]


@pytest.mark.parametrize("item", [
    {"columns": ["Số lượng"], "function": "sub", "group_by": ["Khu vực"], "as": "X"},  # derive fn
    {"columns": ["Số lượng"], "function": "sum", "group_by": ["Khu vực"],
     "operator": "gt", "values": ["2"]},                                         # comparison
    {"columns": ["Số lượng"], "group_by": ["Khu vực"]},                          # no function
    {"columns": ["Số lượng"], "function": "sum"},                                # no group-by
])
def test_an_untyped_item_whose_parts_do_not_name_one_type_is_asked(item):
    ev, = rule_evidence(_sketch({"rules": [item]}))
    assert implied_type(ev) == "" and ev["type"] in ("", "filter")
    assert compile_rule("transform", _sketch({"rules": [item]}), HEADER) is None


# ── R3 pin: several filter items in one op are their AND (chained keep_rows) ──────────────

def test_two_filter_items_in_one_op_keep_the_rows_meeting_both():
    op = _sketch({"rules": [
        {"type": "filter", "keep": True, "columns": ["Trạng thái"], "operator": "eq",
         "values": ["mở"]},
        {"type": "filter", "keep": True, "columns": ["Số lượng"], "operator": "gt",
         "values": ["1"]}]})
    kind, params = compile_rule("transform", op, HEADER)
    assert kind == "transform" and len(params["rules"]) == 2
    assert _run(kind, params)["Số lượng"].tolist() == [3, 4]
