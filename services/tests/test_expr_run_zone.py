"""``dt_in_zone`` + the run-scoped ``run_zone`` name (GitLab #2047, spec ams-inc-15-1-aegis).

A column declared ``ISO8601`` holds UTC (offset dropped at the boundary parse), so a reader saw
ledger times 7 hours off the rest of the image. ``dt_in_zone(value, run_zone)`` shows a moment
in the zone of the run's frozen clock, the zone ``run_date`` already uses.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pandas as pd
import pytest

from services.runtime.operations import derive_column, transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine, ExprSyntaxError, check_expr

E = ExprEngine()
SHOW = "dt_text(dt_in_zone(col['t'], run_zone), 'dd/MM/yyyy HH:mm')"


def _clock(zone: str) -> dict:
    return {"run_inputs": {"_param_clock": {"at": "2026-11-13T10:00:00+07:00", "tz": zone}}}


def _derive(frame: pd.DataFrame, expr: str, extra: dict | None = None) -> list:
    params = {"column_formats": {"t": "ISO8601"}, "derivations": [{"as": "s", "expr": expr}]}
    ctx = OpContext(expr=ExprEngine(), extra=extra or {})
    return asyncio.run(derive_column.execute(params, frame, ctx))["s"].tolist()


def test_a_naive_moment_is_read_as_utc_and_shown_in_the_zone():
    assert E.evaluate("dt_in_zone(d, 'Asia/Ho_Chi_Minh')", {"d": datetime(2026, 11, 1, 20, 30)}) \
        == datetime(2026, 11, 2, 3, 30)
    aware = datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc)
    assert E.evaluate("dt_in_zone(d, 'Asia/Tokyo')", {"d": aware}) == datetime(2026, 11, 1, 12, 0)
    assert E.evaluate("dt_in_zone(null, 'Asia/Ho_Chi_Minh')") is None
    check_expr("dt_text(dt_in_zone(col['t'], run_zone), 'dd/MM/yyyy HH:mm')",
               strict_vocabulary=True)


@pytest.mark.parametrize("zone", ["Mars/Base", "America", "", None, 7])
def test_a_zone_that_is_not_iana_fails_loud(zone):
    with pytest.raises(ExprSyntaxError, match="IANA zone"):
        E.evaluate("dt_in_zone(d, z)", {"d": datetime(2026, 11, 1), "z": zone})
    with pytest.raises(ExprSyntaxError, match="IANA zone"):  # an empty cell does not hide it
        E.evaluate("dt_in_zone(d, z)", {"d": None, "z": zone})


def test_derive_shows_iso_utc_times_in_the_zone_of_the_run_clock():
    frame = pd.DataFrame({"t": ["2026-11-01T03:00:00Z", "2026-11-01T20:30:00+00:00", None]})
    assert _derive(frame, SHOW, _clock("Asia/Tokyo")) == ["01/11/2026 12:00", "02/11/2026 05:30", ""]
    # no frozen clock (a replay / a run from before the clock): clock_of's default zone
    assert _derive(frame, SHOW) == ["01/11/2026 10:00", "02/11/2026 03:30", ""]


def test_a_malformed_run_clock_fails_the_step_named():
    bad = {"run_inputs": {"_param_clock": {"at": "2026-11-13T10:00:00", "tz": "Asia/Tokyo"}}}
    with pytest.raises(OperationError, match="run_zone"):
        _derive(pd.DataFrame({"t": ["2026-11-01T03:00:00Z"]}), SHOW, bad)


def test_a_column_named_run_zone_keeps_the_bare_name():
    frame = pd.DataFrame({"t": ["2026-11-01T03:00:00Z"], "run_zone": ["Asia/Tokyo"]})
    assert _derive(frame, SHOW, _clock("Europe/London")) == ["01/11/2026 12:00"]


def test_transform_derive_binds_run_zone_too():
    frame = pd.DataFrame({"t": [datetime(2026, 11, 1, 3, 0)]})
    rule = {"type": "derive", "field": "s", "value": "dt_text(dt_in_zone(t, run_zone), 'HH:mm')"}
    out = asyncio.run(transform.execute({"rules": [rule]}, frame,
                                        OpContext(expr=ExprEngine(), extra=_clock("Asia/Tokyo"))))
    assert out["s"].tolist() == ["12:00"]
