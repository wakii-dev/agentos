"""HR Performance — Review detectors.

Detects:
- Rating distribution anomalies (all-5s, forced ranking violations)
- Incomplete reviews (missing goals, missing peer feedback)
- Manager-employee rating discrepancy
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PerformanceReviewResult:
    """Result of performance review analysis."""

    issues: list[dict[str, Any]] = field(default_factory=list)
    total_reviews: int = 0
    flagged_count: int = 0


def detect_rating_anomalies(
    reviews: list[dict[str, Any]],
    *,
    scale_max: int = 5,
) -> PerformanceReviewResult:
    """Detect rating distribution anomalies.

    Flags managers who give all-max or all-min ratings (lack of differentiation).

    Args:
        reviews: List with keys: employee_id, manager_id, self_rating, manager_rating.
        scale_max: Maximum rating value.
    """
    # Group by manager
    by_manager: dict[str, list[dict[str, Any]]] = {}
    for r in reviews:
        mgr = r.get("manager_id", "unknown")
        by_manager.setdefault(mgr, []).append(r)

    issues: list[dict[str, Any]] = []
    for mgr_id, mgr_reviews in by_manager.items():
        if len(mgr_reviews) < 3:
            continue
        ratings = [r.get("manager_rating", 0) for r in mgr_reviews]
        if all(rt == scale_max for rt in ratings):
            issues.append({
                "manager_id": mgr_id,
                "issue_type": "all_max_ratings",
                "count": len(mgr_reviews),
            })
        elif all(rt == 1 for rt in ratings):
            issues.append({
                "manager_id": mgr_id,
                "issue_type": "all_min_ratings",
                "count": len(mgr_reviews),
            })

    return PerformanceReviewResult(
        issues=issues,
        total_reviews=len(reviews),
        flagged_count=len(issues),
    )


def detect_incomplete_reviews(
    reviews: list[dict[str, Any]],
    *,
    min_goals: int = 3,
    min_peer_reviews: int = 2,
) -> PerformanceReviewResult:
    """Detect reviews missing required components.

    Args:
        reviews: List with keys: employee_id, goals_count, peer_review_count.
        min_goals: Minimum goals required.
        min_peer_reviews: Minimum peer reviews required.
    """
    issues: list[dict[str, Any]] = []
    for r in reviews:
        flags: list[str] = []
        if r.get("goals_count", 0) < min_goals:
            flags.append("insufficient_goals")
        if r.get("peer_review_count", 0) < min_peer_reviews:
            flags.append("insufficient_peer_reviews")
        if flags:
            issues.append({**r, "issue_type": "incomplete", "flags": flags})

    return PerformanceReviewResult(
        issues=issues,
        total_reviews=len(reviews),
        flagged_count=len(issues),
    )
