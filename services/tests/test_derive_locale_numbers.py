"""Locale-number arithmetic derive — the per-row gross-margin fix (gap C, derive path).

When the extractor emits a per-row derive (gross = revenue − cost) BEFORE the aggregate,
the derive runs over RAW columns that a real export wrote as thousand-separated STRINGS
("4,428.57"). String-minus-string raised → the op failed. The fix wraps arithmetic derive
operands in the expr engine's ``num()`` (locale-tolerant scalar→float). Generic — any
locale-formatted numeric column, any add/sub/mul/div derive.

Deterministic, no I/O.
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine, _safe_num
from services.runtime.ai._intake_build_transforms import _compose_derive_expr


def test_num_helper_parses_locale_and_handles_null():
    assert _safe_num("4,428.57") == 4428.57
    assert _safe_num("34,000") == 34000.0
    assert _safe_num("283,809.99") == 283809.99
    assert _safe_num(100) == 100.0
    assert _safe_num(2.5) == 2.5
    assert _safe_num(None) == 0.0          # null → 0 (Excel-faithful arithmetic)
    assert _safe_num("") == 0.0
    assert _safe_num("Hà Nội") == 0.0      # non-numeric → 0
    assert _safe_num("1,5") == 0.0         # decimal-comma not a thousands group → 0 (no misparse to 15)


def test_compose_arithmetic_wraps_operands_in_num():
    # sub/add/mul/div now compose num(L) <op> num(R); concat is unchanged. col_ref uses
    # json.dumps → DOUBLE-quoted subscript for spaced/Vietnamese headers.
    assert _compose_derive_expr("sub", "Doanh thu", "Giá vốn", "") == \
        'num(col["Doanh thu"]) - num(col["Giá vốn"])'
    assert _compose_derive_expr("add", "a", "b", "") == "num(a) + num(b)"
    # concat still string-joins (NOT wrapped in num).
    assert "num(" not in (_compose_derive_expr("concat", "a", "b", "") or "")


def test_derive_gross_margin_on_locale_string_columns():
    # Revenue/cost as comma-formatted strings (as a CSV export reads them). The composed
    # gross-margin derive must produce the correct per-row numeric difference.
    df = pd.DataFrame({
        "Doanh thu": ["4,428.57", "34,000", "1,000"],
        "Giá vốn": ["1,428.57", "30,000", ""],   # last row: blank cost → treated as 0
    })
    expr = _compose_derive_expr("sub", "Doanh thu", "Giá vốn", "")
    out = asyncio.run(derive_column.execute(
        {"derivations": [{"as": "Lãi gộp", "expr": expr}]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert list(out["Lãi gộp"]) == [3000.0, 4000.0, 1000.0]


def test_derive_arithmetic_still_correct_on_real_numbers():
    # A real-numeric frame: num() is a pass-through, results unchanged (back-compat).
    df = pd.DataFrame({"a": [100, 6, 10], "b": [30, 7, 4]})
    expr = _compose_derive_expr("sub", "a", "b", "")
    out = asyncio.run(derive_column.execute(
        {"derivations": [{"as": "d", "expr": expr}]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert list(out["d"]) == [70.0, -1.0, 6.0]


def test_vectorised_derive_runs_above_cap_no_per_row_limit():
    # The per-row derive caps at MAX_PREDICATE_ROWS (200k). A structured add/sub/mul
    # derivation carries a ``_vec`` descriptor → the op computes it VECTORISED (no loop,
    # no cap) — the 1M-row gross-margin case. Build a >cap frame of locale strings.
    from services.runtime.operations._predicate import MAX_PREDICATE_ROWS
    n = MAX_PREDICATE_ROWS + 50_000  # 250k > cap
    df = pd.DataFrame({
        "Doanh thu": ["34,000"] * n,
        "Giá vốn": ["4,000"] * n,
    })
    out = asyncio.run(derive_column.execute(
        {"derivations": [{
            "as": "Lãi gộp",
            "expr": 'num(col["Doanh thu"]) - num(col["Giá vốn"])',
            "_vec": {"op": "-", "left": "Doanh thu", "right": "Giá vốn"},
        }]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert len(out) == n
    assert (out["Lãi gộp"] == 30000.0).all()   # 34000 - 4000, vectorised on a >cap frame


def test_vectorised_and_per_row_agree_row_for_row():
    # Same locale data, same sub: the _vec fast path must equal the per-row num() path.
    df = pd.DataFrame({"a": ["1,000.50", "34,000", "", "Hà Nội"], "b": ["500.50", "4,000", "10", "5"]})
    vec = asyncio.run(derive_column.execute(
        {"derivations": [{"as": "d", "expr": 'num(a) - num(b)', "_vec": {"op": "-", "left": "a", "right": "b"}}]},
        df, OpContext(expr=ExprEngine()),
    ))
    per_row = asyncio.run(derive_column.execute(
        {"derivations": [{"as": "d", "expr": 'num(a) - num(b)'}]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert list(vec["d"]) == list(per_row["d"]) == [500.0, 30000.0, -10.0, -5.0]

