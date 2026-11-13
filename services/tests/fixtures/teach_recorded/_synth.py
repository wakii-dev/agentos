"""Synthetic source rows for the teach_recorded fixtures (T-0 placeholder, AD-1).

Everything here is FABRICATED: seller/buyer codes are ``SYN-…`` placeholders, names are
"Khách hàng tổng hợp N", amounts come from a seeded PRNG. No real company, person, tax id
or amount. Only the column LAYOUT mirrors the e-invoice portal export and the BI
sales-detail export (headers taken from ``sample_data/``; no rows copied).

Pure data — no I/O. ``build_fixtures.py`` writes the files and computes the expected
outputs independently (plain pandas, not the runtime ops).
"""
from __future__ import annotations

import random

SEED = 20261021
PERIOD = "01/09/2026 - 30/09/2026"

EINVOICE_HEADER = [
    "STT", "Ký hiệu mẫu số", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày lập", "MST người bán",
    "Tên người bán", "MST người mua", "Tên người mua", "Địa chỉ người mua",
    "Tổng tiền chưa thuế", "Tổng tiền thuế", "Tổng tiền chiết khấu", "Tổng tiền phí",
    "Tổng tiền thanh toán", "Đơn vị tiền tệ", "Tỷ giá", "Trạng thái hóa đơn",
    "Kết quả kiểm tra",
]
BI_HEADER = [
    "Tỉnh/Thành Phố", "Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Số Đơn Hàng", "Số đơn hàng RSA",
    "Số chứng từ trả hàng", "Ngày Cập Nhật Doanh Thu", "Loại Đơn Hàng", "Doanh Số Thực",
    "VAT", "Thành Tiền",
]

#: (file code, invoice series, display city — data value only, row count)
BRANCHES = [
    ("branch_a", "C26TAA", "Hà Nội", 40),
    ("branch_b", "C26TBB", "Đà Nẵng", 34),
    ("branch_c", "C26TCC", "HCM", 28),
]
FORM_NO = "1"
STATUS_OK = "Hợp lệ"
STATUS_CANCEL = "Hóa đơn bị hủy"
#: invoice numbers (per branch) that are cancelled; one keeps an odd-cased/padded label.
CANCELLED = {"branch_a": [7, 23], "branch_b": [5, 18, 30], "branch_c": [11]}
ODD_CANCEL_LABEL = ("branch_b", 18, "  Hóa Đơn Bị HỦY ")
#: re-exported duplicates: (branch, invoice no) appended again with a messy key.
DUPLICATES = [("branch_a", 12), ("branch_b", 9), ("branch_c", 4)]
#: rows whose key cells carry whitespace / lower case / zero padding (NOT duplicates).
MESSY_KEYS = {"branch_a": [3, 31], "branch_b": [21], "branch_c": [17, 26]}

# BI deviations, keyed by (series, invoice no)
BI_MISSING = [("C26TAA", 15), ("C26TBB", 27), ("C26TCC", 8), ("C26TCC", 20)]  # only e-invoice
BI_SPLIT = [("C26TAA", 2), ("C26TAA", 19), ("C26TBB", 3), ("C26TCC", 13)]  # 2 BI lines
BI_DIFF = {  # Thành Tiền delta vs e-invoice total (tolerance 1000 VND)
    ("C26TAA", 6): 500, ("C26TAA", 28): 1000, ("C26TBB", 14): -300,  # within tolerance
    ("C26TAA", 33): 1001, ("C26TBB", 24): 50000, ("C26TCC", 2): -120000,  # over tolerance
    ("C26TCC", 22): 2000000,
}
BI_EXTRA = [("C26TAA", 41), ("C26TBB", 35), ("C26TBB", 36)]  # only BI (not exported)
BI_MESSY = [("C26TAA", 10), ("C26TBB", 7), ("C26TCC", 5)]  # ' 1c26t.. ' style key cells
BI_RETURNS = 4   # 'Trả hàng' rows (filtered out by the rule)
BI_DEPOSITS = 3  # 'Đặt cọc' rows without an invoice number (filtered out)


def _amount(rng: random.Random) -> tuple[int, int, int]:
    pre = rng.randrange(100, 50000) * 1000
    tax = pre * rng.choice((8, 10)) // 100
    return pre, tax, pre + tax


def einvoice_rows(rng: random.Random) -> dict[str, list[list]]:
    """Return ``{branch_code: [row, ...]}`` in EINVOICE_HEADER order."""
    out: dict[str, list[list]] = {}
    for code, series, city, n in BRANCHES:
        rows: list[list] = []
        for no in range(1, n + 1):
            pre, tax, total = _amount(rng)
            day = 1 + (no * 7) % 30
            status = STATUS_CANCEL if no in CANCELLED[code] else STATUS_OK
            if (code, no) == ODD_CANCEL_LABEL[:2]:
                status = ODD_CANCEL_LABEL[2]
            series_cell: str = series
            no_cell: int | str = no
            if no in MESSY_KEYS[code]:
                series_cell, no_cell = f" {series.lower()}", f"{no:07d} "
            rows.append([
                no, FORM_NO, series_cell, no_cell, f"{day:02d}/09/2026", "SYN-SELLER-01",
                "Công ty Tổng hợp Mẫu", f"SYN-BUYER-{no:04d}", f"Khách hàng tổng hợp {no}",
                city, pre, tax, 0, 0, total, "VND", 1, status, "Đạt",
            ])
        for dcode, dno in DUPLICATES:
            if dcode == code:
                dup = list(rows[dno - 1])
                dup[0] = len(rows) + 1
                dup[2], dup[3] = f"{series.lower()} ", f" {dno:08d}"
                rows.append(dup)
        out[code] = rows
    return out


def bi_rows(rng: random.Random, einv: dict[str, list[list]]) -> list[list]:
    """BI sales-detail lines (BI_HEADER order) derived from the e-invoice truth + the
    deliberate deviations above. Amount cells are plain integer strings (BI export)."""
    city_of = {series: city for _, series, city, _ in BRANCHES}
    lines: list[list] = []
    order = 0

    def line(series: str, no: int | None, kind: str, pre: int, vat: int, *,
             series_cell: str | None = None, return_doc: str = "") -> None:
        nonlocal order
        order += 1
        lines.append([
            city_of[series], series_cell if series_cell is not None else FORM_NO + series,
            "" if no is None else f"{no:08d}", f"SO-SYN-{order:06d}", f"RSA-SYN-{order:06d}",
            return_doc, f"{1 + order % 28:02d}/09/2026", kind, str(pre), str(vat),
            str(pre + vat),
        ])

    for code, series, _city, n in BRANCHES:
        for no in range(1, n + 1):
            src = einv[code][no - 1]
            if (series, no) in BI_MISSING:
                continue
            pre, tax = int(src[10]), int(src[11])
            if (series, no) in BI_SPLIT:
                half = (pre // 2000) * 1000
                line(series, no, "Bán lẻ", half, tax // 2)
                line(series, no, "Bán lẻ", pre - half, tax - tax // 2)
                continue
            delta = BI_DIFF.get((series, no), 0)
            messy = f" {FORM_NO}{series.lower()} " if (series, no) in BI_MESSY else None
            line(series, no, "Bán lẻ", pre + delta, tax, series_cell=messy)
    for series, no in BI_EXTRA:
        pre, tax, _ = _amount(rng)
        line(series, no, "Bán lẻ", pre, tax)
    for i in range(BI_RETURNS):
        series = BRANCHES[i % 3][1]
        pre, tax, _ = _amount(rng)
        line(series, 1 + i, "Trả hàng", -pre, -tax, return_doc=f"TH-SYN-{i + 1:04d}")
    for i in range(BI_DEPOSITS):
        series = BRANCHES[i % 3][1]
        line(series, None, "Đặt cọc", 500000, 0)
    rng.shuffle(lines)
    return lines


# ── generic second domain (R-17): warehouse stock vs stock ledger ────────────────
WAREHOUSES = [("wh_north", "KHO-B", 30), ("wh_central", "KHO-T", 26), ("wh_south", "KHO-N", 34)]
STOCK_HEADER = ["Mã kho", "Mã hàng", "Tên hàng", "ĐVT", "Vị trí", "Số lượng tồn", "Trạng thái"]
LEDGER_HEADER = ["Mã kho", "Mã hàng", "Tên hàng", "Tồn sổ sách"]
STOCK_ACTIVE, STOCK_STOPPED = "Đang kinh doanh", "Ngừng kinh doanh"
STOPPED = {"wh_north": [4, 19], "wh_central": [8], "wh_south": [2, 15, 29]}
SECOND_BIN = {"wh_north": [6, 21], "wh_central": [3], "wh_south": [10, 30]}  # item on 2 bins
MESSY_ITEM = {"wh_north": [11], "wh_central": [17, 22], "wh_south": [5]}
LEDGER_MISSING = [("KHO-B", 25), ("KHO-N", 12)]            # only in stock export
LEDGER_DIFF = {("KHO-B", 9): 3, ("KHO-T", 14): -1, ("KHO-N", 27): 10}
LEDGER_EXTRA = [("KHO-T", 27), ("KHO-N", 35), ("KHO-N", 36)]  # only in ledger
LEDGER_LOWER = [("KHO-B", 2), ("KHO-T", 5)]                 # lower-case item code


def stock_rows(rng: random.Random) -> dict[str, list[list]]:
    out: dict[str, list[list]] = {}
    for code, wh, n in WAREHOUSES:
        rows: list[list] = []
        for i in range(1, n + 1):
            item = f"SP-{i:04d}"
            if i in MESSY_ITEM[code]:
                item = f" sp-{i:04d}  "
            qty = rng.randrange(1, 400)
            status = STOCK_STOPPED if i in STOPPED[code] else STOCK_ACTIVE
            rows.append([wh, item, f"Mặt hàng tổng hợp {i}", "Cái", f"A-{i:02d}", qty, status])
            if i in SECOND_BIN[code]:
                rows.append([wh, f"sp-{i:04d} ", f"Mặt hàng tổng hợp {i}", "Cái",
                             f"B-{i:02d}", rng.randrange(1, 50), status])
        out[code] = rows
    return out


def ledger_rows(stock: dict[str, list[list]]) -> list[list]:
    """Book quantity per (warehouse, item) = physical total over all bins (+ deviations).
    Stopped items stay on the ledger (they surface as ledger-only after the stock filter)."""
    totals: dict[tuple[str, int], int] = {}
    for rows in stock.values():
        for wh, item, *_rest in rows:
            key = (wh, int(item.strip().split("-")[1]))
            totals[key] = totals.get(key, 0) + int(_rest[3])
    out: list[list] = []
    for (wh, i), qty in sorted(totals.items()):
        if (wh, i) in LEDGER_MISSING:
            continue
        code = f"sp-{i:04d}" if (wh, i) in LEDGER_LOWER else f"SP-{i:04d}"
        out.append([wh, code, f"Mặt hàng tổng hợp {i}", qty + LEDGER_DIFF.get((wh, i), 0)])
    for wh, i in LEDGER_EXTRA:
        out.append([wh, f"SP-{i:04d}", f"Mặt hàng tổng hợp {i}", 7 * i])
    return out
