"""TaxReconciler — Reconcile CQT (tax authority) data vs BI data.

Produces the DS_HD_Lech output with 19 columns per Spec 7.4.
Applies rules from ChainConfig: filter "Tích hợp" (integrated) invoices
+ tolerance 100 VND.

Ported from:
  frt-aix-bo-af/src/frt_aix_bo_af/workflows/tax_reconciliation/reconciler.py
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .core import ChainConfig

logger = logging.getLogger(__name__)

# 19 output columns per spec 7.4 (A–S)
OUTPUT_COLUMNS = [
    "MAP", "Ký hiệu HĐ", "Số hóa đơn", "Số Đơn Hàng", "Số đơn hàng RSA",
    "BI_NgayHD", "BI_DT", "BI_VAT", "BI_TT",
    "CQT_NgayHD", "CQT_DT", "CQT_VAT", "CQT_TT",
    "CL_NgayHD", "CL_DT", "CL_VAT", "CL_TT",
    "Phan_loai", "Ghi_chu",
]

# Phan_loai labels (spec 3.4.18) — wording must match spec exactly.
PL_ONLY_BI = "Có trên BI, không có trên CQT"
PL_ONLY_CQT = "Không có trên BI, có trên CQT"
PL_DIFF_DATE = "Chênh lệch Ngày HD"
PL_DIFF_AMOUNT = "Chênh lệch Tiền"


@dataclass
class ReconciliationResult:
    """Result of the BI vs CQT reconciliation."""

    row_count: int
    df: pd.DataFrame
    matched_count: int = 0
    unmatched_cqt_count: int = 0
    unmatched_bi_count: int = 0
    summary: str = ""

    def __post_init__(self) -> None:
        if not self.summary:
            self.summary = (
                f"Reconciled {self.row_count} rows: "
                f"{self.matched_count} matched, "
                f"{self.unmatched_cqt_count} CQT-only, "
                f"{self.unmatched_bi_count} BI-only"
            )


class TaxReconciler:
    """
    Reconciler for Tax reconciliation: CQT (tax authority) vs BI (FPTShop).

    - Join on MAP key (outer join on composite key)
    - Compute CL_NgayHD, CL_DT, CL_VAT, CL_TT delta columns
    - Assign Phan_loai based on _merge status + threshold
    - Filter: keep only "Tích hợp" integrated invoices with discrepancies
      exceeding tolerance, or one-side-only rows
    """

    def __init__(
        self,
        chain: ChainConfig | None = None,
        config: dict | None = None,
        segment: str = "default",
        duplicate_key_mode: str = "warn",
    ) -> None:
        self.chain = chain
        self.segment = segment
        self.duplicate_key_mode = duplicate_key_mode

        if config is not None:
            # New path: config from workflow step definition
            self.config = config
        elif chain is not None:
            # Legacy path: config from chain registry (will be removed)
            self.config = chain.get_rules("tax_reconciliation", segment)
        else:
            raise ValueError(
                "TaxReconciler requires either config dict or chain. "
                "No implicit defaults."
            )

    # ── Public entry point ────────────────────────────────────────────────────

    def reconcile(
        self,
        bi_df: pd.DataFrame,
        cqt_df: pd.DataFrame,
        output_path: str | None = None,
    ) -> ReconciliationResult:
        """Reconcile BI vs CQT on MAP composite key.

        Args:
            bi_df: Transformed BI DataFrame (has MAP, Ký hiệu HĐ, Số Đơn Hàng, …)
            cqt_df: Transformed CQT DataFrame (has MAP, Ký hiệu HĐ, Ngày lập, …)
            output_path: Excel output file path (DS_HD_Lech.xlsx)

        Returns:
            ReconciliationResult with the filtered 19-column DataFrame and stats.
        """
        # --- Rename columns to avoid collision before merge ---
        bi_renamed = bi_df.rename(columns={
            "Ngày Cập Nhật Doanh Thu": "BI_NgayHD",
            "Doanh Số Thực": "BI_DT",
            "VAT": "BI_VAT",
            "Thành Tiền": "BI_TT",
            "Ký hiệu HĐ": "BI_KyHieuHD",
            "Số Hóa Đơn Đỏ": "BI_SoHoaDon",
        })

        cqt_renamed = cqt_df.rename(columns={
            "Ngày lập": "CQT_NgayHD",
            "Tổng tiền chưa thuế": "CQT_DT",
            "Tổng tiền thuế": "CQT_VAT",
            "Tổng tiền thanh toán": "CQT_TT",
            "Ký hiệu HĐ": "CQT_KyHieuHD",
            "Số hóa đơn": "CQT_SoHoaDon",
        })

        # --- Select relevant columns for merge ---
        bi_cols = [
            "MAP", "BI_KyHieuHD", "BI_SoHoaDon", "Số Đơn Hàng", "Số đơn hàng RSA",
            "BI_NgayHD", "BI_DT", "BI_VAT", "BI_TT",
        ]
        cqt_cols = [
            "MAP", "CQT_KyHieuHD", "CQT_SoHoaDon",
            "CQT_NgayHD", "CQT_DT", "CQT_VAT", "CQT_TT",
        ]

        bi_select = bi_renamed[[c for c in bi_cols if c in bi_renamed.columns]].copy()
        cqt_select = cqt_renamed[[c for c in cqt_cols if c in cqt_renamed.columns]].copy()

        # --- Aggregate duplicate MAP keys before merging ---
        bi_select = _aggregate_duplicate_maps(bi_select, ["BI_DT", "BI_VAT", "BI_TT"])
        cqt_select = _aggregate_duplicate_maps(cqt_select, ["CQT_DT", "CQT_VAT", "CQT_TT"])

        # --- Outer join on MAP composite key ---
        if "MAP" not in bi_select.columns or "MAP" not in cqt_select.columns:
            logger.warning("MAP key column missing — returning empty reconciliation")
            empty = pd.DataFrame(columns=OUTPUT_COLUMNS)
            _write_excel(empty, output_path)
            return ReconciliationResult(row_count=0, df=empty, summary="Missing MAP key")

        merged = bi_select.merge(
            cqt_select,
            on="MAP",
            how="outer",
            indicator=True,
        )

        # --- Compute differences and Phan_loai ---
        result_df = self._compute_differences(merged)

        # --- Apply filter rules ---
        result_df = self._apply_filters(result_df)

        # --- Write output ---
        _write_excel(result_df, output_path)

        matched = int((merged["_merge"] == "both").sum())
        bi_only = int((merged["_merge"] == "left_only").sum())
        cqt_only = int((merged["_merge"] == "right_only").sum())

        logger.info(
            "Reconciled: %d discrepancy rows (merged: %d matched, %d BI-only, %d CQT-only) → %s",
            len(result_df), matched, bi_only, cqt_only, output_path or "(no output)",
        )

        return ReconciliationResult(
            row_count=len(result_df),
            df=result_df,
            matched_count=matched,
            unmatched_cqt_count=cqt_only,
            unmatched_bi_count=bi_only,
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _compute_differences(self, merged_df: pd.DataFrame) -> pd.DataFrame:
        """Compute CL delta columns + Phan_loai, build 19-column output (spec 7.4)."""
        df = merged_df.copy()

        # Fallback Ký hiệu HĐ applied to ALL rows (both/left_only/right_only)
        # so that filter_integrated works correctly per BR-05.
        bi_kh = df.get("BI_KyHieuHD", pd.Series(index=df.index, dtype=object))
        cqt_kh = df.get("CQT_KyHieuHD", pd.Series(index=df.index, dtype=object))
        df["Ký hiệu HĐ"] = bi_kh.where(bi_kh.notna() & (bi_kh != ""), cqt_kh).fillna("")

        # Invoice number — prefer BI, fallback to CQT (keep nullable Int64)
        bi_so = df.get("BI_SoHoaDon", pd.Series(index=df.index, dtype="Int64"))
        cqt_so = df.get("CQT_SoHoaDon", pd.Series(index=df.index, dtype="Int64"))
        bi_so_num = (
            bi_so if str(bi_so.dtype) == "Int64"
            else pd.to_numeric(bi_so, errors="coerce").astype("Int64")
        )
        cqt_so_num = (
            cqt_so if str(cqt_so.dtype) == "Int64"
            else pd.to_numeric(cqt_so, errors="coerce").astype("Int64")
        )
        df["Số hóa đơn"] = bi_so_num.where(bi_so_num.notna(), cqt_so_num)

        # Ensure numeric
        for col in ["BI_DT", "BI_VAT", "BI_TT", "CQT_DT", "CQT_VAT", "CQT_TT"]:
            if col in df.columns and df[col].dtype.kind not in "if":
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # CL_NgayHD — when one side is NaT, keep as NA (treated as different downstream).
        bi_date_raw = df.get("BI_NgayHD")
        cqt_date_raw = df.get("CQT_NgayHD")
        bi_date = (
            bi_date_raw
            if bi_date_raw is not None and hasattr(bi_date_raw, "dt") and bi_date_raw.dtype.kind == "M"
            else pd.to_datetime(bi_date_raw, dayfirst=True, errors="coerce")
        )
        cqt_date = (
            cqt_date_raw
            if cqt_date_raw is not None and hasattr(cqt_date_raw, "dt") and cqt_date_raw.dtype.kind == "M"
            else pd.to_datetime(cqt_date_raw, dayfirst=True, errors="coerce")
        )
        date_diff = bi_date - cqt_date
        if hasattr(date_diff, 'dt'):
            diff_days = date_diff.dt.days
        else:
            diff_days = pd.Series(pd.NA, index=df.index, dtype="Int64")
        df["CL_NgayHD"] = diff_days.astype("Int64")

        # CL_DT/VAT/TT — only compute for rows present on both sides.
        is_both = df["_merge"] == "both"
        for cl, bi_col, cqt_col in [
            ("CL_DT", "BI_DT", "CQT_DT"),
            ("CL_VAT", "BI_VAT", "CQT_VAT"),
            ("CL_TT", "BI_TT", "CQT_TT"),
        ]:
            if bi_col in df.columns and cqt_col in df.columns:
                df[cl] = (df[bi_col] - df[cqt_col]).where(is_both)
            else:
                df[cl] = pd.NA

        # Assign Phan_loai with 4-case priority (spec 3.4.18):
        # PL_ONLY_BI > PL_ONLY_CQT > PL_DIFF_DATE > PL_DIFF_AMOUNT
        tol = self.config["tolerance"]
        merge_arr = df["_merge"].to_numpy()
        both_mask = merge_arr == "both"
        date_diff_mask = both_mask & (df["CL_NgayHD"].fillna(0).to_numpy() != 0)
        amount_diff_mask = both_mask & (
            (df["CL_DT"].abs() > tol["CL_DT"]).to_numpy(na_value=False) |
            (df["CL_VAT"].abs() > tol["CL_VAT"]).to_numpy(na_value=False) |
            (df["CL_TT"].abs() > tol["CL_TT"]).to_numpy(na_value=False)
        )
        # date_diff has priority over amount_diff
        df["Phan_loai"] = np.select(
            [merge_arr == "left_only", merge_arr == "right_only", date_diff_mask, amount_diff_mask],
            [PL_ONLY_BI, PL_ONLY_CQT, PL_DIFF_DATE, PL_DIFF_AMOUNT],
            default="",
        )

        if "Ghi_chu" not in df.columns:
            df["Ghi_chu"] = ""

        # Fill missing optional columns
        for col in OUTPUT_COLUMNS:
            if col not in df.columns:
                df[col] = None

        return df[OUTPUT_COLUMNS]

    def _apply_filters(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply reconciliation rules from chain config."""
        ds = self.config.get("DS_KyHieuHD", {})
        tol = self.config.get("tolerance", {"CL_DT": 100, "CL_VAT": 100, "CL_TT": 100})

        # Rule 1: filter_integrated — keep only integrated invoices (suffix-based per BR-05)
        integrated_suffixes = ds.get("integrated_suffixes", [])
        if integrated_suffixes:
            suffix_mask = df["Ký hiệu HĐ"].str[-3:].fillna("").isin(integrated_suffixes)
            # Also keep left_only / right_only (one-side rows) regardless of suffix
            # (they represent missing invoices that must be reported)
            one_side_mask = df["Phan_loai"].isin([PL_ONLY_BI, PL_ONLY_CQT])
            df = df[suffix_mask | one_side_mask].reset_index(drop=True)

        # Rule 2: filter_has_difference — keep rows with discrepancies or one-side-only
        has_diff_mask = (
            df["CL_NgayHD"].isna() |
            (df["CL_NgayHD"].fillna(0) != 0) |
            (df["CL_DT"].abs() > tol["CL_DT"]) |
            (df["CL_VAT"].abs() > tol["CL_VAT"]) |
            (df["CL_TT"].abs() > tol["CL_TT"])
        )
        # One-side rows always have CL_NgayHD == NA so they're already kept by the first condition
        df = df[has_diff_mask].reset_index(drop=True)

        return df


# ── Module-level helpers ──────────────────────────────────────────────────────

def _aggregate_duplicate_maps(df: pd.DataFrame, sum_columns: list[str]) -> pd.DataFrame:
    """Aggregate duplicate MAP rows before reconciliation so facts are not dropped."""
    if "MAP" not in df.columns or not df["MAP"].duplicated().any():
        return df

    work = df.copy()
    available_sum_columns = [col for col in sum_columns if col in work.columns]
    for col in available_sum_columns:
        work[col] = pd.to_numeric(work[col], errors="coerce").fillna(0)

    agg_spec = {
        col: ("sum" if col in available_sum_columns else _first_non_empty)
        for col in work.columns
        if col != "MAP"
    }
    return work.groupby("MAP", as_index=False, dropna=False).agg(agg_spec)


def _first_non_empty(series: pd.Series) -> Any:
    values = series.dropna()
    if values.empty:
        return pd.NA
    non_empty = values[values.astype(str).str.strip() != ""]
    if non_empty.empty:
        return values.iloc[0]
    return non_empty.iloc[0]


def _write_excel(df: pd.DataFrame, path: str | None) -> None:
    """Write DataFrame to Excel, creating parent directories as needed."""
    if path is None:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        df.to_excel(str(p), index=False, engine="openpyxl")
    except ImportError:
        df.to_excel(str(p), index=False)
