"""HR Payroll — Report generation.

Produces anomaly report as structured dict (for MinIO artifact upload).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .detectors import PayrollAnomalyResult


def generate_payroll_anomaly_report(
    results: list[PayrollAnomalyResult],
    *,
    period: str = "",
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate consolidated payroll anomaly report.

    Args:
        results: List of PayrollAnomalyResult from various detectors.
        period: Reporting period (e.g. "2026-05").
        output_dir: If provided, write JSON report to this directory.

    Returns:
        Report dict with summary and details.
    """
    all_anomalies = []
    total_records = 0
    for r in results:
        all_anomalies.extend(r.anomalies)
        total_records = max(total_records, r.total_records)

    report = {
        "report_type": "hr.payroll_anomaly",
        "period": period,
        "total_records_scanned": total_records,
        "total_anomalies": len(all_anomalies),
        "anomalies_by_type": _group_by_type(all_anomalies),
        "details": all_anomalies,
    }

    if output_dir:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        report_file = out_path / f"payroll_anomaly_{period or 'latest'}.json"
        report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        report["artifact_path"] = str(report_file)

    return report


def _group_by_type(anomalies: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for a in anomalies:
        t = a.get("anomaly_type", "unknown")
        counts[t] = counts.get(t, 0) + 1
    return counts
