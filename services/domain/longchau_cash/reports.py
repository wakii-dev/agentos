"""Long Châu Cash — Report generation.

Expected output files per docx:
- File [Lech_GOM] with sheet [CL_GOM]
- File [Lech_Thu] with sheet [CL_Thu]
- File [Lech_Chi] with sheet [CL_Chi]
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def write_reports(
    output_dir: str | Path,
    *,
    reconcile_gom_result: Any,
    reconcile_thu_result: Any,
    reconcile_chi_result: Any,
) -> dict[str, str]:
    """Write cash reconciliation reports (3 files).

    Args:
        output_dir: Directory for output files.
        reconcile_gom_result: Result from GOM reconcile step.
        reconcile_thu_result: Result from Thu reconcile step.
        reconcile_chi_result: Result from Chi reconcile step.

    Returns:
        Dict mapping artifact name to file path.

    Raises:
        NotImplementedError: Pending BU confirmation on output format.
    """
    raise NotImplementedError(
        "TBD: BU confirm — output filenames 'Lech_GOM.xlsx', 'Lech_Thu.xlsx', "
        "'Lech_Chi.xlsx' exact naming and sheet structure (CL_GOM, CL_Thu, CL_Chi)"
    )
