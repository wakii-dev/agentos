"""Goal status engine — expected trajectory + on/at-risk/off-track + progress%.

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.4 (T-09, R-08).

Pure functions over scalars + timestamps — no DB, no HTTP, fully unit-testable.

Status rule (the load-bearing contract, R-08; documented in §4.4)::

    expected(t) = baseline + (target - baseline)
                  * clamp((t - baseline_at) / (horizon - baseline_at), 0, 1)
    ratio = |realized - expected| / |target - baseline|      # 0 == perfectly on line
    moving_away = realized is on the WRONG side of expected w.r.t. the target
    on_track : ratio <= tol                                   # tol default 0.10
    at_risk  : tol < ratio <= 2*tol AND moving_away
    off_track: ratio > 2*tol OR realized regressed past baseline

``direction`` (increase|decrease) defines which side of ``expected`` is "behind".
For a ``decrease`` objective, realized ABOVE expected is behind; for ``increase``,
realized BELOW expected is behind. A realized value that has regressed past the
baseline (further from the target than the start) is always off_track.

Progress% (R-08): clamp((baseline - realized)/(baseline - target)) for decrease,
mirrored for increase, reported 0..100. Returns None when baseline == target
(degenerate objective — no measurable span).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal

Direction = Literal["increase", "decrease"]

ON_TRACK = "on_track"
AT_RISK = "at_risk"
OFF_TRACK = "off_track"


@dataclass(frozen=True)
class GoalStatus:
    """Computed status of an objective at one realized observation."""

    status: str  # on_track | at_risk | off_track
    expected_value: float
    realized_value: float
    gap: float  # realized - expected (signed)
    ratio: float  # |gap| / |target - baseline|
    progress_pct: float | None  # 0..100, None when span is zero
    behind: bool  # realized is on the wrong side of expected w.r.t. target

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "expected_value": round(self.expected_value, 6),
            "realized_value": round(self.realized_value, 6),
            "gap": round(self.gap, 6),
            "ratio": round(self.ratio, 6),
            "progress_pct": round(self.progress_pct, 2) if self.progress_pct is not None else None,
            "behind": self.behind,
        }


def _to_dt(v: datetime | date | str) -> datetime:
    """Coerce a date/datetime/ISO-string into a tz-aware UTC datetime."""
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, tzinfo=timezone.utc)
    if isinstance(v, str):
        s = v.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            # bare date string (YYYY-MM-DD)
            dt = datetime.fromisoformat(s + "T00:00:00")
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    raise TypeError(f"unsupported timestamp type: {type(v)!r}")


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def expected_value(
    *,
    baseline: float,
    target: float,
    baseline_at: datetime | date | str,
    horizon_date: datetime | date | str,
    at: datetime | date | str,
) -> float:
    """Expected value on the linear baseline→target trajectory at time ``at``.

    Before ``baseline_at`` the expected value is the baseline; after ``horizon``
    it is the target (clamped). A zero or inverted time span collapses to the
    target (the horizon has effectively passed).
    """
    t0 = _to_dt(baseline_at)
    t1 = _to_dt(horizon_date)
    t = _to_dt(at)
    span = (t1 - t0).total_seconds()
    if span <= 0:
        frac = 1.0
    else:
        frac = _clamp((t - t0).total_seconds() / span)
    return baseline + (target - baseline) * frac


def progress_fraction(*, baseline: float, target: float, realized: float) -> float | None:
    """Fraction 0..1 of the baseline→target span covered by ``realized``.

    Symmetric for increase/decrease: ``(baseline - realized)/(baseline - target)``
    works in both directions because the sign of ``(baseline - target)`` flips.
    Clamped to [0, 1]. None when baseline == target (no measurable span).
    """
    span = baseline - target
    if span == 0:
        return None
    return _clamp((baseline - realized) / span)


def compute_status(
    *,
    baseline: float,
    target: float,
    realized: float,
    direction: Direction,
    baseline_at: datetime | date | str,
    horizon_date: datetime | date | str,
    at: datetime | date | str,
    tolerance: float = 0.10,
) -> GoalStatus:
    """Classify realized-vs-expected into on_track / at_risk / off_track (R-08).

    ``tolerance`` is the fraction of ``|target - baseline|`` (the improvement
    span) that defines the on_track band; ``2 * tolerance`` is the at_risk ceiling.
    """
    exp = expected_value(
        baseline=baseline, target=target,
        baseline_at=baseline_at, horizon_date=horizon_date, at=at)
    span = abs(target - baseline)
    gap = realized - exp
    ratio = (abs(gap) / span) if span > 0 else 0.0

    # "behind" = realized is on the wrong side of the expected line w.r.t target.
    # decrease ⇒ we want realized to fall; realized ABOVE expected is behind.
    # increase ⇒ we want realized to rise; realized BELOW expected is behind.
    if direction == "decrease":
        behind = realized > exp
        regressed = realized > baseline  # went the wrong way past the start
    else:
        behind = realized < exp
        regressed = realized < baseline

    if not behind or ratio <= tolerance:
        # Ahead of the line (better than expected) OR inside the on_track band.
        # "Ahead" wins even when far from the line — being early is never at-risk.
        status = ON_TRACK
    elif regressed or ratio > 2 * tolerance:
        # Behind AND either past the baseline or beyond the at_risk ceiling.
        status = OFF_TRACK
    else:
        status = AT_RISK

    return GoalStatus(
        status=status,
        expected_value=exp,
        realized_value=realized,
        gap=gap,
        ratio=ratio,
        progress_pct=(
            None if (p := progress_fraction(baseline=baseline, target=target, realized=realized)) is None
            else p * 100.0
        ),
        behind=behind,
    )
