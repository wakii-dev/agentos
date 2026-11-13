"""``detect`` emit ``rows`` + ``reason_column`` — the reasons of a row's violated checks
written INTO that row (spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` R-13, T-12).

Harness: **Validation** (a generic op of the rule-check family; no form-specific names).
Library: ``row_rule_check@1.2.0`` output ``checked`` (``library-rules.json``); 1.0.0 /
1.1.0 and the existing emits stay byte-identical.
"""
from __future__ import annotations

import asyncio
import copy

import pandas as pd
import pytest

from services.runtime.operations import detect
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

CHECKS = [
    {"id": "thieu_ma_nv", "conditions": [{"column": "employee_id", "op": "==", "value": ""}],
     "reason": "Thiếu mã nhân viên", "severity": "error"},
    {"id": "so_tien_am", "conditions": [{"column": "amount", "op": "<", "value": 0}],
     "reason": "Số tiền âm", "severity": "warn"},
]


def _frame() -> pd.DataFrame:
    return pd.DataFrame([
        {"line": "D-1", "employee_id": "NV-MOCK-0001", "amount": 10},
        {"line": "D-2", "employee_id": None, "amount": -5},
        {"line": "D-3", "employee_id": "NV-MOCK-0003", "amount": -1},
        {"line": "D-4", "employee_id": "", "amount": 3},
    ])


def _rows(reason_column: str | None = "ghi_chu", checks=None, df=None) -> pd.DataFrame:
    return partition(_frame() if df is None else df, list(checks or CHECKS), "rows",
                     ExprEngine(), check_form="conditions", reason_column=reason_column)


def test_a_row_violating_two_checks_carries_both_reasons_in_check_order():
    out = _rows()
    assert out.loc[1, "ghi_chu"] == "Thiếu mã nhân viên; Số tiền âm"
    assert out.loc[2, "ghi_chu"] == "Số tiền âm"
    assert out.loc[3, "ghi_chu"] == "Thiếu mã nhân viên"


def test_a_clean_row_gets_an_empty_string():
    assert _rows().loc[0, "ghi_chu"] == ""


def test_row_count_order_and_other_columns_are_unchanged():
    df = _frame()
    out = _rows(df=df)
    assert len(out) == len(df) and list(out["line"]) == ["D-1", "D-2", "D-3", "D-4"]
    pd.testing.assert_frame_equal(out.drop(columns=["ghi_chu"]), df)
    assert list(out.columns) == [*df.columns, "ghi_chu"]
    assert "ghi_chu" not in df.columns  # the input frame is never mutated


def test_a_check_without_reason_contributes_its_id_never_a_blank():
    checks = copy.deepcopy(CHECKS)
    checks[1].pop("reason")
    assert _rows(checks=checks).loc[2, "ghi_chu"] == "so_tien_am"


def test_an_existing_column_of_that_name_fails_loud():
    df = _frame().assign(ghi_chu="old note")
    with pytest.raises(OperationError, match="already exists"):
        _rows(df=df)


@pytest.mark.parametrize("emit", ["valid", "exceptions", "summary"])
def test_reason_column_is_refused_outside_emit_rows(emit):
    with pytest.raises(OperationError, match="emit 'rows'"):
        partition(_frame(), CHECKS, emit, ExprEngine(), reason_column="ghi_chu")


def test_without_reason_column_emit_rows_is_the_input_unchanged():
    pd.testing.assert_frame_equal(_rows(reason_column=None), _frame())


@pytest.mark.parametrize("emit", ["valid", "exceptions", "summary"])
def test_param_absent_keeps_the_existing_emits_identical(emit):
    """``reason_column`` absent ⇒ the historic call and the new keyword give the same result."""
    before = partition(_frame(), CHECKS, emit, ExprEngine(), check_form="conditions")
    after = partition(_frame(), CHECKS, emit, ExprEngine(), check_form="conditions",
                      reason_column=None)
    if isinstance(before, pd.DataFrame):
        pd.testing.assert_frame_equal(before, after)
    else:
        assert before == after


def test_the_detect_op_passes_reason_column_through():
    ctx = OpContext(expr=ExprEngine(), extra={})
    out = asyncio.run(detect.execute(
        {"checks": CHECKS, "emit": "rows", "check_form": "conditions",
         "reason_column": "ghi_chu"}, _frame(), ctx))
    assert list(out["ghi_chu"]) == ["", "Thiếu mã nhân viên; Số tiền âm", "Số tiền âm",
                                    "Thiếu mã nhân viên"]
    with pytest.raises(OperationError, match="reason_column"):
        asyncio.run(detect.execute({"checks": [{"id": "x", "predicate": "True"}],
                                    "reason_column": "ghi_chu"}, _frame(), ctx))


def test_a_duplicated_index_label_still_gets_per_row_reasons():
    df = _frame()
    df.index = [0, 0, 1, 1]  # e.g. a concat without ignore_index upstream
    assert list(_rows(df=df)["ghi_chu"]) == ["", "Thiếu mã nhân viên; Số tiền âm",
                                             "Số tiền âm", "Thiếu mã nhân viên"]
