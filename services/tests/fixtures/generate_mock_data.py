"""Generate mock CQT + BI sample data for tests and demos.

Produces the exact file layout the real pipeline expects:
  - Hoa_Don_Dien_Tu_<date>.xlsx  — HĐDT invoices (File1, skiprows=5, template code=1)
  - Hoa_Don_May_Tinh_Tien_<date>.xlsx — HDMTT invoices (File2, 17-col format)
  - BI_FPTShop.csv       — BI sales export (UTF-16 LE, tab-separated)

The CQT files match the real CQT portal export format:
  - Row 0: title row (skipped by skiprows=5)
  - Rows 1-4: metadata rows (skipped by skiprows=5)
  - Row 5: column headers (index row consumed by skiprows)
  - Row 6+: data rows (iloc[1:] drops the first data row — spec quirk)

MAP key structure:
  CQT: Ký hiệu mẫu số (="1") + Ký hiệu hóa đơn + Số hóa đơn (8-digit zero-padded)
  BI:  Ký hiệu HĐ + Số Hóa Đơn Đỏ

Returns a dict of {key: Path}.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


# FILE1 columns (CQT portal HĐDT format, 19 columns)
FILE1_COLUMNS = [
    "STT", "Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày lập",
    "MST người bán", "Tên người bán", "MST người mua", "Tên người mua",
    "Địa chỉ người mua", "Tổng tiền chưa thuế", "Tổng tiền thuế",
    "Tổng tiền chiết khấu", "Tổng tiền phí", "Tổng tiền thanh toán",
    "Đơn vị tiền tệ", "Tỷ giá", "Trạng thái hóa đơn", "Kết quả kiểm tra",
]

# FILE2 columns (CQT portal HDMTT format, 17 columns)
FILE2_COLUMNS = [
    "STT", "Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày lập",
    "MST người bán", "Tên người bán", "MST người mua", "Tên người mua",
    "Địa chỉ người mua", "ID số",
    "Tổng tiền chưa thuế", "Tổng tiền thuế", "Tổng tiền chiết khấu",
    "Tổng tiền thanh toán", "Trạng thái hóa đơn", "Kết quả kiểm tra",
]

# BI export columns (must match GROUP_COLS + SUM_COLS expected by BiTransformer)
BI_COLUMNS = [
    "Tỉnh/Thành Phố",
    "Ký hiệu HĐ",
    "Số Hóa Đơn Đỏ",
    "Số Đơn Hàng",
    "Số đơn hàng RSA",
    "Số chứng từ trả hàng",
    "Ngày Cập Nhật Doanh Thu",
    "Loại Đơn Hàng",
    "Doanh Số Thực",
    "VAT",
    "Thành Tiền",
]

# FPTShop integrated suffix (from rules.json — must end with one of integrated_suffixes).
# In the CQT file: Ký hiệu mẫu số="1", Ký hiệu hóa đơn="MDA"
#   → Ký hiệu HĐ = "1"+"MDA" = "1MDA", MAP = "1MDA" + "00000001"
# In the BI file: Ký hiệu HĐ = "1MDA", MAP = "1MDA" + "00000001" (Số HĐ Đỏ zero-padded)
_DEFAULT_KY_HIEU = "1MDA"   # full combined symbol used in BI
_DEFAULT_CQT_KY_HIEU_HOA_DON = "MDA"  # just the serial part (Ký hiệu hóa đơn) for CQT


def _make_cqt_file1_df(
    ky_hieu_hoa_don: str = _DEFAULT_CQT_KY_HIEU_HOA_DON,
    start_num: int = 1,
    count: int = 20,
    date: str = "07/05/2026",
    logic_error_count: int = 0,
) -> pd.DataFrame:
    """Build a File1 (HĐDT) DataFrame matching the 19-column CQT portal format.

    ``logic_error_count`` invoices (the first N) carry a non-zero fee (``Tổng tiền phí``,
    added to the paid total), which ``LogicErrorDetector`` flags (rules 2 + 3) — so a run
    over this data reaches the tax template's resubmit approval gate (guard
    ``logic_result.total_flagged > 0``).

    Ký hiệu mẫu số = "1" (template code, MUST be "1" to pass Spec 1.2 filter).
    Ký hiệu hóa đơn = serial suffix (e.g. "MDA") — NOT including "1".
    MAP = "1" + "MDA" + zero_pad(num, 8) = "1MDA00000001"
    """
    rows = []
    for i in range(count):
        num = start_num + i
        pretax = 1_000_000 * (i + 1)
        tax = int(pretax * 0.1)
        fee = 10_000 if i < logic_error_count else 0
        total = pretax + tax + fee  # a fee also breaks DT + VAT = TT (rule 3)
        rows.append({
            "STT": i + 1,
            "Ký hiệu mẫu số": "1",
            "Ký hiệu hóa đơn": ky_hieu_hoa_don,
            "Số hóa đơn": num,
            "Ngày lập": date,
            "MST người bán": "0311609355",
            "Tên người bán": "FPTShop",
            "MST người mua": "9999999999",
            "Tên người mua": f"Khách hàng {num}",
            "Địa chỉ người mua": "Hà Nội",
            "Tổng tiền chưa thuế": pretax,
            "Tổng tiền thuế": tax,
            "Tổng tiền chiết khấu": 0,
            "Tổng tiền phí": fee,
            "Tổng tiền thanh toán": total,
            "Đơn vị tiền tệ": "VND",
            "Tỷ giá": 1,
            "Trạng thái hóa đơn": "Hợp lệ",
            "Kết quả kiểm tra": "Đạt",
        })
    return pd.DataFrame(rows, columns=FILE1_COLUMNS)


def _make_cqt_file2_df(
    ky_hieu: str = "BB",
    start_num: int = 1,
    count: int = 10,
    date: str = "07/05/2026",
) -> pd.DataFrame:
    """Build a File2 (HDMTT) DataFrame matching the 17-column CQT portal format."""
    rows = []
    for i in range(count):
        num = start_num + i
        pretax = 500_000 * (i + 1)
        tax = int(pretax * 0.1)
        total = pretax + tax
        rows.append({
            "STT": i + 1,
            "Ký hiệu mẫu số": "1",
            "Ký hiệu hóa đơn": ky_hieu,
            "Số hóa đơn": num,
            "Ngày lập": date,
            "MST người bán": "0311609355",
            "Tên người bán": "FPTShop",
            "MST người mua": "8888888888",
            "Tên người mua": f"Khách lẻ {num}",
            "Địa chỉ người mua": "Tp HCM",
            "ID số": f"ID{num:06d}",
            "Tổng tiền chưa thuế": pretax,
            "Tổng tiền thuế": tax,
            "Tổng tiền chiết khấu": 0,
            "Tổng tiền thanh toán": total,
            "Trạng thái hóa đơn": "Hợp lệ",
            "Kết quả kiểm tra": "Đạt",
        })
    return pd.DataFrame(rows, columns=FILE2_COLUMNS)


def _make_bi_df(
    ky_hieu: str = _DEFAULT_KY_HIEU,
    start_num: int = 1,
    count: int = 25,
    date: str = "07/05/2026",
) -> pd.DataFrame:
    """Build a BI DataFrame matching the FAF001 export schema.

    Ký hiệu HĐ = full combined symbol (mẫu_số + serial), e.g. "1MDA".
    Số Hóa Đơn Đỏ = zero-padded to 8 digits so MAP matches CQT MAP.
    MAP = "1MDA" + "00000001" = "1MDA00000001"
    """
    rows = []
    for i in range(count):
        num = start_num + i
        amount = 1_100_000 * (i + 1)
        vat = int(amount * 0.1 / 1.1)
        rows.append({
            "Tỉnh/Thành Phố": "Hà Nội",
            "Ký hiệu HĐ": ky_hieu,
            "Số Hóa Đơn Đỏ": str(num).zfill(8),  # zero-pad to match CQT MAP key
            "Số Đơn Hàng": f"ORD{num:06d}",
            "Số đơn hàng RSA": f"RSA{num:06d}",
            "Số chứng từ trả hàng": "",
            "Ngày Cập Nhật Doanh Thu": date,
            "Loại Đơn Hàng": "Bán lẻ",
            "Doanh Số Thực": amount - vat,
            "VAT": vat,
            "Thành Tiền": amount,
        })
    return pd.DataFrame(rows, columns=BI_COLUMNS)


def generate_mock_data(
    output_dir: str = "sample_data",
    date: str = "07/05/2026",
    cqt1_count: int = 20,
    cqt2_count: int = 10,
    bi_count: int = 25,
    ky_hieu: str = _DEFAULT_KY_HIEU,
    logic_error_count: int = 0,
) -> dict[str, Path]:
    """Generate mock CQT + BI files and write them to output_dir.

    Args:
        output_dir: Directory to write files to.
        date: Date string in DD/MM/YYYY format for all records.
        cqt1_count: Number of HDDT invoices (File1).
        cqt2_count: Number of HDMTT invoices (File2).
        bi_count: Number of BI sales records.
        ky_hieu: Invoice symbol used in Ký hiệu HĐ (BI) and Ký hiệu hóa đơn (CQT).
        logic_error_count: HĐDT invoices carrying a logic error (non-zero fee); 0 = clean.

    Returns:
        Dict with keys 'cqt1', 'cqt2', 'bi' mapping to Path objects.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # CQT File1 — HĐDT (Hoa_Don_Dien_Tu_ prefix required by TaxTransformer)
    # ky_hieu is the full combined symbol e.g. "1MDA"; extract just the serial part for CQT
    cqt_ky_hieu_hoa_don = ky_hieu[1:] if len(ky_hieu) > 1 else ky_hieu
    df_cqt1 = _make_cqt_file1_df(
        ky_hieu_hoa_don=cqt_ky_hieu_hoa_don, start_num=1, count=cqt1_count, date=date,
        logic_error_count=logic_error_count,
    )
    cqt1_path = out / "Hoa_Don_Dien_Tu_20260507.xlsx"
    _write_cqt_excel(df_cqt1, cqt1_path, sheet_title="Hóa đơn điện tử")

    # CQT File2 — HDMTT (Hoa_Don_May_Tinh_Tien_ prefix required by TaxTransformer)
    df_cqt2 = _make_cqt_file2_df(ky_hieu="BB", start_num=1, count=cqt2_count, date=date)
    cqt2_path = out / "Hoa_Don_May_Tinh_Tien_20260507.xlsx"
    _write_cqt_excel(df_cqt2, cqt2_path, sheet_title="Hóa đơn MTT")

    # BI file — UTF-16 LE, tab-separated CSV (required by BiTransformer)
    df_bi = _make_bi_df(ky_hieu=ky_hieu, start_num=1, count=bi_count, date=date)
    bi_path = out / "BI_FPTShop.csv"
    df_bi.to_csv(str(bi_path), index=False, encoding="utf-16", sep="\t")

    return {"cqt1": cqt1_path, "cqt2": cqt2_path, "bi": bi_path}


def _write_cqt_excel(df: pd.DataFrame, path: Path, sheet_title: str) -> None:
    """Write CQT DataFrame to Excel with 5 metadata rows (portal export format).

    Row structure (0-indexed):
      0: Export title      ┐
      1: Report period     │ skiprows=5 in TaxTransformer skips ALL of these
      2: Generated by      │
      3: (blank)           │
      4: (blank)           ┘
      5: Column headers    ← becomes df row 0, then dropped by iloc[1:]
      6+: Data rows        ← actual invoice data
    """
    try:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = sheet_title[:30]  # Excel sheet name max 31 chars

        # 5 pre-header rows (skiprows=5 will skip these)
        ws.append([f"BẢNG KÊ {sheet_title.upper()} — EXPORT"])
        ws.append(["Kỳ báo cáo: " + "07/05/2026 - 07/05/2026"])
        ws.append(["Xuất bởi: CQT Portal"])
        ws.append([])
        ws.append([])

        # Row 5 (0-indexed): column headers — consumed by iloc[1:] in TaxTransformer
        ws.append(list(df.columns))

        # Rows 6+: data rows (these are what the transformer actually reads)
        for row in df.itertuples(index=False):
            ws.append(list(row))

        wb.save(str(path))
    except ImportError:
        # Fallback: write without title rows (tests without openpyxl)
        df.to_excel(str(path), index=False)
