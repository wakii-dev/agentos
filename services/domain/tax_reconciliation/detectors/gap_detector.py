"""GapDetector — detect gaps in consecutive invoice numbers within the same invoice series.

Ported from:
  frtai-af/src/frtai_af/workflows/tax_reconciliation/detectors/gap_detector.py
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class GapDetectorResult:
    """Result of gap detection on CQT invoices."""

    total_flagged: int
    flagged_df: pd.DataFrame
    summary: str = ""

    def __post_init__(self) -> None:
        if not self.summary:
            self.summary = f"Found {self.total_flagged} invoice number gap(s)"


class GapDetector:
    """Detect missing invoice numbers (gaps) within the same invoice series group."""

    def detect(self, df: pd.DataFrame) -> GapDetectorResult:
        """Detect invoice number gaps in CQT data.

        Args:
            df: CQT DataFrame with at least 'Số hóa đơn' and 'Ký hiệu HĐ' columns.

        Returns:
            GapDetectorResult with flagged_df (rows at gap boundaries) and total_flagged.
        """
        if df.empty or "Số hóa đơn" not in df.columns:
            empty_df = df.iloc[0:0].copy() if not df.empty else pd.DataFrame()
            return GapDetectorResult(
                total_flagged=0,
                flagged_df=empty_df,
                summary="No CQT data to analyse",
            )

        work = df.copy()
        # Use Ký hiệu HĐ if present, else Ký hiệu hóa đơn (CQT raw column name)
        series_col = None
        for candidate in ("Ký hiệu HĐ", "Ký hiệu hóa đơn"):
            if candidate in work.columns:
                series_col = candidate
                break

        # Convert invoice number to numeric
        if work["Số hóa đơn"].dtype.kind not in "if":
            work["Số hóa đơn"] = pd.to_numeric(work["Số hóa đơn"], errors="coerce")
        work = work.dropna(subset=["Số hóa đơn"])

        sort_by = (
            [series_col, "Ngày lập", "Số hóa đơn"]
            if series_col and "Ngày lập" in work.columns
            else (["Số hóa đơn"] if series_col is None else [series_col, "Số hóa đơn"])
        )
        work = work.sort_values([c for c in sort_by if c in work.columns]).reset_index(drop=True)

        # Check_KHHD: same invoice series as previous row?
        if series_col:
            work["Check_KHHD"] = np.where(
                work[series_col].eq(work[series_col].shift(1)),
                "Cung_KH",
                "Khac_KH",
            )
        else:
            work["Check_KHHD"] = "Cung_KH"

        # Check_Lung: diff between consecutive invoice numbers
        work["Check_Lung"] = work["Số hóa đơn"].diff()

        # Flag: gap != 1 AND same invoice series
        mask = (work["Check_Lung"] != 1) & (work["Check_KHHD"] == "Cung_KH")
        result = work[mask].reset_index(drop=True)

        if "Ghi_chu" not in result.columns:
            result["Ghi_chu"] = ""
        gap_int = result["Check_Lung"].astype("Int64")
        result["Ghi_chu"] = ("HĐ lủng: gap " + gap_int.astype("string")).fillna("").astype(object)

        return GapDetectorResult(
            total_flagged=int(len(result)),
            flagged_df=result.drop(columns=["Check_KHHD", "Check_Lung"], errors="ignore"),
            summary=(
                f"Found {len(result)} invoice number gap(s)"
                if len(result) else "No invoice number gaps detected"
            ),
        )
