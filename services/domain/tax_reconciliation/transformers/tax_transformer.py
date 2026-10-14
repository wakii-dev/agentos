"""TaxTransformer — Merge and normalize CQT (tax authority) data.

Merges File1 (HDDT / Hoa_Don_Dien_Tu_*) + File2 (HDMTT / Hoa_Don_May_Tinh_Tien_*)
into one DataFrame, creates the MAP composite key, and normalizes dates/numbers.

Spec: skiprows=5 for CQT Excel, FILE2_COL_MAP column remapping, template code == "1",
      8-digit zero-padded invoice number in MAP key.

Ported from:
  frtai-af/src/frtai_af/workflows/tax_reconciliation/transformers/tax_transformer.py
"""
from __future__ import annotations

import logging
from collections import defaultdict
from pathlib import Path

import pandas as pd

from services.runtime.csv_io import read_excel_robust

logger = logging.getLogger(__name__)

# Standard columns after merge (File 1 — 19 columns)
FILE1_COLUMNS = [
    "STT", "Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày lập",
    "MST người bán", "Tên người bán", "MST người mua", "Tên người mua",
    "Địa chỉ người mua", "Tổng tiền chưa thuế", "Tổng tiền thuế",
    "Tổng tiền chiết khấu", "Tổng tiền phí", "Tổng tiền thanh toán",
    "Đơn vị tiền tệ", "Tỷ giá", "Trạng thái hóa đơn", "Kết quả kiểm tra",
]

# Mapping File2 column positions (17 cols, 0-based) → File1 column positions
# Spec: A-J(F2) → A-J(F1), L-N(F2) → K-M(F1), O(F2) → O(F1), P-Q(F2) → R-S(F1)
FILE2_COL_MAP = {
    0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9,   # A-J → A-J
    11: 10, 12: 11, 13: 12,                                           # L-N → K-M
    14: 14,                                                            # O → O
    15: 17, 16: 18,                                                    # P-Q → R-S
}

# Required output columns
REQUIRED_OUTPUT_COLUMNS = [
    "MAP", "Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn",
    "Ngày lập", "Tổng tiền chưa thuế", "Tổng tiền thuế", "Tổng tiền thanh toán",
]


class TaxTransformer:
    """
    Transformer for CQT (tax authority) data.

    Input: 1–N xlsx files (Electronic invoices + POS invoices)
    Output: Normalized DataFrame with MAP key.

    File naming convention:
      - Hoa_Don_Dien_Tu_*.xlsx  → File1 (HDDT)
      - Hoa_Don_May_Tinh_Tien_*.xlsx → File2 (HDMTT)
    """

    def run(self, raw_data: list[Path] | Path | dict) -> pd.DataFrame:
        """Full pipeline: merge files, transform, validate.

        Accepts:
          - list[Path] — list of CQT file paths
          - dict[str, list[Path]] — multi-entity mode {entity_id: [files]}
        """
        if isinstance(raw_data, dict):
            return self._run_multi_entity(raw_data)
        if isinstance(raw_data, Path):
            raw_data = [raw_data]
        return self._run_from_files(raw_data)

    def _run_multi_entity(self, entity_files: dict) -> pd.DataFrame:
        """Load and merge files from multiple entities, adding Entity column."""
        frames = []
        for entity_id, files in entity_files.items():
            df = self._merge_files(list(files))
            df = self.transform(df)
            df["Entity"] = entity_id
            frames.append(df)

        result = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        self._validate_output(result)
        return result

    def _run_from_files(self, files: list[Path]) -> pd.DataFrame:
        """Load and merge CQT files then transform.

        Supports multi-entity: groups files by parent dir, merges each pair,
        then concatenates all.
        """
        # Group files by parent directory (each entity has its own subdir)
        groups: dict[Path, list[Path]] = defaultdict(list)
        for f in files:
            groups[f.parent].append(f)

        frames = []
        for _parent, group_files in groups.items():
            group_files.sort(key=lambda p: p.name)  # Dien_Tu first, May_Tinh_Tien second
            df = self._merge_files(group_files)
            df = self.transform(df)
            frames.append(df)

        result = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        self._validate_output(result)
        return result

    @staticmethod
    def _read_excel_fast(path: Path, **kwargs) -> pd.DataFrame:
        """Read xlsx via the ONE shared robust Excel reader (D-1, ``csv_io``).

        Routes through ``read_excel_robust`` instead of a duplicated calamine→default
        ``pd.read_excel`` fallback. The CQT path reads the RAW grid and places columns by
        spec position itself, so it forwards ``header``/``skiprows`` through explicitly
        (the merge always calls with ``header=None, skiprows=5``). When ``header`` IS
        supplied (always, here) it WINS over auto-detection — the caller is the header
        authority. ``kwargs`` (``nrows`` etc.) pass through unchanged.
        """
        return read_excel_robust(path, **kwargs)

    def _merge_files(self, files: list[Path]) -> pd.DataFrame:
        """Merge HDDT (File1) + HDMTT (File2) chunks according to spec column mapping.

        Supports N>=1 files: extractor may bisect a date range on persistent 504,
        producing multiple chunks per kind. Classifies by filename prefix and
        concatenates all chunks within each kind before merging.
        """
        target_cols = 19

        # Classify files by kind via filename prefix
        f1_files = [f for f in files if f.name.startswith("Hoa_Don_Dien_Tu_") or "hddt" in f.name.lower()]
        f2_files = [f for f in files if f.name.startswith("Hoa_Don_May_Tinh_Tien_") or "mtt" in f.name.lower()]

        # Backward compat: if classification yields nothing (older naming),
        # fall back to positional order.
        if not f1_files and not f2_files:
            f1_files = files[:1]
            f2_files = files[1:2]

        # Load and standardize HDDT chunks
        f1_parts: list[pd.DataFrame] = []
        for f in f1_files:
            df = self._read_excel_fast(f, header=None, skiprows=5)
            df = df.iloc[1:].reset_index(drop=True)
            df.columns = range(len(df.columns))
            for i in range(len(df.columns), target_cols):
                df[i] = None
            df = df[list(range(target_cols))]
            f1_parts.append(df)
        df1 = (
            pd.concat(f1_parts, ignore_index=True)
            if f1_parts
            else pd.DataFrame(columns=range(target_cols))
        )

        if not f2_files:
            df1.columns = FILE1_COLUMNS
            return df1

        # Load HDMTT chunks and map columns to File1 structure
        f2_parts: list[pd.DataFrame] = []
        for f in f2_files:
            df = self._read_excel_fast(f, header=None, skiprows=5)
            df = df.iloc[1:].reset_index(drop=True)
            df.columns = range(len(df.columns))
            mapped = pd.DataFrame(index=df.index, columns=range(target_cols))
            for src_col, dst_col in FILE2_COL_MAP.items():
                if src_col < len(df.columns):
                    mapped[dst_col] = df[src_col]
            f2_parts.append(mapped)

        merged = pd.concat([df1] + f2_parts, ignore_index=True)
        merged.columns = FILE1_COLUMNS
        return merged

    def transform(self, raw_data: pd.DataFrame) -> pd.DataFrame:
        """Normalize data and create MAP key.

        Steps:
        1. Filter template code == "1"  (Spec 1.2)
        2. Drop rows with null invoice number
        3. Zero-pad Số hóa đơn to 8 digits in MAP key
        4. Build MAP = mẫu_số + ký_hiệu + số_hd_8digits
        5. Build Ký hiệu HĐ = mẫu_số + ký_hiệu
        6. Normalize Ngày lập to dd/MM/yyyy
        """
        df = raw_data.copy()

        # Spec 1.2: Keep only invoices where template code == "1"
        df["Ký hiệu mẫu số"] = df["Ký hiệu mẫu số"].astype(str).str.strip()
        df = df[df["Ký hiệu mẫu số"] == "1"].reset_index(drop=True)

        # Drop rows where invoice number is NaN
        df = df.dropna(subset=["Số hóa đơn"]).reset_index(drop=True)

        # Keep invoice number as nullable Int64
        df["Số hóa đơn"] = pd.to_numeric(df["Số hóa đơn"], errors="coerce").astype("Int64")

        # Ensure template code and invoice symbol are clean strings
        df["Ký hiệu mẫu số"] = df["Ký hiệu mẫu số"].astype(str).str.strip()
        df["Ký hiệu hóa đơn"] = df["Ký hiệu hóa đơn"].astype(str).str.strip()

        # MAP key = [template code] + [invoice symbol] + [invoice number 8 digits]
        # Zero-pad only for MAP; do not overwrite the original invoice number column
        so_hd_str = df["Số hóa đơn"].astype("string").str.zfill(8).fillna("").astype(object)
        df["MAP"] = df["Ký hiệu mẫu số"] + df["Ký hiệu hóa đơn"] + so_hd_str

        # Combined invoice symbol = [template code] + [invoice symbol]
        df["Ký hiệu HĐ"] = df["Ký hiệu mẫu số"] + df["Ký hiệu hóa đơn"]

        # Normalize issue date to dd/MM/yyyy
        df["Ngày lập"] = pd.to_datetime(
            df["Ngày lập"], dayfirst=True, errors="coerce"
        ).dt.strftime("%d/%m/%Y")

        # Ensure numeric money columns
        for col in ["Tổng tiền chưa thuế", "Tổng tiền thuế", "Tổng tiền thanh toán"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

        return df

    def _validate_output(self, df: pd.DataFrame) -> None:
        """Raise ValueError if required columns are missing."""
        missing = [c for c in REQUIRED_OUTPUT_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"TaxTransformer output missing columns: {missing}")
