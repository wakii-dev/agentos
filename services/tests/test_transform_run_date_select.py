"""Executor capabilities of spec teach-compose-v2 R-2 (T-2): the ``run_date`` name in
transform expressions and the ``select`` transform rule.

``run_date`` comes ONLY from the run's frozen parameter clock (``_param_clock`` in the run
inputs, ``ctx.extra["run_inputs"]``): the local calendar date of ``at`` in ``tz``. A fixed
clock gives the same rows every time; a missing / malformed clock and an ambiguous column
named ``run_date`` fail the op, named. ``select`` keeps / renames / orders a column subset
and fails closed on an unknown column.
"""
from __future__ import annotations

import asyncio
import datetime as dt

import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import RUN_DATE, ExprEngine

#: 20:00 UTC on 31/10 is already 01/11 in Ho Chi Minh City (UTC+7).
_CLOCK_VN = {"at": "2026-10-31T20:00:00+00:00", "tz": "Asia/Ho_Chi_Minh"}
_CLOCK_UTC = {"at": "2026-10-31T20:00:00+00:00", "tz": "UTC"}

#: ho10 "giao trong 7 ngày tới" — the shape the Rule IR compiler emits for
#: ``keep_rows(and(cmp(ge, col, run_date), cmp(le, col, date_add(run_date, 7))))``.
_NEXT_7_DAYS = ("expr: dt_ge(col['Ngày giao'], run_date) and "
                "dt_le(col['Ngày giao'], dt_add_days(run_date, 7))")


def _ctx(clock: dict | None = None, *, raw_inputs: object = None) -> OpContext:
    run_inputs = raw_inputs if raw_inputs is not None else (
        {"_param_clock": clock} if clock is not None else {})
    return OpContext(expr=ExprEngine(), extra={"run_inputs": run_inputs})


def _run(df: pd.DataFrame, rules: list[dict], ctx: OpContext) -> pd.DataFrame:
    return asyncio.run(transform.execute({"rules": rules}, df, ctx))


def _deliveries() -> pd.DataFrame:
    return pd.DataFrame({
        "Mã đơn": ["A", "B", "C", "D", "E"],
        "Ngày giao": pd.to_datetime(
            ["2026-10-31", "2026-11-01", "2026-11-08", "2026-11-09", None]),
    })


# ── run_date ─────────────────────────────────────────────────────────────────
def test_run_date_keep_rows_next_7_days_in_clock_zone():
    out = _run(_deliveries(), [{"type": "keep_rows", "predicate": _NEXT_7_DAYS}],
               _ctx(_CLOCK_VN))
    # run_date = 01/11 (VN local date): window [01/11, 08/11]; null date never matches.
    assert list(out["Mã đơn"]) == ["B", "C"]


def test_run_date_is_timezone_aware_same_instant_other_zone():
    out = _run(_deliveries(), [{"type": "keep_rows", "predicate": _NEXT_7_DAYS}],
               _ctx(_CLOCK_UTC))
    # Same instant, UTC zone ⇒ run_date = 31/10: window [31/10, 07/11].
    assert list(out["Mã đơn"]) == ["A", "B"]


def test_run_date_fixed_clock_is_deterministic_across_runs():
    # transform's derive binds the row's columns as bare names (no ``col`` alias).
    frame = _deliveries().rename(columns={"Ngày giao": "ngay_giao"})
    rules = [{"type": "derive", "field": "Còn (ngày)",
              "value": "expr: dt_days_between(run_date, ngay_giao)"}]
    first = _run(frame, rules, _ctx(_CLOCK_VN))
    second = _run(frame, rules, _ctx(dict(_CLOCK_VN)))
    pd.testing.assert_frame_equal(first, second)
    assert first["Còn (ngày)"].tolist()[:4] == [-1.0, 0.0, 7.0, 8.0]


def test_run_date_bare_name_in_derive():
    out = _run(_deliveries(), [{"type": "derive", "field": "Ngày chạy", "value": RUN_DATE}],
               _ctx(_CLOCK_VN))
    assert set(out["Ngày chạy"]) == {dt.datetime(2026, 11, 1)}


def test_run_date_without_clock_fails_loud_named():
    with pytest.raises(OperationError, match="_param_clock"):
        _run(_deliveries(), [{"type": "keep_rows", "predicate": _NEXT_7_DAYS}], _ctx(None))


def test_run_date_malformed_clock_fails_loud_named():
    bad = {"_param_clock": {"at": "2026-10-31T20:00:00", "tz": "Asia/Ho_Chi_Minh"}}
    with pytest.raises(OperationError, match="run_date"):
        _run(_deliveries(), [{"type": "keep_rows", "predicate": _NEXT_7_DAYS}],
             _ctx(raw_inputs=bad))


def test_rules_without_run_date_need_no_clock():
    out = _run(_deliveries(), [{"type": "keep_rows", "predicate": "expr: col['Mã đơn'] == 'A'"}],
               _ctx(None))
    assert list(out["Mã đơn"]) == ["A"]


def test_column_named_run_date_keeps_the_bare_name_as_before():
    """MR !25 default-safety: a frame column ``run_date`` keeps its pre-R-2 meaning — the
    bare name is that row's column (no clock needed, no clock read), exactly like ci."""
    df = _deliveries().assign(run_date=[1, 2, 1, 2, 1])
    out = _run(df, [{"type": "keep_rows", "predicate": "expr: run_date == 1"}], _ctx(None))
    assert len(out) == 3
    out = _run(df, [{"type": "keep_rows", "predicate": "expr: col['run_date'] == 1"}], _ctx(None))
    assert len(out) == 3


def test_derive_binds_raw_cells_and_adds_col_unless_a_column_is_named_col():
    """MR !25 default-safety: a derive sees the raw cell (a NaN stays NaN, as on ci) and a
    real column named ``col`` is never shadowed by the ``col`` alias."""
    df = pd.DataFrame({"a": [1.0, float("nan")], "Số HĐ": ["x", "y"]})
    out = _run(df, [{"type": "derive", "field": "isnull", "value": "expr: a == null"},
                    {"type": "derive", "field": "hd", "value": "expr: col['Số HĐ']"}], _ctx(None))
    assert out["isnull"].tolist() == [False, False]        # raw NaN is not null (ci)
    assert out["hd"].tolist() == ["x", "y"]
    out = _run(pd.DataFrame({"col": [5]}),
               [{"type": "derive", "field": "c2", "value": "expr: col + 1"}], _ctx(None))
    assert out["c2"].tolist() == [6]


def test_engine_run_names_bind_above_row_context_and_do_not_leak():
    base = ExprEngine()
    bound = base.with_names({RUN_DATE: dt.datetime(2026, 11, 1)})
    assert bound.evaluate("run_date", {"run_date": "row value"}) == dt.datetime(2026, 11, 1)
    with pytest.raises(Exception):
        base.evaluate("run_date", {})       # the original engine never gained the name
    assert base.evaluate("run_date", {"run_date": 3}) == 3


# ── select ───────────────────────────────────────────────────────────────────
def _frame() -> pd.DataFrame:
    return pd.DataFrame({"a": [1, 2], "b": ["x", "y"], "c": [3.0, 4.0]})


def test_select_keeps_subset_in_listed_order():
    out = _run(_frame(), [{"type": "select", "columns": ["c", "a"]}], _ctx(None))
    assert list(out.columns) == ["c", "a"]
    assert out["c"].tolist() == [3.0, 4.0] and out["a"].tolist() == [1, 2]


def test_select_renames_with_field_as():
    out = _run(_frame(), [{"type": "select",
                           "columns": [{"field": "b", "as": "Mã"}, "a"]}], _ctx(None))
    assert list(out.columns) == ["Mã", "a"]
    assert out["Mã"].tolist() == ["x", "y"]


def test_select_unknown_column_is_named_error():
    with pytest.raises(OperationError, match=r"select columns absent: \['zz'\]"):
        _run(_frame(), [{"type": "select", "columns": ["a", "zz"]}], _ctx(None))


@pytest.mark.parametrize("columns, match", [
    ([], "non-empty"),
    (None, "non-empty"),
    (["a", {"field": "b", "as": "a"}], "duplicate"),
    ([{"as": "x"}], "must be a column name"),
    ([""], "must be a column name"),
])
def test_select_malformed_fails_closed(columns, match):
    with pytest.raises(OperationError, match=match):
        _run(_frame(), [{"type": "select", "columns": columns}], _ctx(None))


def test_select_composes_in_declared_order_with_other_rules():
    rules = [{"type": "keep_rows", "predicate": "expr: a > 1"},
             {"type": "select", "columns": [{"field": "a", "as": "n"}]},
             {"type": "derive", "field": "n2", "value": "expr: n * 2"}]
    out = _run(_frame(), rules, _ctx(None))
    assert list(out.columns) == ["n", "n2"] and out.to_dict("records") == [{"n": 2, "n2": 4}]


def test_derive_addresses_spaced_headers_through_col_alias():
    """teach-compose-v2 T-6: Rule IR derive over headers with spaces/diacritics."""
    from services.runtime.operations.transform import _apply_rule

    df = pd.DataFrame({"Giờ công": [8, 6], "Giờ tăng ca": [2, 0]})
    ctx = _ctx()
    out = _apply_rule(df, {"type": "derive", "field": "Tổng giờ công",
                           "value": "col['Giờ công'] + col['Giờ tăng ca']"}, ctx)
    assert list(out["Tổng giờ công"]) == [10, 6]
