"""#3343 (spec jira-transition-start-date R-3, D-1) — ``clock_now``: the system time when the
step runs, in the run's zone (or ``params.tz``), one row for no input, fail loud otherwise.

The clock is ``clock_now.system_now`` (replaced here), never a patched ``datetime``.
"""
from __future__ import annotations

import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from services.runtime import operations
from services.runtime.operation_errors import OperationError
from services.runtime.operations import clock_now
from services.runtime.operations.base import OpContext
from services.runtime.run_param_check import DEFAULT_SCHEDULE_TZ, PARAM_CLOCK_KEY
from services.runtime.specs.expr_engine import ExprEngine

#: 17:30 UTC on D = 00:30 on D+1 in Asia/Ho_Chi_Minh — the overnight case of R-1
NOW = dt.datetime(2026, 12, 17, 17, 30, 5, tzinfo=dt.timezone.utc)


@pytest.fixture
def calls(monkeypatch):
    seen: list[int] = []

    def fake() -> dt.datetime:
        seen.append(1)
        return NOW

    monkeypatch.setattr(clock_now, "system_now", fake)
    return seen


def _ctx(run_inputs=None) -> OpContext:
    return OpContext(expr=ExprEngine(), extra={"run_inputs": run_inputs} if run_inputs else {})


def _run(params, data, ctx=None) -> pd.DataFrame:
    return asyncio.run(operations.get("clock_now")(params, data, ctx or _ctx()))


def _clock(tz: str) -> dict:
    # the run STARTED a day earlier: clock_now never reads the frozen start instant
    return {PARAM_CLOCK_KEY: {"at": "2026-12-16T23:50:00+07:00", "tz": tz}}


def test_registered_in_the_transform_family():
    from services.runtime.skill_types import op_family

    assert "clock_now" in operations.known_kinds()
    assert "clock_now" in op_family("transform")


def test_explicit_zone_takes_the_local_day_of_now(calls):
    out = _run({"tz": "Asia/Ho_Chi_Minh"}, None)
    assert out.to_dict(orient="records") == [
        {"now_at": "2026-12-18T00:30:05+07:00", "now_date": "2026-12-18"}]


def test_default_zone_is_the_run_clock_zone_not_the_start_instant(calls):
    out = _run({}, None, _ctx(_clock("UTC")))
    assert out.to_dict(orient="records") == [
        {"now_at": "2026-12-17T17:30:05+00:00", "now_date": "2026-12-17"}]
    out = _run({}, None, _ctx(_clock("Asia/Ho_Chi_Minh")))
    assert out.loc[0, "now_date"] == "2026-12-18"  # not the start day 2026-12-16


def test_no_run_clock_reads_the_documented_default_zone(calls):
    out = _run({}, None)
    local = NOW.astimezone(ZoneInfo(DEFAULT_SCHEDULE_TZ))
    assert out.loc[0, "now_date"] == local.strftime("%Y-%m-%d")


@pytest.mark.parametrize("empty", [None, {}, [], pd.DataFrame()])
def test_no_input_gives_one_row(calls, empty):
    out = _run({"tz": "UTC"}, empty)
    assert list(out.columns) == ["now_at", "now_date"] and len(out) == 1


def test_every_row_keeps_its_columns_and_the_clock_is_read_once(calls):
    rows = pd.DataFrame([{"key": "T-1"}, {"key": "T-2"}, {"key": "T-3"}])
    out = _run({"tz": "UTC"}, rows)
    assert out["key"].tolist() == ["T-1", "T-2", "T-3"]
    assert set(out["now_date"]) == {"2026-12-17"} and len(calls) == 1
    one = _run({"tz": "UTC"}, {"key": "T-9"})  # an object = one row
    assert one.to_dict(orient="records") == [
        {"key": "T-9", "now_at": "2026-12-17T17:30:05+00:00", "now_date": "2026-12-17"}]


@pytest.mark.parametrize("params, run_inputs, match", [
    ({"tz": "Mars/Olympus"}, None, "unknown time zone"),
    ({"tz": 7}, None, "IANA"),
    ({}, {PARAM_CLOCK_KEY: {"at": "2026-12-16T23:50:00", "tz": "UTC"}}, "clock_now"),
    ({}, {PARAM_CLOCK_KEY: {"at": "2026-12-16T23:50:00+07:00", "tz": "Nowhere/X"}}, "clock_now"),
])
def test_a_bad_zone_or_run_clock_fails_loud(calls, params, run_inputs, match):
    with pytest.raises(OperationError, match=match):
        _run(params, None, _ctx(run_inputs))


def test_a_value_that_is_not_a_table_fails_loud(calls):
    with pytest.raises(OperationError, match="expects a table"):
        _run({"tz": "UTC"}, "2026-12-17")


def test_a_naive_system_instant_fails_loud(monkeypatch):
    monkeypatch.setattr(clock_now, "system_now", lambda: dt.datetime(2026, 12, 17, 8, 0))
    with pytest.raises(OperationError, match="naive"):
        _run({"tz": "UTC"}, None)


def test_the_real_clock_is_utc_aware():
    assert clock_now.system_now().utcoffset() == dt.timedelta(0)
