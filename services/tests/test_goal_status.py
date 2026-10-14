"""Unit tests for the goal status engine (R-08).

Pure-compute — no DB. Proves the expected-trajectory, on/at-risk/off-track bands,
and progress% boundaries for both increase + decrease objectives.
"""
from __future__ import annotations

from datetime import datetime, timezone

from services.runtime.analytics.goal_status import (
    compute_status,
    expected_value,
    progress_fraction,
)

T0 = "2026-01-01T00:00:00+00:00"
HORIZON = "2026-07-01"  # ~ +6 months
# midpoint of the window (≈ April 1) → expected at ~50% of trajectory.
MID = "2026-04-01T00:00:00+00:00"


def test_expected_value_linear_midpoint():
    # decrease objective: baseline 100 → target 50; midpoint expected ≈ 75.
    exp = expected_value(baseline=100.0, target=50.0, baseline_at=T0,
                         horizon_date=HORIZON, at=MID)
    assert 73.0 < exp < 77.0


def test_expected_clamps_before_and_after():
    before = expected_value(baseline=100.0, target=50.0, baseline_at=T0,
                            horizon_date=HORIZON, at="2025-12-01T00:00:00+00:00")
    after = expected_value(baseline=100.0, target=50.0, baseline_at=T0,
                           horizon_date=HORIZON, at="2027-01-01T00:00:00+00:00")
    assert before == 100.0  # clamped to baseline
    assert after == 50.0    # clamped to target


def test_progress_fraction_symmetric():
    # decrease: 100 → 50, realized 75 → 50% progress.
    assert progress_fraction(baseline=100.0, target=50.0, realized=75.0) == 0.5
    # increase: 0.2 → 0.8, realized 0.5 → 50% progress.
    assert abs(progress_fraction(baseline=0.2, target=0.8, realized=0.5) - 0.5) < 1e-9
    # clamps to [0,1]
    assert progress_fraction(baseline=100.0, target=50.0, realized=200.0) == 0.0
    assert progress_fraction(baseline=100.0, target=50.0, realized=10.0) == 1.0
    # zero span → None
    assert progress_fraction(baseline=50.0, target=50.0, realized=50.0) is None


def test_on_track_within_band():
    # realized exactly on the expected line (≈75) → on_track.
    gs = compute_status(baseline=100.0, target=50.0, realized=75.0,
                        direction="decrease", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.status == "on_track"
    assert 49.0 < gs.progress_pct < 51.0


def test_ahead_of_line_is_on_track():
    # realized well below expected (better than expected for a decrease) → on_track.
    gs = compute_status(baseline=100.0, target=50.0, realized=55.0,
                        direction="decrease", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.status == "on_track"
    assert gs.behind is False


def test_at_risk_band():
    # span = 50; tol band = 5; 2*tol = 10. expected ≈ 75. realized 83 →
    # gap ≈ 8 (ratio ≈ 0.16) and behind → at_risk.
    gs = compute_status(baseline=100.0, target=50.0, realized=83.0,
                        direction="decrease", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.status == "at_risk"
    assert gs.behind is True


def test_off_track_beyond_two_tol():
    # realized 95 → gap ≈ 20 (ratio ≈ 0.40 > 2*tol) → off_track.
    gs = compute_status(baseline=100.0, target=50.0, realized=95.0,
                        direction="decrease", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.status == "off_track"


def test_regressed_past_baseline_is_off_track():
    # realized worse than the baseline itself → always off_track.
    gs = compute_status(baseline=100.0, target=50.0, realized=120.0,
                        direction="decrease", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.status == "off_track"


def test_increase_direction_behind():
    # increase 0.2 → 0.8; expected at mid ≈ 0.5. realized 0.3 → behind, off the band.
    gs = compute_status(baseline=0.2, target=0.8, realized=0.3,
                        direction="increase", baseline_at=T0, horizon_date=HORIZON,
                        at=MID, tolerance=0.10)
    assert gs.behind is True
    assert gs.status in ("at_risk", "off_track")
