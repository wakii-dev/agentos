"""Factory S2b — "nghỉ xuyên suốt hay đứt quãng" (HR-08 TT3, OQ-S2a-2) as a generic,
deterministic capability: ``interval_continuity`` (op + library definition).

Per key, intervals sorted by start; overlapping / touching runs merge; every hole is a gap
``{after, before, days}``. Inclusive rule (default): ``to`` is a covered day, the next run is
contiguous on ``to + 1``; exclusive: contiguous on ``to``. The HR-08 case is the leave list of
one employee (the ``inside.list_leave_records`` shape: ``type, from, to``). Synthetic data.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime

import pandas as pd
import pytest

from services.runtime.operation_errors import OperationError
from services.runtime.operations.base import OpContext
from services.runtime.operations.interval_continuity import execute
from services.runtime.specs.expr_engine import ExprEngine


def _run(rows, **params) -> list[dict]:
    params = {"keys": ["type"], "start_field": "from", "end_field": "to", **params}
    frame = asyncio.run(execute(params, pd.DataFrame(rows), OpContext(expr=ExprEngine())))
    return frame.to_dict("records")


def _leave(kind, start, end):
    return {"type": kind, "from": start, "to": end}


def test_hr_08_a_sick_leave_split_over_two_certificates_is_continuous():
    [row] = _run([_leave("sick", "2026-10-05", "2026-10-06"),
                  _leave("sick", "2026-10-07", "2026-10-09")])
    assert row == {"type": "sick", "intervals": 2, "first_start": "2026-10-05",
                   "last_end": "2026-10-09", "covered_days": 5, "continuous": True,
                   "gap_count": 0, "gap_days": 0, "gaps": []}


def test_hr_08_a_broken_leave_reports_each_gap_and_its_length():
    [row] = _run([_leave("sick", "2026-10-12", "2026-10-13"),  # unsorted on purpose
                  _leave("sick", "2026-10-05", "2026-10-06"),
                  _leave("sick", "2026-10-09", "2026-10-09")])
    assert row["continuous"] is False and row["gap_count"] == 2 and row["gap_days"] == 4
    assert row["gaps"] == [{"after": "2026-10-06", "before": "2026-10-09", "days": 2},
                           {"after": "2026-10-09", "before": "2026-10-12", "days": 2}]
    assert row["covered_days"] == 5


def test_overlaps_merge_and_are_never_double_counted():
    [row] = _run([_leave("annual", "2026-10-01", "2026-10-05"),
                  _leave("annual", "2026-10-03", "2026-10-04"),
                  _leave("annual", "2026-10-05", "2026-10-07")])
    assert (row["continuous"], row["covered_days"], row["gaps"]) == (True, 7, [])


def test_the_exclusive_rule_touches_on_the_end_day():
    rows = [_leave("sick", "2026-10-05", "2026-10-07"), _leave("sick", "2026-10-07", "2026-10-09")]
    [row] = _run(rows, end_inclusive=False)
    assert (row["continuous"], row["covered_days"]) == (True, 4)
    [row] = _run([_leave("sick", "2026-10-05", "2026-10-07"),
                  _leave("sick", "2026-10-08", "2026-10-09")], end_inclusive=False)
    assert row["gaps"] == [{"after": "2026-10-07", "before": "2026-10-08", "days": 1}]
    [row] = _run([_leave("sick", "2026-10-05", "2026-10-07"),
                  _leave("sick", "2026-10-08", "2026-10-09")])  # inclusive: touching
    assert row["continuous"] is True


def test_an_allowed_gap_is_listed_but_keeps_the_leave_continuous():
    [row] = _run([_leave("sick", "2026-10-05", "2026-10-09"),
                  _leave("sick", "2026-10-12", "2026-10-16")], allowed_gap_days=2)
    assert row["continuous"] is True and row["gap_days"] == 2


def test_one_row_per_key_in_first_appearance_order_and_a_keyless_whole_table():
    rows = [_leave("sick", "2026-10-05", "2026-10-06"), _leave("annual", "2026-10-01",
                                                              "2026-10-01"),
            _leave("sick", "2026-10-08", "2026-10-08")]
    assert [r["type"] for r in _run(rows)] == ["sick", "annual"]
    [whole] = _run(rows, keys=[])
    assert whole["intervals"] == 3 and whole["gap_count"] == 2


def test_dates_may_be_real_dates_or_timestamps():
    [row] = _run([_leave("sick", date(2026, 10, 5), datetime(2026, 10, 6, 8)),
                  _leave("sick", pd.Timestamp("2026-10-07"), "2026-10-07T00:00:00")])
    assert row["continuous"] is True and row["last_end"] == "2026-10-07"


@pytest.mark.parametrize("rows,params,match", [
    ([_leave("sick", "05/10/2026", "2026-10-06")], {}, "dòng 0 cột 'from'"),
    ([_leave("sick", None, "2026-10-06")], {}, "không phải ngày"),
    ([_leave("sick", "2026-10-09", "2026-10-05")], {}, "kết thúc trước"),
    ([_leave("sick", "2026-10-05", "2026-10-06")], {"end_field": "den"}, "thiếu cột"),
    ([_leave("sick", "2026-10-05", "2026-10-06")], {"allowed_gap_days": -1}, "≥ 0"),
    ([_leave("sick", "2026-10-05", "2026-10-06")], {"end_inclusive": "yes"}, "true/false"),
])
def test_bad_input_fails_loud_without_cell_values(rows, params, match):
    with pytest.raises(OperationError, match=match) as exc:
        _run(rows, **params)
    assert "05/10/2026" not in str(exc.value)


def test_the_library_definition_runs_the_same_op_in_a_trial():
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.workforce_seed import load_pack

    entry = next(e for e in load_pack("library-table")["skills"]
                 if e["skill_id"] == "interval_continuity")
    assert case_trial(entry, case_for(entry))
    assert entry["spec"]["operations"][0]["kind"] == "interval_continuity"
