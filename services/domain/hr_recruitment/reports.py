"""HR Recruitment — Report generation."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .detectors import ScreeningResult


def generate_screening_report(
    result: ScreeningResult,
    *,
    position: str = "",
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate recruitment screening report.

    Returns:
        Report dict with summary and candidate details.
    """
    report = {
        "report_type": "hr.recruitment_screening",
        "position": position,
        "total_screened": result.total_screened,
        "passed": result.passed_count,
        "flagged": result.flagged_count,
        "pass_rate_pct": round(
            result.passed_count / result.total_screened * 100, 1
        ) if result.total_screened else 0,
        "candidates": result.candidates,
    }

    if output_dir:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        fname = f"screening_{position or 'report'}.json"
        report_file = out_path / fname
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        report["artifact_path"] = str(report_file)

    return report
