"""``clock_now`` operation — the system time at the moment the step runs
(spec jira-transition-start-date R-3, D-1; GitLab #3343).

Expressions only see ``run_date`` — the run's FROZEN start clock (``transform.py``), so a
step that waits overnight behind an approval still reads the start day. A step that needs
"now, when this step runs" (e.g. Start Date = the day a ticket is moved) reads it from this
op, the ONE place an operation reads the wall clock (every other op stays clock-free,
``base.py``). The value is the step's output: the next steps and a later look at the run
read that stored value, never the clock again.

Per input row it adds (overwriting a column of the same name):

- ``now_at``   — the instant, ISO-8601 with its UTC offset, second precision;
- ``now_date`` — the calendar day of that instant, ``yyyy-MM-dd``.

Both in ``params.tz`` (IANA name), else the run's zone — the zone of the run's parameter
clock, the same reading as ``run_zone`` (``_run_zone.py`` → ``run_param_check.clock_of``,
its documented default when the run has no clock). No input / an empty one (``None``, ``{}``,
``[]``, a 0-row frame — e.g. a write tool that returns nothing) ⇒ ONE row. Fail loud: an
unknown zone, a malformed run clock, an input that is not a table.

The clock is :func:`system_now` (a module function a test replaces), never a patched
``datetime``.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from .base import OpContext, OperationError, register

KIND = "clock_now"
NOW_AT, NOW_DATE = "now_at", "now_date"


def system_now() -> dt.datetime:
    """The system instant (UTC-aware) — the only wall-clock read of the operations."""
    return dt.datetime.now(dt.timezone.utc)


def _zone(params: dict, ctx: OpContext) -> ZoneInfo:
    name = params.get("tz")
    if name is None or name == "":
        from services.runtime.run_param_check import ParamClockInvalid, clock_of

        try:
            _at, name = clock_of((ctx.extra or {}).get("run_inputs"))
        except ParamClockInvalid as exc:
            raise OperationError(f"{KIND}: {exc}", kind=KIND) from exc
    if not isinstance(name, str):
        raise OperationError(f"{KIND}: tz must be an IANA zone name, got "
                             f"{type(name).__name__}", kind=KIND)
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise OperationError(f"{KIND}: unknown time zone {name!r}", kind=KIND) from exc


def _frame(data) -> pd.DataFrame:
    if data is None:
        return pd.DataFrame(index=[0])
    if isinstance(data, dict):
        return pd.DataFrame([data]) if data else pd.DataFrame(index=[0])
    if isinstance(data, list) and all(isinstance(r, dict) for r in data):
        data = pd.DataFrame(data)
    if not isinstance(data, pd.DataFrame):
        raise OperationError(f"{KIND} expects a table, an object or nothing, got "
                             f"{type(data).__name__}", kind=KIND)
    return data.reset_index(drop=True) if len(data) else pd.DataFrame(index=[0])


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    zone = _zone(params or {}, ctx)
    frame = _frame(data)
    now = system_now()
    if now.tzinfo is None:
        raise OperationError(f"{KIND}: the system clock returned a naive instant", kind=KIND)
    local = now.astimezone(zone)
    return frame.assign(**{NOW_AT: local.isoformat(timespec="seconds"),
                           NOW_DATE: local.strftime("%Y-%m-%d")})


__all__ = ["KIND", "NOW_AT", "NOW_DATE", "execute", "system_now"]
