"""HR Performance — Report generation."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .detectors import PerformanceReviewResult


def generate_performance_report(
    results: list[PerformanceReviewResult],
    *,
    period: str = "",
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate consolidated performance review report.

    Returns:
        Report dict with summary and flagged issues.
    """
    all_issues: list[dict[str, Any]] = []
    total_reviews = 0
    for r in results:
        all_issues.extend(r.issues)
        total_reviews = max(total_reviews, r.total_reviews)

    report = {
        "report_type": "hr.performance_review",
        "period": period,
        "total_reviews": total_reviews,
        "total_issues": len(all_issues),
        "issues_by_type": _group_by_type(all_issues),
        "details": all_issues,
    }

    if output_dir:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        report_file = out_path / f"performance_review_{period or 'latest'}.json"
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        report["artifact_path"] = str(report_file)

    return report


def _group_by_type(issues: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for i in issues:
        t = i.get("issue_type", "unknown")
        counts[t] = counts.get(t, 0) + 1
    return counts
