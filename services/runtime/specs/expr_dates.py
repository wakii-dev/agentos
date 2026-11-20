"""Date-shift primitives of the expression language: ``dt_add_days``, ``dt_add`` and
``dt_add_months`` (spec hr-07a-econtract-import-prep R-14), ``dt_in_zone`` (spec
ams-inc-15-1-aegis, GitLab #2047). Split out of ``expr_engine`` (size
budget); the engine still registers them so the audited surface is one list.

Same contract as the other ``dt_*`` primitives (see ``expr_engine``): every name is prefixed
``dt_`` so a column cannot shadow it, a value arrives already parsed (``coerce_scalar`` never
guesses a text format) and a missing moment yields ``None``. Pure + deterministic: no I/O,
no clock, no randomness.
"""

from __future__ import annotations

import calendar
import math
import numbers
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from services.runtime.datetime_util import coerce_scalar

from .expr_language import CallShape, VocabEntry
from .expr_text import _expr_errors


def _dt_add_days(value: Any, days: Any) -> Any:
    """*value* shifted by *days* (may be negative / fractional-free). ``None``-safe."""
    moment = coerce_scalar(value)
    if moment is None:
        return None
    try:
        n = int(days)
    except (TypeError, ValueError):
        return None
    return moment + timedelta(days=n)


def _dt_add(value: Any, days: Any = 0, hours: Any = 0, minutes: Any = 0, seconds: Any = 0) -> Any:
    """*value* shifted by an offset. The general form the idiom rewrite maps ``+ Timedelta(
    days=…, hours=…)`` onto (``dt_add_days`` covers only whole days). ``None``-safe."""
    moment = coerce_scalar(value)
    if moment is None:
        return None
    try:
        return moment + timedelta(
            days=int(days), hours=int(hours), minutes=int(minutes), seconds=int(seconds)
        )
    except (TypeError, ValueError):
        return None


def _month_count(months: Any) -> int | None:
    """*months* as an ``int``; ``None`` when it is missing (``None``, NaN, ``pd.NA`` — the
    empty cell of a number column); a value that is not a whole number fails loud."""
    if months is None or (isinstance(months, float) and math.isnan(months)):
        return None
    if type(months).__name__ == "NAType":  # pandas.NA without importing pandas here
        return None
    if not isinstance(months, bool) and isinstance(months, numbers.Integral):
        return int(months)  # int and numpy integers (np.int64 from an int column)
    if isinstance(months, float) and months.is_integer():
        return int(months)
    syntax_error, _limit = _expr_errors()
    raise syntax_error("dt_add_months needs a whole number of months")


def _dt_add_months(value: Any, months: Any) -> Any:
    """*value* shifted by whole *months* (may be negative). A day past the target month's end
    becomes its last day (31/01 + 1 → 28/02 or 29/02). A missing moment or month count
    (``None`` / NaN / ``pd.NA``) → ``None``; a month count that is not a whole number
    (``1.5``, ``'12'``, ``true``) fails loud instead of being truncated."""
    moment = coerce_scalar(value)
    count = None if moment is None else _month_count(months)
    if moment is None or count is None:
        return None
    year, month0 = divmod(moment.year * 12 + moment.month - 1 + count, 12)
    month = month0 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def _dt_in_zone(value: Any, zone: Any) -> Any:
    """*value* as the wall-clock time of the IANA *zone* (naive, like every parsed moment). A
    naive moment is read as UTC: a column declared ``ISO8601`` holds UTC with its offset
    dropped (``datetime_util.parse_series``). ``zone`` is usually the run-scoped ``run_zone``.
    A missing moment → ``None``; a zone that is not an IANA name fails loud (checked before
    the moment, so an all-empty column does not hide a mistyped zone)."""
    try:
        target = ZoneInfo(zone) if isinstance(zone, str) and zone.strip() else None
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: a zone directory name
        target = None
    if target is None:
        syntax_error, _limit = _expr_errors()
        raise syntax_error(f"dt_in_zone needs an IANA zone name (e.g. run_zone), got {zone!r}")
    moment = coerce_scalar(value)
    if moment is None:
        return None
    aware = value if isinstance(value, datetime) and value.tzinfo is not None else None
    aware = aware or moment.replace(tzinfo=timezone.utc)
    return aware.astimezone(target).replace(tzinfo=None)


DATE_FUNCTIONS = {"dt_add_days": _dt_add_days, "dt_add": _dt_add,
                  "dt_add_months": _dt_add_months, "dt_in_zone": _dt_in_zone}
DATE_CALL_SHAPES: dict[str, tuple[CallShape, ...]] = {
    "dt_add_days": (CallShape(2, 2),),
    "dt_add": (CallShape(1, 5, allowed_keywords=("days", "hours", "minutes", "seconds")),),
    "dt_add_months": (CallShape(2, 2),),
    "dt_in_zone": (CallShape(2, 2),),
}
DATE_VOCAB = {
    "dt_add_days": VocabEntry("dt_add_days(value, days)", "datetime", "propagate",
                              "Dời một thời điểm đi số ngày (âm hoặc dương); null → null.",
                              "Shift a moment by a number of days (may be negative); null → null.",
                              "dt_add_days(col['Ngày'], 1)", DATE_CALL_SHAPES["dt_add_days"]),
    "dt_add": VocabEntry("dt_add(value, days=0, hours=0, minutes=0, seconds=0)", "datetime", "propagate",
                         "Dời một thời điểm theo ngày/giờ/phút/giây; null → null.",
                         "Shift a moment by days/hours/minutes/seconds; null → null.",
                         "dt_add(col['Mốc'], hours=2)", DATE_CALL_SHAPES["dt_add"]),
    "dt_add_months": VocabEntry(
        "dt_add_months(value, months)", "datetime", "propagate",
        "Dời một thời điểm đi số tháng (âm hoặc dương); ngày vượt cuối tháng đích lấy ngày "
        "cuối tháng; null → null.",
        "Shift a moment by whole months (may be negative); a day past the target month's end "
        "becomes its last day; null → null.",
        "dt_add_months(col['Ngày'], 12)", DATE_CALL_SHAPES["dt_add_months"]),
    "dt_in_zone": VocabEntry(
        "dt_in_zone(value, zone)", "datetime", "propagate",
        "Đổi một thời điểm UTC (cột khai ISO8601) sang giờ của múi giờ zone — thường là "
        "run_zone, múi giờ của lượt chạy; null → null.",
        "A UTC moment (an ISO8601-declared column) as the wall-clock time of zone — usually "
        "run_zone, the run's zone; null → null.",
        "dt_text(dt_in_zone(col['Thời gian'], run_zone), 'dd/MM/yyyy HH:mm')",
        DATE_CALL_SHAPES["dt_in_zone"]),
}
