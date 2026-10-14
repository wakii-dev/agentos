"""BiTransformer — Normalize internal BI data (BI FPTShop CSV).

File format: UTF-16 LE, tab-separated, values prefixed with ' (ASP.NET export artifact).
Spec: Group by N columns, Sum M columns, create MAP key.
Apply declarative bi_filters from step config (formerly rules.json).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from services.runtime.csv_io import read_csv_robust

logger = logging.getLogger(__name__)

# Default columns (used when config doesn't specify overrides)
_DEFAULT_GROUP_COLS = [
    "Tỉnh/Thành Phố",
    "Ký hiệu HĐ",
    "Số Hóa Đơn Đỏ",
    "Số Đơn Hàng",
    "Số đơn hàng RSA",
    "Số chứng từ trả hàng",
    "Ngày Cập Nhật Doanh Thu",
    "Loại Đơn Hàng",
]

_DEFAULT_SUM_COLS = ["Doanh Số Thực", "VAT", "Thành Tiền"]

# Required output columns
REQUIRED_OUTPUT_COLUMNS = [
    "MAP", "Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Số Đơn Hàng",
    "Số đơn hàng RSA", "Ngày Cập Nhật Doanh Thu",
    "Doanh Số Thực", "VAT", "Thành Tiền",
]


class BiTransformer:
    """Transformer for BI FPTShop data.

    Requires config dict with filters/group_columns/sum_columns.
    No fallback to file-based rules.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        if config is None:
            raise ValueError(
                "BiTransformer requires config dict. No fallback to rules.json. "
                "Pass config from workflow step definition."
            )
        self.config = config
        self.filters: list[dict] = config.get("filters", [])
        self.group_columns: list[str] = config.get("group_columns", _DEFAULT_GROUP_COLS)
        self.sum_columns: list[str] = config.get("sum_columns", _DEFAULT_SUM_COLS)
        self.encoding: str = config.get("encoding", "utf-16")
        self.separator: str = config.get("separator", "\t")

    def run(self, path: Path | str) -> pd.DataFrame:
        """Full pipeline: load file, transform, validate."""
        raw = self._load_file(Path(path))
        df = self.transform(raw)
        self._validate_output(df)
        return df

    def _load_file(self, path: Path) -> pd.DataFrame:
        """Load BI CSV with configured encoding and separator.

        Routes through the ONE shared robust reader (D-1, ``csv_io.read_csv_robust``)
        instead of a bare ``pd.read_csv`` — passing this domain's CONFIGURED
        ``encoding``/``separator`` as explicit overrides so the known BI export format
        (UTF-16-LE / TAB) is honored exactly, NOT re-detected. We do not lose the
        configured behavior; we just stop duplicating the pandas call.
        """
        logger.debug("Loading BI file: %s (enc=%s, sep=%r)", path, self.encoding, self.separator)
        return read_csv_robust(path, encoding=self.encoding, sep=self.separator)

    def transform(self, raw_data: pd.DataFrame) -> pd.DataFrame:
        """Group by configured columns, sum configured columns, create MAP key."""
        df = raw_data.copy()

        # Apply declarative filters from config
        df = self._apply_bi_filters(df)

        # Validate critical columns exist
        critical = ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ"]
        missing = [c for c in critical if c not in df.columns]
        if missing:
            raise ValueError(
                f"BI data missing required columns: {missing}. "
                f"Available: {list(df.columns)}"
            )

        # Strip leading ' (quote) from all group cols — ASP.NET export artifact
        for col in self.group_columns:
            if col in df.columns:
                df[col] = _clean_export_text(df[col])

        # Ensure numeric for sum columns
        for col in self.sum_columns:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

        # Ensure string for key columns
        df["Ký hiệu HĐ"] = df["Ký hiệu HĐ"].fillna("").astype(str).str.strip()
        df["Số Hóa Đơn Đỏ"] = df["Số Hóa Đơn Đỏ"].fillna("").astype(str).str.strip()

        # Validate sum columns exist
        available_sum = [c for c in self.sum_columns if c in df.columns]
        if not available_sum:
            raise ValueError(
                f"BI data missing sum columns. Need at least 1 of: {self.sum_columns}"
            )

        # Group by available group columns & aggregate
        available_group = [c for c in self.group_columns if c in df.columns]
        grouped = df.groupby(available_group, as_index=False, dropna=False)[available_sum].sum()

        # MAP key = [invoice symbol] + [red invoice number]
        grouped["Ký hiệu HĐ"] = grouped["Ký hiệu HĐ"].fillna("").astype(str)
        grouped["Số Hóa Đơn Đỏ"] = grouped["Số Hóa Đơn Đỏ"].fillna("").astype(str)
        grouped["MAP"] = grouped["Ký hiệu HĐ"] + grouped["Số Hóa Đơn Đỏ"]

        # Normalize revenue update date to dd/MM/yyyy
        if "Ngày Cập Nhật Doanh Thu" in grouped.columns:
            parsed = pd.to_datetime(
                grouped["Ngày Cập Nhật Doanh Thu"], dayfirst=True, errors="coerce"
            )
            formatted = parsed.dt.strftime("%d/%m/%Y")
            grouped["Ngày Cập Nhật Doanh Thu"] = formatted.where(parsed.notna(), None)

        return grouped

    def _apply_bi_filters(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply declarative filters from config."""
        for f in self.filters:
            col = f.get("column", "")
            if col not in df.columns:
                continue
            values = f.get("values", f.get("contains_all", []))
            match = f.get("match", "contains_all")
            action = f.get("action", "exclude")

            if match == "contains_all" and action == "exclude":
                col_lower = df[col].astype(str).str.lower()
                mask = pd.Series(True, index=df.index)
                for term in values:
                    mask = mask & col_lower.str.contains(term.lower(), na=False)
                df = df[~mask]
            elif match == "contains_any" and action == "exclude":
                col_lower = df[col].astype(str).str.lower()
                mask = pd.Series(False, index=df.index)
                for term in values:
                    mask = mask | col_lower.str.contains(term.lower(), na=False)
                df = df[~mask]
            elif match == "equals" and action == "exclude":
                df = df[~df[col].isin(values)]

        return df.reset_index(drop=True)

    def _validate_output(self, df: pd.DataFrame) -> None:
        """Raise ValueError if required columns are missing."""
        required = {"MAP", "Số Hóa Đơn Đỏ", "Ngày Cập Nhật Doanh Thu", "Thành Tiền"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"BiTransformer output missing columns: {missing}")


def _clean_export_text(series: pd.Series) -> pd.Series:
    """Clean ASP.NET CSV text fields — strip leading quotes and whitespace."""
    return series.astype("string").str.replace(r"^'+|^\s+|\s+$", "", regex=True)
