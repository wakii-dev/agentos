"""Mask sensitive data in sample files for UAT.

Replaces tax IDs (MST) and customer/company names with synthetic values.
Preserves file structure and column layout so the pipeline still works.

Usage:
    python -m services.tests.uat._mask_data
"""
from __future__ import annotations

import hashlib
import random
import re
import shutil
from pathlib import Path

import pandas as pd

try:
    import openpyxl  # noqa: F401
except ImportError:
    pass

SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_data"
OUTPUT_DIR = Path(__file__).resolve().parent / "fixtures" / "uat-sample-data"

# Synthetic replacements
_FAKE_NAMES = [
    "Công ty TNHH UAT Alpha", "Công ty CP UAT Beta", "Công ty TNHH UAT Gamma",
    "Cửa hàng UAT Delta", "Công ty TNHH UAT Epsilon", "DN Tư nhân UAT Zeta",
    "Công ty CP UAT Eta", "Công ty TNHH UAT Theta", "Cửa hàng UAT Iota",
    "Công ty TNHH UAT Kappa",
]

_FAKE_ADDRESSES = [
    "123 Đường UAT, Q.1, TP.HCM", "456 Đường Test, Q.3, TP.HCM",
    "789 Đường Demo, Q.7, TP.HCM", "101 Đường Fixture, Q.Bình Thạnh, TP.HCM",
    "202 Đường Sample, Q.Tân Bình, TP.HCM",
]


def _mask_mst(val: str | None) -> str:
    """Replace MST with deterministic synthetic 10-digit tax ID."""
    if not val or pd.isna(val):
        return "0000000000"
    h = hashlib.md5(str(val).encode()).hexdigest()[:10]
    return re.sub(r"[a-f]", lambda m: str(ord(m.group()) % 10), h)


def _mask_name(val: str | None, idx: int) -> str:
    """Replace company/person name with synthetic value."""
    if not val or pd.isna(val):
        return "UAT Entity"
    return _FAKE_NAMES[idx % len(_FAKE_NAMES)]


def _mask_address(val: str | None, idx: int) -> str:
    if not val or pd.isna(val):
        return ""
    return _FAKE_ADDRESSES[idx % len(_FAKE_ADDRESSES)]


def mask_cqt_excel(src: Path, dst: Path) -> None:
    """Mask CQT Excel file (HDDT or MTT format)."""
    # Read raw with openpyxl to preserve structure
    df = pd.read_excel(src, skiprows=5, dtype=str)

    mst_cols = [c for c in df.columns if "MST" in c]
    name_cols = [c for c in df.columns if "Tên" in c]
    addr_cols = [c for c in df.columns if "Địa chỉ" in c]

    for col in mst_cols:
        df[col] = df[col].apply(_mask_mst)
    for col in name_cols:
        df[col] = [_mask_name(v, i) for i, v in enumerate(df[col])]
    for col in addr_cols:
        df[col] = [_mask_address(v, i) for i, v in enumerate(df[col])]

    # Write back — recreate with header rows from original
    from openpyxl import load_workbook
    wb = load_workbook(src)
    ws = wb.active

    # Data starts at row 7 (1-indexed: rows 1-5 are header/metadata, row 6 is column headers)
    data_start_row = 7
    for row_idx, (_, row) in enumerate(df.iterrows()):
        for col_idx, val in enumerate(row):
            ws.cell(row=data_start_row + row_idx, column=col_idx + 1, value=val)

    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)


def mask_bi_csv(src: Path, dst: Path) -> None:
    """Mask BI CSV file (UTF-16 LE, tab-separated)."""
    df = pd.read_csv(src, sep="\t", encoding="utf-16-le", dtype=str)

    # Mask any columns that might contain sensitive info
    for col in df.columns:
        if "Tỉnh" in col:
            df[col] = "TP.HCM"  # Normalize location

    dst.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(dst, sep="\t", encoding="utf-16-le", index=False)


def generate_all() -> dict[str, Path]:
    """Generate all masked UAT fixtures."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}

    # CQT HDDT
    src1 = SAMPLE_DIR / "CQT_File1_HDDT.xlsx"
    dst1 = OUTPUT_DIR / "CQT_HDDT_uat.xlsx"
    if src1.exists():
        mask_cqt_excel(src1, dst1)
        results["cqt_hddt"] = dst1

    # CQT MTT
    src2 = SAMPLE_DIR / "CQT_File2_MTT.xlsx"
    dst2 = OUTPUT_DIR / "CQT_MTT_uat.xlsx"
    if src2.exists():
        mask_cqt_excel(src2, dst2)
        results["cqt_mtt"] = dst2

    # BI FPTShop
    src3 = SAMPLE_DIR / "BI_FPTShop.csv"
    dst3 = OUTPUT_DIR / "BI_FPTShop_uat.csv"
    if src3.exists():
        mask_bi_csv(src3, dst3)
        results["bi"] = dst3

    return results


if __name__ == "__main__":
    results = generate_all()
    for k, v in results.items():
        print(f"  {k}: {v}")
    print("Done — masked UAT fixtures generated.")
