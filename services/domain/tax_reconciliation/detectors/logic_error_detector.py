"""LogicErrorDetector — detect logic errors in invoice amounts.

Ported from:
  frtai-af/src/frtai_af/workflows/tax_reconciliation/detectors/logic_error_detector.py

Rules:
  - Rule 1: Tổng tiền chiết khấu (M) ≠ 0
  - Rule 2: Tổng tiền phí (N) ≠ 0
  - Rule 3: K + L - O ≠ 0 (DT + VAT ≠ TT)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Column aliases per spec
COL_M = "Tổng tiền chiết khấu"
COL_N = "Tổng tiền phí"
COL_K = "Tổng tiền chưa thuế"
COL_L = "Tổng tiền thuế"
COL_O = "Tổng tiền thanh toán"


@dataclass
class LogicErrorResult:
    """Result of logic error detection on CQT invoices."""

    total_flagged: int
    flagged_df: pd.DataFrame
    summary: str = ""

    def __post_init__(self) -> None:
        if not self.summary:
            self.summary = f"Found {self.total_flagged} invoice(s) with logic error(s)"


class LogicErrorDetector:
    """Detect logic errors: CKTM≠0, Phí≠0, DT+VAT-TT≠0."""

    def detect(self, df: pd.DataFrame) -> LogicErrorResult:
        """Detect financial logic errors in CQT data.

        Args:
            df: CQT DataFrame (should contain Tổng tiền chiết khấu, Tổng tiền phí,
                Tổng tiền chưa thuế, Tổng tiền thuế, Tổng tiền thanh toán).

        Returns:
            LogicErrorResult with flagged_df (rows with errors) and total_flagged.
        """
        if df.empty:
            return LogicErrorResult(
                total_flagged=0,
                flagged_df=pd.DataFrame(),
                summary="No CQT data to analyse",
            )

        work = df.copy()

        # Ensure numeric for all money columns
        for col in [COL_M, COL_N, COL_K, COL_L, COL_O]:
            if col in work.columns:
                work[col] = pd.to_numeric(work[col], errors="coerce").fillna(0)
            else:
                work[col] = 0

        if "Ghi_chu" not in work.columns:
            work["Ghi_chu"] = ""
        work["Ghi_chu"] = work["Ghi_chu"].fillna("").astype(str)

        # Rule 1: M ≠ 0 (Chiết khấu thương mại)
        r1 = work[COL_M] != 0
        # Rule 2: N ≠ 0 (Phí)
        r2 = work[COL_N] != 0
        # Rule 3: K + L - O ≠ 0 (DT + VAT ≠ TT)
        r3 = (work[COL_K] + work[COL_L] - work[COL_O]).abs() > 0.01

        mask = r1 | r2 | r3

        # Build note column vectorized
        notes = pd.Series("", index=work.index)
        for cond, label in [
            (r1, "Tổng tiền CKTM <>0"),
            (r2, "Tổng tiền phí <>0"),
            (r3, "DT + VAT <> TT"),
        ]:
            sep = np.where(notes == "", "", ", ")
            notes = notes.where(~cond, notes + sep + label)

        # Merge with existing Ghi_chu values
        existing = work["Ghi_chu"].fillna("").astype(str)
        final_sep = np.where(existing == "", "", "; ")
        work.loc[mask, "Ghi_chu"] = (existing + final_sep + notes)[mask]

        flagged = work[mask].reset_index(drop=True)

        return LogicErrorResult(
            total_flagged=int(len(flagged)),
            flagged_df=flagged,
            summary=(
                f"Found {len(flagged)} invoice(s) with logic error(s)"
                if len(flagged) else "No logic errors detected"
            ),
        )
