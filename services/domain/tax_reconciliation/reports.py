"""Report helpers for the Finance tax reconciliation workflow.

Produces two error-report Excel workbooks:
  - HD_CQT_Loi.xlsx:  2 sheets — Du_Lieu_check (gap + logic flagged_df concat)
                                   + Chi_tiet_loi_lung
  - HD_BCBH_Loi.xlsx: 1 sheet  — BCBH_Loi (unissued_result.flagged_df)

Ported from:
  frt-aix-bo-af/src/frt_aix_bo_af/workflows/tax_reconciliation/reports.py
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

CQT_DETAIL_COLUMNS = [
    "Ký hiệu hóa đơn", "MST người bán", "Số HĐ lỗi", "Ngày HĐ lỗi",
    "Trạng thái CQT", "Mã tra cứu", "ID gói gửi CQT",
    "Mô tả lỗi gửi CQT", "Ghi chú",
]


def write_error_reports(
    output_dir: str | Path,
    *,
    gap_result: Any,
    logic_result: Any,
    unissued_result: Any,
    chi_tiet_rows: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Write CQT and BCBH error workbooks, even when a report has zero rows.

    Args:
        output_dir: Directory where output files will be written.
        gap_result: GapDetectorResult (has .flagged_df DataFrame).
        logic_result: LogicErrorResult (has .flagged_df DataFrame).
        unissued_result: UnissuedInvoiceResult (has .flagged_df DataFrame).
        chi_tiet_rows: Optional list of dicts for Chi_tiet_loi_lung sheet.

    Returns:
        Dict mapping artifact name to absolute file path.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # --- HD_CQT_Loi.xlsx: 2 sheets ---
    gap_df = _get_flagged_df(gap_result)
    logic_df = _get_flagged_df(logic_result)

    du_lieu_check = pd.concat(
        [gap_df, logic_df],
        ignore_index=True,
        sort=False,
    )

    chi_tiet_df = (
        pd.DataFrame(chi_tiet_rows)
        if chi_tiet_rows
        else pd.DataFrame(columns=CQT_DETAIL_COLUMNS)
    )

    cqt_path = output_dir / "HD_CQT_Loi.xlsx"
    _write_multisheet(
        cqt_path,
        [
            ("Du_Lieu_check", du_lieu_check),
            ("Chi_tiet_loi_lung", chi_tiet_df),
        ],
    )
    logger.info("Wrote HD_CQT_Loi.xlsx (%d du_lieu_check rows)", len(du_lieu_check))

    # --- HD_BCBH_Loi.xlsx: 1 sheet ---
    unissued_df = _get_flagged_df(unissued_result)

    bcbh_path = output_dir / "HD_BCBH_Loi.xlsx"
    _write_multisheet(
        bcbh_path,
        [("BCBH_Loi", unissued_df)],
    )
    logger.info("Wrote HD_BCBH_Loi.xlsx (%d rows)", len(unissued_df))

    return {
        "HD_CQT_Loi": str(cqt_path),
        "HD_BCBH_Loi": str(bcbh_path),
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _get_flagged_df(result: Any) -> pd.DataFrame:
    """Extract flagged_df from a detector result object or fallback."""
    if result is None:
        return pd.DataFrame()
    # New-style result dataclasses (GapDetectorResult, LogicErrorResult, etc.)
    flagged = getattr(result, "flagged_df", None)
    if flagged is not None and isinstance(flagged, pd.DataFrame):
        return flagged
    # Legacy: try to reconstruct from list-of-dicts attributes
    for attr in ("gaps", "errors", "unissued"):
        rows = getattr(result, attr, None)
        if rows is not None:
            return pd.DataFrame(rows)
    if isinstance(result, pd.DataFrame):
        return result
    return pd.DataFrame()


def _write_multisheet(
    path: Path,
    sheets: list[tuple[str, pd.DataFrame]],
) -> None:
    """Write a multi-sheet Excel file using openpyxl."""
    try:
        with pd.ExcelWriter(str(path), engine="openpyxl") as writer:
            for sheet_name, df in sheets:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
    except ImportError:
        # openpyxl unavailable — write first sheet only (test fallback)
        if sheets:
            sheets[0][1].to_excel(str(path), index=False)
