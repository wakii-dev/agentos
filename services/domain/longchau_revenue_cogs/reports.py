"""Long Châu Revenue/COGS — Report generation.

Expected output files per docx:
- File [ket_qua_doi_chieu_Exel] (.xlsx)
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
    """Write revenue/COGS reconciliation report.

    Args:
        output_dir: Directory for output files.
        reconcile_result: Result from reconcile step.
        discrepancy_result: Result from anomaly detection.

    Returns:
        Dict mapping artifact name to file path.

    Raises:
        NotImplementedError: Pending BU confirmation on output format.
    """
    raise NotImplementedError(
        "TBD: BU confirm — output filename 'ket_qua_doi_chieu_Exel.xlsx' "
        "sheet structure and column ordering"
    )
