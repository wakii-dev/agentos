"""Long Châu Tax — Report generation.

Expected output files per docx:
- File [042026_sales_report_01-02] (.csv) — reconciled sales report
- TBD: BU confirm exact output filename convention
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def write_reports(
    output_dir: str | Path,
    *,
    reconcile_result: Any,
    discrepancy_result: Any,
) -> dict[str, str]:
    """Write reconciliation report files.

    Args:
        output_dir: Directory for output files.
        reconcile_result: Result from reconcile step.
        discrepancy_result: Result from anomaly detection.

    Returns:
        Dict mapping artifact name to file path.

    Raises:
        NotImplementedError: Pending BU confirmation on output format and filenames.
    """
    raise NotImplementedError(
        "TBD: BU confirm — output filename convention "
        "(e.g. 042026_sales_report_01-02.csv) and sheet structure"
    )
