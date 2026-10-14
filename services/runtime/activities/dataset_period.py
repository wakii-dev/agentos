"""Deterministic reporting-period resolution for dataset reads."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from services.runtime.relative_date import resolve_relative

PERIOD_TOKENS = {
    "today": ("D", "D"),
    "week_prev": ("W-1:SOW", "W-1:EOW"),
    "wtd": ("D:SOW", "D"),
    "mtd": ("D:SOM", "D"),
    "month_prev": ("M-1:SOM", "M-1:EOM"),
    "ytd": ("D:SOY", "D"),
}


def resolve_dataset_period(
    period: str, now: date | datetime, *, max_lookback_days: int
) -> tuple[date, date]:
    if period not in PERIOD_TOKENS:
        raise ValueError(
            f"dataset_read: invalid period {period!r}; expected one of "
            f"{sorted(PERIOD_TOKENS)}"
        )
    if max_lookback_days < 0:
        raise ValueError("dataset_read: max lookback days must be non-negative")
    start_token, end_token = PERIOD_TOKENS[period]
    start = resolve_relative(start_token, now)
    end = resolve_relative(end_token, now)
    today = now.date() if isinstance(now, datetime) else now
    if start < today - timedelta(days=max_lookback_days):
        raise ValueError(
            f"dataset_read: period start {start.isoformat()} exceeds "
            f"the {max_lookback_days}-day lookback limit"
        )
    return start, end


__all__ = ["PERIOD_TOKENS", "resolve_dataset_period"]
