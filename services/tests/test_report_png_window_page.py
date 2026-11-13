"""Report png page layout for a row window (GitLab #2047, spec ams-inc-15-1-aegis).

An 11-row ledger window split over two PDF pages (header repeated in the stacked image) and its
long text column was the narrowest. Real renders (reportlab + pymupdf, bundled font), synthetic
rows, no infra. Each test is red with the pre-#2047 renderer (A4 landscape, 1-inch margins,
spare room to header labels before body cells).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pymupdf
import pytest

from services.runtime.operations import report
from services.runtime.operations.base import OpContext
from services.runtime.report_delivery import renderers
from services.runtime.specs.expr_engine import ExprEngine

COLUMNS = ["STT", "Ngày giao dịch", "Mô tả", "Mã giao dịch / mã đơn", "Hệ thống", "Số tiền",
           "Điểm giao dịch", "Điểm thực", "Nhà thuốc", "Dòng chính"]
INFO = [{"label": "Mã đơn", "value": "99001000000000000009999"},
        {"label": "SĐT khách", "value": "0000000000"},
        {"label": "Tên khách hàng", "value": "Khách Mẫu"},
        {"label": "Kết luận", "value": "Chưa hoàn điểm voucher của đơn huỷ (mẫu): chuyển PL xử lý"},
        {"label": "Nguồn", "value": "Đọc từ lịch sử điểm (dữ liệu mẫu) lúc chạy lượt run_mock "
                                    "— không phải ảnh chụp màn hình"}]


def _window(rows: int) -> pd.DataFrame:
    return pd.DataFrame([{
        "STT": i + 1, "Ngày giao dịch": f"{i + 1:02d}/11/2026 10:00",
        "Mô tả": ("Hoàn điểm voucher hủy đơn chưa hoàn tất" if i == 3
                  else f"Tích điểm đơn hàng-990010000000000000{i:05d}"),
        "Mã giao dịch / mã đơn": f"990010000000000000{i:05d}", "Hệ thống": "LoyaltyApp",
        "Số tiền": 100000, "Điểm giao dịch": 100, "Điểm thực": 100,
        "Nhà thuốc": "99001", "Dòng chính": "x" if i == 3 else "–"} for i in range(rows)])


def _pdf(monkeypatch, frame: pd.DataFrame) -> bytes:
    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    params = {"columns": COLUMNS, "deliverables": [{
        "channel": "download", "format": "png", "filename": "points.png",
        "title": "Lịch sử tích / tiêu điểm của khách — đơn 99001000000000000009999",
        "source_note": "Đã đọc 40 / 40 giao dịch mới nhất. Lưới: các giao dịch của đơn (tô vàng) "
                       "và tối đa 15 giao dịch quanh, mới nhất trước.",
        "info": INFO, "highlight": {"column": "Dòng chính", "equals": "x"}}]}
    asyncio.run(report.execute(params, frame, OpContext(expr=ExprEngine())))
    return captured[0]


@pytest.mark.parametrize("rows", [11, 16])
def test_a_16_row_window_with_its_heading_is_one_page(monkeypatch, rows):
    """Red before #2047: 11 such rows already took 2 pages (header repeated mid-image)."""
    with pymupdf.open(stream=_pdf(monkeypatch, _window(rows)), filetype="pdf") as document:
        assert document.page_count == 1
        assert document[0].get_text().count("Mã giao dịch") == 1  # one header row


def test_the_long_text_column_of_a_window_stays_on_one_line(monkeypatch):
    """The body text gets its room before a header label does: every description is one line
    (a wrapped header costs one line, a wrapped body column one line on every row)."""
    with pymupdf.open(stream=_pdf(monkeypatch, _window(16)), filetype="pdf") as document:
        lines = [line for block in document[0].get_text("dict")["blocks"]
                 for line in block.get("lines", [])]
        texts = ["".join(span["text"] for span in line["spans"]) for line in lines]
        for i in range(16):
            assert f"Tích điểm đơn hàng-990010000000000000{i:05d}" in texts or i == 3


def test_body_cells_take_the_room_before_the_header_labels():
    measure = lambda text: 10.0 * len(text)  # noqa: E731
    pad = renderers._CELL_PADDING_PT
    header = ["Điểm giao dịch", "1", "2", "3"]           # a long label over short numbers
    text = ["Mô tả", *(["một câu mô tả dài vừa"] * 3)]   # a long body over a short label
    total = 2 * pad + 210 + 60
    flag, desc = renderers._column_widths([header, text], measure, total, head=1)
    assert desc == pytest.approx(210 + pad)  # every body line whole …
    assert flag == pytest.approx(total - desc)  # … the header label wraps
    # one body row (no more rows than the header): the old order, labels count like cells
    flag1, desc1 = renderers._column_widths([header[:2], text[:2]], measure, total, head=1)
    assert (flag1, desc1) == tuple(renderers._column_widths([header[:2], text[:2]], measure,
                                                            total))


def test_the_png_tile_is_a3_portrait_without_print_margins(monkeypatch):
    with pymupdf.open(stream=_pdf(monkeypatch, _window(2)), filetype="pdf") as document:
        page = document[0]
        assert (round(page.rect.width), round(page.rect.height)) == (842, 1191)
        left = min(word[0] for word in page.get_text("words"))
        assert left < 72 / 2  # the 1-inch print margin is gone
