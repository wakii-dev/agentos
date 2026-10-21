"""csv_io read correctness: the capped (picker) read and the full (run) read agree, the
tidy pass reports what it cut, and the xlsx readers stop on an inflated-size ceiling.

TD-0173 (picker vs run columns), TD-0174 (trimmed rows reported), TD-0180 (no vacuous
table opener), TD-0181 (inflated-byte ceiling on sheet scans), TD-0183 (a money column of
1900–2099 amounts is data, not header labels).
"""
from __future__ import annotations

import io
import logging
import zipfile

import openpyxl

from services.runtime import _csv_io_xlsx, csv_io
from services.runtime.csv_io import (
    _locate_table_start,
    columns_with_values,
    detect_excel_header_row,
    read_excel_robust,
    read_merged_ranges,
    read_row_styles,
    trimmed_rows,
)


def _xlsx(rows: "list[list]", *, shared_strings: bool = False) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            if value is not None:
                ws.cell(row=r, column=c, value=value)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── TD-0173: the picker (row-capped) keeps exactly the columns the run (full read) keeps ──

def _sparse_column_sheet() -> bytes:
    # ``Unnamed: 1`` is blank in the first rows and filled only further down the sheet.
    rows = [["STT", None, "Số tiền"]] + [[i, None, i * 10] for i in range(1, 11)]
    rows.append([11, "ghi chú", 110])
    return _xlsx(rows)


def test_capped_read_keeps_a_column_that_is_filled_only_past_the_cap():
    content = _sparse_column_sheet()
    picker = read_excel_robust(content, max_rows=5, dtype=str)
    run = read_excel_robust(content, dtype=str)
    assert list(run.columns) == ["STT", "Unnamed: 1", "Số tiền"]
    assert list(picker.columns) == list(run.columns)


def test_capped_read_still_drops_a_blank_left_margin():
    # Table indented to column B: the margin is blank on EVERY row → dropped by both reads.
    rows = [[None, "STT", "Tên"]] + [[None, i, f"KH {i}"] for i in range(1, 12)]
    content = _xlsx(rows)
    picker = read_excel_robust(content, max_rows=4, dtype=str)
    run = read_excel_robust(content, dtype=str)
    assert list(picker.columns) == list(run.columns) == ["STT", "Tên"]


def test_columns_with_values_scans_the_whole_sheet_and_ignores_the_header_row():
    content = _sparse_column_sheet()
    assert columns_with_values(content, first_row=1, columns={1}) == {1}
    assert columns_with_values(content, first_row=12, columns={1}) == set()
    assert columns_with_values(b"not a zip", first_row=1, columns={1}) is None


def test_columns_with_values_treats_a_whitespace_shared_string_as_blank():
    # openpyxl writes every str cell as a shared string; "   " must stay blank like pandas.
    rows = [["STT", None, "Số tiền"]] + [[i, "   " if i == 9 else None, i] for i in range(1, 11)]
    content = _xlsx(rows)
    assert columns_with_values(content, first_row=1, columns={1}) == set()
    picker = read_excel_robust(content, max_rows=3, dtype=str)
    assert list(picker.columns) == list(read_excel_robust(content, dtype=str).columns)


# ── TD-0174: the footer trim is reported on the frame, not only logged ──

def test_trimmed_footer_rows_are_reported_on_the_frame():
    rows = [["STT", "Mã", "Số tiền"]] + [[i, f"M{i}", 1000 * i] for i in range(1, 9)]
    rows += [["TỔNG CỘNG: 36.000", None, None]]
    df = read_excel_robust(_xlsx(rows), dtype=str)
    assert len(df) == 8
    assert trimmed_rows(df) == 1
    assert trimmed_rows(df.head(3)) == 1  # survives the dry-run's row-cap slice


def test_no_trim_reports_zero_and_csv_frames_report_zero():
    df = read_excel_robust(_xlsx([["A", "B"], [1, 2], [3, 4]]), dtype=str)
    assert trimmed_rows(df) == 0
    assert trimmed_rows(csv_io.read_csv_robust(b"a,b\n1,2\n")) == 0


# ── TD-0180: a row with scanned rows below that it does not continue into opens nothing ──

def test_trailing_two_cell_preamble_line_does_not_open_a_table():
    # Row 3 (``Ghi chú | abc``) is followed only by a single-cell closing line.
    cols_at = [{0}, {0, 1, 2, 3}, set(), {0, 1}, set(), {0}]
    texts = [["BÁO CÁO"], ["A:", "x", "B:", "y"], [], ["Ghi chú", "abc"], [], ["Trân trọng."]]
    assert _locate_table_start(cols_at, texts) is None
    rows = [["BÁO CÁO"], ["A:", "x", "B:", "y"], [None], ["Ghi chú", "abc"], [None],
            ["Trân trọng."]]
    assert detect_excel_header_row(_xlsx(rows)) == 1  # the documented first-full fallback


def test_header_on_the_last_scanned_row_still_opens():
    cols_at = [{0}, set(), {0, 1, 2}]
    texts = [["BÁO CÁO"], [], ["Mã", "Tên", "Số tiền"]]
    assert _locate_table_start(cols_at, texts) == 2


# ── TD-0183: a money column whose amounts all sit in 1900–2099 is data ──

def test_money_column_of_year_range_amounts_does_not_make_data_rows_header_like():
    rows = [["Mã CH", "Tên CH", "01/2026"]]
    rows += [[f"CH{i}", f"Quận {i}", 1950 + 7 * i] for i in range(1, 7)]
    content = _xlsx(rows)
    assert detect_excel_header_row(content) == 0
    assert list(read_excel_robust(content, dtype=str).columns) == ["Mã CH", "Tên CH", "01/2026"]


def test_a_lone_year_over_amounts_is_still_a_pivot_label():
    assert 2 not in csv_io._year_valued_columns(
        [{0: "Mã CH", 1: "Tên", 2: "2025"}, {0: "CH1", 1: "Q1", 2: "1500000"},
         {0: "CH2", 1: "Q3", 2: "2750000"}]
    )
    assert csv_io._year_valued_columns(
        [{0: "Năm"}, {0: "2024"}, {0: "2025"}, {0: "1999"}]
    ) == {0}


# ── TD-0181: the sheet scans stop at an inflated-byte ceiling and say so ──

def _wide_first_row_sheet() -> bytes:
    rows = [[f"c{j}" for j in range(400)], [j for j in range(400)]]
    return _xlsx(rows)


def test_row_styles_scan_stops_at_its_inflated_byte_ceiling(monkeypatch, caplog):
    content = _wide_first_row_sheet()
    assert read_row_styles(content, 2) is not None  # under the real ceiling
    monkeypatch.setattr(_csv_io_xlsx, "_XLSX_HEADER_SCAN_MAX_BYTES", 2048)
    with caplog.at_level(logging.WARNING, logger="services.runtime.csv_io"):
        assert read_row_styles(content, 2) is None
    assert any("row styles" in r.getMessage() for r in caplog.records)


def test_merge_scan_stops_at_its_inflated_byte_ceiling(monkeypatch, caplog):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 400):
        ws.cell(row=r, column=1, value=f"row {r}")
    ws.merge_cells("A1:B2")
    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()
    assert read_merged_ranges(content) == [(0, 0, 1, 1)]
    monkeypatch.setattr(_csv_io_xlsx, "_XLSX_SHEET_SCAN_MAX_BYTES", 4096)
    with caplog.at_level(logging.WARNING, logger="services.runtime.csv_io"):
        assert read_merged_ranges(content) == []
    assert any("merged ranges" in r.getMessage() for r in caplog.records)


def test_ceiling_counts_inflated_bytes_not_the_declared_size(monkeypatch):
    # A highly compressible member: a few KB of zip that inflates to ~1 MB.
    body = b"<worksheet><sheetData>" + b"<row/>" * 200_000 + b"</sheetData></worksheet>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", body)
    assert len(buf.getvalue()) < len(body) // 50
    monkeypatch.setattr(_csv_io_xlsx, "_XLSX_SHEET_SCAN_MAX_BYTES", 64 * 1024)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zf, zf.open(
        "xl/worksheets/sheet1.xml"
    ) as raw:
        stream = _csv_io_xlsx._CappedStream(raw, 64 * 1024, "sheet1")
        try:
            while stream.read(16 * 1024):
                pass
        except _csv_io_xlsx.XlsxPartTooLarge:
            return
    raise AssertionError("the capped stream inflated past its ceiling")


def test_column_scan_over_its_ceiling_degrades_loudly_and_reads_stay_consistent(
    monkeypatch, caplog
):
    content = _sparse_column_sheet()
    monkeypatch.setattr(_csv_io_xlsx, "_XLSX_SHEET_SCAN_MAX_BYTES", 256)
    with caplog.at_level(logging.WARNING, logger="services.runtime.csv_io"):
        assert columns_with_values(content, first_row=1, columns={1}) is None
    assert any("column values" in r.getMessage() for r in caplog.records)
    # The column-limited pandas fallback still gives the capped read the full-sheet answer.
    picker = read_excel_robust(content, max_rows=5, dtype=str)
    assert list(picker.columns) == ["STT", "Unnamed: 1", "Số tiền"]
