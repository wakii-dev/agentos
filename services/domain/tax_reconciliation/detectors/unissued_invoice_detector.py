"""UnissuedInvoiceDetector — detect rows missing invoice symbol or red invoice number.

Ported from:
  frtai-af/src/frtai_af/workflows/tax_reconciliation/detectors/unissued_invoice_detector.py
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class UnissuedInvoiceResult:
    """Result of unissued invoice detection in BI data."""

    total_flagged: int
    flagged_df: pd.DataFrame
    summary: str = ""

    def __post_init__(self) -> None:
        if not self.summary:
            self.summary = f"Found {self.total_flagged} sale(s) without a matching invoice"


class UnissuedInvoiceDetector:
    """Detect BI rows where invoice symbol or red invoice number is empty/null."""

    def detect(self, df: pd.DataFrame) -> UnissuedInvoiceResult:
        """Detect BI rows with missing invoice symbol or red invoice number.

        A row is flagged when 'Ký hiệu HĐ' or 'Số Hóa Đơn Đỏ' is blank/null.

        Args:
            df: BI DataFrame (transformed output from BiTransformer).

        Returns:
            UnissuedInvoiceResult with flagged_df (rows missing invoices).
        """
        if df.empty:
            return UnissuedInvoiceResult(
                total_flagged=0,
                flagged_df=pd.DataFrame(),
                summary="No BI data to analyse",
            )

        kh = df.get("Ký hiệu HĐ", pd.Series(dtype=str))
        so = df.get("Số Hóa Đơn Đỏ", pd.Series(dtype=str))

        kh_missing = kh.isna() | (kh.astype(str).str.strip() == "")
        so_missing = so.isna() | (so.astype(str).str.strip() == "")

        mask = kh_missing | so_missing
        flagged = df[mask].reset_index(drop=True)

        return UnissuedInvoiceResult(
            total_flagged=int(len(flagged)),
            flagged_df=flagged,
            summary=(
                f"Found {len(flagged)} sale(s) without a tax invoice"
                if len(flagged) else "All BI sales records have corresponding invoices"
            ),
        )
