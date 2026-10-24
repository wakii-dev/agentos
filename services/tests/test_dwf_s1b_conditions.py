"""digital-worker-factory S1b — the empty-cell rule of structured conditions (P2 from S1a).

Before: ``{"op": "==", "value": ""}`` composed to ``col == 0`` — it never matched an empty
cell (and matched a numeric ``0``): a "missing field" rule table was silently wrong.
Now (``operations/_conditions.py`` docstring, ONE rule for both engines): on ``==`` /
``!=`` an EMPTY value — absent, ``None``, blank text or ``'null'`` — tests whether the
cell is empty, and a cell is empty when it is null (None / NaN / NaT) or blank text.
Ordering comparators keep the documented default (no value ⇒ ``0``).
"""
from __future__ import annotations

import math

import pandas as pd
import pytest

from services.runtime.operations._conditions import compose_conditions, is_empty_value
from services.runtime.operations._conditions_vectorised import conditions_mask
from services.runtime.operations._predicate import row_mask
from services.runtime.specs.expr_engine import ExprEngine

FRAME = pd.DataFrame({
    "text": ["a", "", None, "  ", "0", float("nan")],
    "num": [1.0, None, 0.0, 2.0, float("nan"), 3.0],
    "Mã HĐ": ["HD1", "", None, " ", "x", "y"],
    "when": pd.to_datetime(["2026-01-01", None, "2026-01-02", None, "2026-01-03",
                            "2026-01-04"]),
})
EMPTY = {"text": [False, True, True, True, False, True],
         "num": [False, True, False, False, True, False],
         "Mã HĐ": [False, True, True, True, False, False],
         "when": [False, True, False, True, False, False]}
EMPTY_VALUES = [{"value": ""}, {"value": "  "}, {"value": None}, {}, {"value": "null"},
                {"value": "NULL"}]


def _both(cond: dict) -> tuple[list[bool], list[bool]]:
    """(vectorised mask, per-row engine mask) — the parity the executor relies on."""
    fast = list(conditions_mask(FRAME, [cond], "all"))
    slow = list(row_mask(FRAME, compose_conditions([cond], "all"), ExprEngine()))
    return fast, slow


@pytest.mark.parametrize("column", sorted(EMPTY))
@pytest.mark.parametrize("value", EMPTY_VALUES, ids=lambda v: repr(v.get("value", "<absent>")))
def test_equals_empty_matches_every_empty_cell_in_both_engines(column, value):
    fast, slow = _both({"column": column, "op": "==", **value})
    assert fast == slow == EMPTY[column]


@pytest.mark.parametrize("column", sorted(EMPTY))
@pytest.mark.parametrize("value", EMPTY_VALUES, ids=lambda v: repr(v.get("value", "<absent>")))
def test_not_equals_empty_keeps_exactly_the_non_empty_cells(column, value):
    fast, slow = _both({"column": column, "op": "!=", **value})
    assert fast == slow == [not e for e in EMPTY[column]]


def test_a_numeric_zero_is_not_an_empty_cell():
    fast, slow = _both({"column": "num", "op": "==", "value": ""})
    assert fast[2] is False and slow[2] is False  # 0.0 used to match ("== 0")


def test_ordering_without_a_value_keeps_the_documented_zero_default():
    fast, slow = _both({"column": "num", "op": ">"})
    assert fast == slow == [True, False, False, True, False, True]


def test_a_real_value_is_still_a_plain_comparison():
    assert _both({"column": "text", "op": "==", "value": "0"})[0] == [
        False, False, False, False, True, False]
    assert _both({"column": "num", "op": "==", "value": 0})[0] == [
        False, False, True, False, False, False]


@pytest.mark.parametrize("raw,empty", [(None, True), ("", True), ("   ", True), ("null", True),
                                       ("Null", True), (0, False), ("0", False),
                                       ("x", False), (math.inf, False)])
def test_is_empty_value(raw, empty):
    assert is_empty_value(raw) is empty


def test_a_missing_field_rule_table_withholds_the_empty_cells():
    """The S1a case: a ``detect`` check "thiếu mã HĐ" fires on every empty cell."""
    from services.runtime.operations._detect_partition import partition

    df = pd.DataFrame({"ref": ["T1", "T2", "T3", "T4"], "ma_hd": ["HD1", "", None, " "]})
    check = {"id": "missing_contract", "reason": "thiếu mã hợp đồng", "severity": "error",
             "conditions": [{"column": "ma_hd", "op": "==", "value": ""}]}
    valid = partition(df, [check], "valid", ExprEngine())
    exceptions = partition(df, [check], "exceptions", ExprEngine())
    assert list(valid["ref"]) == ["T1"]
    assert sorted(exceptions["ref"]) == ["T2", "T3", "T4"]


def test_keep_rows_with_a_non_empty_value_drops_blank_and_null():
    """The intake shape ``{"op": "!=", "value": ""}`` ("Mail không rỗng") used to be
    ``Mail != 0`` and kept every row."""
    import asyncio

    from services.runtime.operations import transform
    from services.runtime.operations.base import OpContext

    df = pd.DataFrame({"Mail": ["a@x.test", "", None, "  ", "b@x.test"]})
    rules = [{"type": "keep_rows", "conditions": [{"column": "Mail", "op": "!=", "value": ""}]}]
    out = asyncio.run(transform.execute({"rules": rules}, df, OpContext(expr=ExprEngine())))
    assert list(out["Mail"]) == ["a@x.test", "b@x.test"]
