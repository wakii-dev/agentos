"""``dt_add_months`` — whole-month shift clamped to the target month's end (spec
hr-07a-econtract-import-prep R-14)."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from services.runtime.specs.expr_engine import ExprEngine, ExprSyntaxError, check_expr

E = ExprEngine()


def ev(expr, **ctx):
    return E.evaluate(expr, ctx)


@pytest.mark.parametrize(("start", "n", "want"), [
    (datetime(2027, 1, 31), 1, datetime(2027, 2, 28)),      # clamp to month end
    (datetime(2028, 1, 31), 1, datetime(2028, 2, 29)),      # leap February
    (datetime(2028, 2, 29), 12, datetime(2029, 2, 28)),     # 29/02 + 12 (OQ-B8)
    (datetime(2026, 3, 31), -1, datetime(2026, 2, 28)),     # negative
    (datetime(2026, 11, 14), 12, datetime(2027, 11, 14)),
])
def test_add_months_clamps_to_the_target_month_end(start, n, want):
    assert ev("dt_add_months(d, n)", d=start, n=n) == want


@pytest.mark.parametrize(("start", "n", "end"), [            # spec R-7 golden values
    (datetime(2026, 11, 14), 12, datetime(2027, 11, 13)),
    (datetime(2026, 11, 15), 24, datetime(2028, 11, 14)),
    (datetime(2027, 3, 1), 12, datetime(2028, 2, 29)),
])
def test_contract_end_is_months_later_minus_one_day(start, n, end):
    assert ev("dt_add_days(dt_add_months(d, n), -1)", d=start, n=n) == end


def test_null_moment_and_null_months_give_null():
    assert ev("dt_add_months(null, 12)") is None
    assert ev("dt_add_months(d, null)", d=datetime(2026, 1, 1)) is None


@pytest.mark.parametrize("months", [float("nan"), np.float64("nan"), pd.NA],
                         ids=["nan", "np-nan", "pd-na"])
def test_a_missing_month_count_of_a_number_column_gives_null(months):
    """The empty cell of a number column is NaN / ``pd.NA``: null in, null out (R-14), never a
    syntax error that stops the whole run."""
    assert ev("dt_add_months(d, n)", d=datetime(2026, 1, 31), n=months) is None


def test_a_numpy_integer_month_count_works_and_crosses_the_year_backwards():
    """An int column hands numpy integers; a negative shift crosses the year end."""
    assert ev("dt_add_months(d, n)", d=datetime(2026, 1, 31), n=np.int64(-2)) == \
        datetime(2025, 11, 30)
    assert ev("dt_add_months(d, n)", d=datetime(2026, 12, 31), n=np.int64(2)) == \
        datetime(2027, 2, 28)


def test_integral_float_months_work_and_a_timestamp_stays_a_timestamp():
    got = ev("dt_add_months(d, 12.0)", d=pd.Timestamp("2026-11-14"))
    assert isinstance(got, pd.Timestamp) and got == pd.Timestamp("2027-11-14")


@pytest.mark.parametrize("months", ["1.5", "'12'", "true"])
def test_a_non_whole_number_of_months_fails_loud(months):
    with pytest.raises(ExprSyntaxError):
        ev(f"dt_add_months(d, {months})", d=datetime(2026, 1, 1))


def test_wrong_arity_is_refused_at_save_time():
    with pytest.raises(ExprSyntaxError):
        check_expr("dt_add_months(d)", strict_vocabulary=True)
    check_expr("dt_add_months(d, 12)", strict_vocabulary=True)
