"""Long Châu COD GSM — Report generation.

Expected output files per docx:
- File [1131003_GSM_0105] (.xlsx) — main reconciliation output
- File [chenhlech_ddmmyyyy.xlsx] — discrepancy report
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
    """Write COD GSM reconciliation reports.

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
        "TBD: BU confirm — output filenames '1131003_GSM_ddMM.xlsx' "
        "and 'chenhlech_ddmmyyyy.xlsx' exact naming convention and sheet structure"
    )
