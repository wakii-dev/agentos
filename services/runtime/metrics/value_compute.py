"""Pure-math helpers for the value-metrics pipeline (extracted from value_service).

Stateless, dependency-free functions: percentile interpolation, ms↔s conversion,
float coercion, and Asia/Ho_Chi_Minh trend-bucket boundary generation. Kept in a
separate module so :mod:`value_service` stays under the file-size guardrail and so
the bucketing/percentile math is independently unit-testable.

These are package-internal helpers (single-underscore names); they are imported by
:mod:`value_service` and are NOT part of the package's public surface.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _to_float(raw: str | None, default: float) -> float:
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _percentile(values: list[float], pct: int) -> float | None:
    """Linear-interpolation percentile. None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _ms_to_s(ms: float | None) -> float | None:
    return round(ms / 1000.0, 3) if ms is not None else None


def _bucket_boundaries(from_iso: str, to_iso: str, bucket: str) -> list[tuple[str, str, str]]:
    """Contiguous bucket boundaries in Asia/Ho_Chi_Minh (no gaps).

    Returns ``(start_iso, end_iso, label)`` triples covering [from, to).
    """
    start = _parse(from_iso).astimezone(_TZ)
    end = _parse(to_iso).astimezone(_TZ)
    out: list[tuple[str, str, str]] = []
    cur = _floor(start, bucket)
    while cur < end:
        nxt = _advance(cur, bucket)
        label = _label(cur, bucket)
        out.append((cur.isoformat(), nxt.isoformat(), label))
        cur = nxt
    return out


def _parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _floor(dt: datetime, bucket: str) -> datetime:
    if bucket == "day":
        return dt.replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket == "week":
        d = dt.replace(hour=0, minute=0, second=0, microsecond=0)
        return d - timedelta(days=d.weekday())
    return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)  # month


def _advance(dt: datetime, bucket: str) -> datetime:
    if bucket == "day":
        return dt + timedelta(days=1)
    if bucket == "week":
        return dt + timedelta(days=7)
    # month
    if dt.month == 12:
        return dt.replace(year=dt.year + 1, month=1)
    return dt.replace(month=dt.month + 1)


def _label(dt: datetime, bucket: str) -> str:
    if bucket == "month":
        return dt.strftime("%Y-%m")
    return dt.strftime("%Y-%m-%d")
