"""The periods of the ticket dashboard (spec insights-ticket-dashboard §Design 2, 9a; R-18).

Own file to keep ``insights_tickets`` under its 500-LOC budget (it re-exports every name here).

A period is a run of calendar days in Asia/Ho_Chi_Minh, the last day included; the previous
period has the same length just before it. The caller picks either a ``window`` (``today`` = today
vs yesterday by the hour; ``7`` / ``30`` / ``90`` = that many days ending today) or a free
``from`` / ``to`` pair of dates (any length; it replaces the window). Only ``today`` is hourly:
every longer or custom period is by day, however many days it holds.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
WINDOWS = ("today", "7", "30", "90")
DEFAULT_WINDOW = "7"


class InsightsQueryError(ValueError):
    """A query value the dashboard does not know (the route answers 422 naming ``field``)."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Period:
    first: date
    last: date
    hourly: bool

    @property
    def start(self) -> datetime:
        return datetime.combine(self.first, time(), TZ)

    @property
    def end(self) -> datetime:
        return datetime.combine(self.last + timedelta(days=1), time(), TZ)

    def as_json(self) -> dict[str, str]:
        return {"from": self.first.isoformat(), "to": self.last.isoformat()}

    def bucket_of(self, at: datetime) -> str:
        local = at.astimezone(TZ)
        return f"{local:%Y-%m-%dT%H}:00" if self.hourly else local.date().isoformat()

    def buckets(self, now: datetime) -> list[str]:
        """Every day (or hour) of the period that has begun by ``now``."""
        out, step = [], timedelta(hours=1) if self.hourly else timedelta(days=1)
        at = self.start
        while at < self.end and at <= now:
            out.append(self.bucket_of(at))
            at = at + step if self.hourly else datetime.combine(
                at.date() + timedelta(days=1), time(), TZ)
        return out


def check_window(window: str) -> str:
    if window not in WINDOWS:
        raise InsightsQueryError("window", f"window must be one of {list(WINDOWS)}")
    return window


def _day(value: date | str, field: str) -> date:
    """A calendar day: a ``date`` or an ISO ``YYYY-MM-DD`` string (anything else ⇒ 422)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise InsightsQueryError(field, f"{field} must be a date (YYYY-MM-DD)") from None


def periods_for(window: str | None, date_from: date | str | None, date_to: date | str | None,
                now: datetime) -> tuple[Period, Period]:
    """``(current, previous)``. A ``from`` / ``to`` pair replaces ``window`` (``None`` = the
    default window); the previous period is as long as the current one, just before it. ``from``
    after ``to`` ⇒ 422 naming ``from``; one of the two alone ⇒ 422 naming the missing one."""
    today = now.astimezone(TZ).date()
    if date_from is not None or date_to is not None:
        for field, value in (("from", date_from), ("to", date_to)):
            if value is None:
                raise InsightsQueryError(field, "from and to come together")
        first, last = _day(date_from, "from"), _day(date_to, "to")
        if first > last:
            raise InsightsQueryError("from", "from must not be after to")
        days = (last - first).days + 1
        try:
            return Period(first, last, False), Period(first - timedelta(days=days),
                                                      first - timedelta(days=1), False)
        except OverflowError:
            raise InsightsQueryError("from", "from is too far in the past") from None
    window = check_window(window if window is not None else DEFAULT_WINDOW)
    if window == "today":
        yesterday = today - timedelta(days=1)
        return Period(today, today, True), Period(yesterday, yesterday, True)
    n = int(window)
    first = today - timedelta(days=n - 1)
    return Period(first, today, False), Period(first - timedelta(days=n), first - timedelta(days=1),
                                               False)


def periods(window: str, now: datetime) -> tuple[Period, Period]:
    """``(current, previous)`` of a window: today = today vs the whole of yesterday, by the hour."""
    return periods_for(window, None, None, now)


__all__ = ["DEFAULT_WINDOW", "InsightsQueryError", "Period", "TZ", "WINDOWS", "check_window",
           "periods", "periods_for"]
