"""digital-worker-factory S1e — TD-1974: the ``derive_column`` date guard is typed per
ARGUMENT of each ``dt_*`` primitive.

Before: every column inside a ``dt_*`` call counted as a date, so a numeric offset read
from the input (``dt_add(col['Tạo lúc'], hours=col['SLA giờ'])``) was refused with
"cột thời gian … chưa có định dạng ngày" — the W1-02 due-date derive needed a workaround
(derive the number first).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import derive_column as dc
from services.runtime.operations._derive_dates import (
    _MOMENT_ARGS,
    MissingDateFormats,
    date_columns_in_expr,
)
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import SAFE_FUNCTIONS, ExprEngine

FRAME = pd.DataFrame({
    "Tạo lúc": ["07/03/2026 08:00:00", "01/01/2026 22:30:00"],
    "SLA giờ": [4, 3],
    "Ngày": [2, 1],
})
FMT = {"Tạo lúc": "dd/MM/yyyy HH:mm:ss"}


def _run(expr: str, formats: dict) -> pd.DataFrame:
    params = {"derivations": [{"as": "out", "expr": expr}], "column_formats": formats}
    return asyncio.run(dc.execute(params, FRAME, OpContext(expr=ExprEngine())))


@pytest.mark.parametrize(("expr", "expected"), [
    ("dt_add(col['Tạo lúc'], hours=col['SLA giờ'])", ["Tạo lúc"]),
    ("dt_add(col['Tạo lúc'], 0, col['SLA giờ'])", ["Tạo lúc"]),
    ("dt_add_days(col['Tạo lúc'], col['Ngày'])", ["Tạo lúc"]),
    ("dt_at_time(col['Tạo lúc'], col['SLA giờ'], 0, 0)", ["Tạo lúc"]),
    ("dt_hours_between(col['a'], col['b'])", ["a", "b"]),
    # A nested call in a MOMENT slot applies its own signature, not the outer one's.
    ("dt_hour(dt_add(col['x'], hours=col['h']))", ["x"]),
    # A nested call in an OFFSET slot still reads its own moment argument.
    ("dt_add(col['x'], hours=dt_hour(col['y']))", ["x", "y"]),
    ("dt_text(col['x'], 'dd/MM/yyyy')", ["x"]),
])
def test_only_moment_arguments_are_date_columns(expr, expected):
    assert date_columns_in_expr(expr) == expected


def test_numeric_offset_column_from_the_input_is_not_refused():
    out = _run("dt_text(dt_add(col['Tạo lúc'], hours=col['SLA giờ']), 'dd/MM/yyyy HH:mm')", FMT)
    assert list(out["out"]) == ["07/03/2026 12:00", "02/01/2026 01:30"]


def test_text_date_in_a_moment_slot_still_refuses_without_a_format():
    with pytest.raises(MissingDateFormats) as err:
        _run("dt_add(col['Tạo lúc'], hours=col['SLA giờ'])", {})
    assert err.value.columns == ["Tạo lúc"]


def test_signature_table_covers_every_dt_primitive():
    """A new ``dt_*`` primitive must be typed here (an untyped one falls back to "every
    argument is a moment" — safe, but it re-opens the false refusal)."""
    assert {n for n in SAFE_FUNCTIONS if n.startswith("dt_")} == set(_MOMENT_ARGS)


def test_unknown_dt_primitive_keeps_the_fail_closed_default():
    assert date_columns_in_expr("dt_future(col['a'], col['b'])") == ["a", "b"]
