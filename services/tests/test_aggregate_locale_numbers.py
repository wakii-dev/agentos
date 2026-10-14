"""Locale-number aggregation — the silent-concat fix (gap C).

A column read from a real export carries THOUSAND SEPARATORS as STRINGS ("4,428.57",
"34,000"). Before the fix, ``aggregate`` summed those with pandas string ``sum`` →
CONCATENATION ("4,428.5734,000"), a silent-wrong total that still "succeeded". The fix
coerces numeric-agg fields (sum/mean/min/max) locale-aware first. count/nunique keep the
raw column. Generic — any locale-formatted numeric column, any use case.

Deterministic, no I/O.
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.operations import aggregate
from services.runtime.operations.base import OpContext
from services.runtime.operations._numeric import to_numeric_locale


def _run(params: dict, df: pd.DataFrame) -> pd.DataFrame:
    return asyncio.run(aggregate.execute(params, df, OpContext(expr=None)))


def test_group_sum_parses_thousand_separators():
    # Two shops, revenue/cost as comma-formatted STRINGS (as a CSV export reads them).
    df = pd.DataFrame({
        "shop": ["A", "A", "B", "B"],
        "Doanh thu": ["4,428.57", "34,000", "1,000.00", "2,500"],
        "Giá vốn": ["1,000", "30,000", "500", "2,000"],
    })
    out = _run({
        "group_by": ["shop"],
        "aggregations": [
            {"field": "Doanh thu", "func": "sum", "as": "rev"},
            {"field": "Giá vốn", "func": "sum", "as": "cost"},
        ],
    }, df)
    rev = dict(zip(out["shop"], out["rev"]))
    cost = dict(zip(out["shop"], out["cost"]))
    # Numeric sums — NOT string concatenation.
    assert rev["A"] == 4428.57 + 34000      # 38428.57
    assert rev["B"] == 1000.00 + 2500       # 3500.0
    assert cost["A"] == 1000 + 30000        # 31000
    # Result is numeric, not object/string.
    assert pd.api.types.is_numeric_dtype(out["rev"])


def test_global_sum_parses_thousand_separators():
    df = pd.DataFrame({"x": ["1,234.50", "2,000", "766.50"]})
    out = _run({"group_by": [], "aggregations": [{"field": "x", "func": "sum", "as": "total"}]}, df)
    assert out["total"].iloc[0] == 1234.50 + 2000 + 766.50   # 4001.0


def test_already_numeric_unchanged():
    # A real-numeric column is summed exactly (no double-coerce, no precision loss).
    df = pd.DataFrame({"g": ["A", "A"], "v": [1.5, 2.25]})
    out = _run({"group_by": ["g"], "aggregations": [{"field": "v", "func": "sum", "as": "s"}]}, df)
    assert out["s"].iloc[0] == 3.75


def test_min_max_on_text_column_keeps_lexicographic_not_nan():
    # Regression guard (gap C must not over-reach): a GENUINELY non-numeric column — e.g. a
    # date stored as an ISO string — coerces to all-NaN. min/max must keep the RAW
    # lexicographic extreme (earliest/latest date), NOT a silent NaN. Only locale-NUMBER
    # columns (which parse to non-NaN) are redirected to the numeric temp.
    df = pd.DataFrame({
        "g": ["a", "a", "a"],
        "ngày": ["2024-03-05", "2024-01-15", "2024-12-31"],  # ISO date strings, non-numeric
    })
    out = _run({
        "group_by": ["g"],
        "aggregations": [
            {"field": "ngày", "func": "min", "as": "earliest"},
            {"field": "ngày", "func": "max", "as": "latest"},
        ],
    }, df)
    assert out["earliest"].iloc[0] == "2024-01-15"   # not NaN — lexicographic min preserved
    assert out["latest"].iloc[0] == "2024-12-31"


def test_mixed_numeric_text_column_still_sums_the_numbers():
    # A column that is MOSTLY locale numbers with a stray text cell still coerces (it has
    # ≥1 parseable value) → sum ignores the NaN'd text, never reverts to concatenation.
    df = pd.DataFrame({"g": ["a", "a", "a"], "v": ["1,000", "2,500", "n/a"]})
    out = _run({"group_by": ["g"], "aggregations": [{"field": "v", "func": "sum", "as": "s"}]}, df)
    assert out["s"].iloc[0] == 3500.0


def test_helper_leaves_decimal_comma_and_text_as_nan():
    # The thousands-strip is strict: a decimal-comma ("1,5", one digit) and prose are NOT
    # treated as grouped numbers → coerce to NaN (no new misparse).
    s = to_numeric_locale(pd.Series(["34,000", "1,5", "Hà Nội, VN", "4,428.57"]))
    assert s.iloc[0] == 34000
    assert pd.isna(s.iloc[1])      # "1,5" not a thousands group → NaN (not 15)
    assert pd.isna(s.iloc[2])
    assert s.iloc[3] == 4428.57
