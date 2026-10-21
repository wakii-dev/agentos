"""TD-0229 — a plain-number operand of the structured derive builder is a LITERAL.

``{kind: "sub", left: "Tiền", right: "0"}`` used to compose ``num(Tiền) - num(col["0"])``
(and ``intake_column_check`` then asked for a column named ``"0"``). The fix routes each
operand through ``_operand_ref``: a bare number stays a number, everything else is a
column ref. Deterministic, no I/O.
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.ai._intake_build_transforms import (
    _compose_derive_expr,
    _normalize_derivations,
)
from services.runtime.ai.intake_column_check import referenced_columns
from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine


def test_numeric_operand_composes_as_literal_not_column():
    assert _compose_derive_expr("sub", "Tien", "0", "") == "num(Tien) - num(0)"
    assert _compose_derive_expr("mul", "1.5", "Gia von", "") == 'num(1.5) * num(col["Gia von"])'
    # A real (non-numeric) header is still a column ref.
    assert _compose_derive_expr("sub", "a", "b", "") == "num(a) - num(b)"


def test_numeric_operand_is_not_a_referenced_column():
    op = {"op": "derive", "params": {"as": "x", "kind": "sub", "left": "Tien", "right": "0"}}
    assert referenced_columns(op) == {"Tien"}


def test_literal_derive_runs_and_skips_vectorised_column_path():
    derivs = _normalize_derivations({"as": "x", "kind": "add", "left": "a", "right": "10"})
    assert len(derivs) == 1 and "_vec" not in derivs[0]  # _vec would read df["10"]
    df = pd.DataFrame({"a": [1, 2]})
    out = asyncio.run(derive_column.execute(
        {"derivations": derivs}, df, OpContext(expr=ExprEngine()),
    ))
    assert list(out["x"]) == [11.0, 12.0]


def test_column_operands_keep_vectorised_path():
    derivs = _normalize_derivations({"as": "x", "kind": "sub", "left": "a b", "right": "c"})
    assert derivs[0]["_vec"] == {"op": "-", "left": "a b", "right": "c"}
