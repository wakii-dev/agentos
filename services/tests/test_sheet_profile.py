"""Workbook profile + link rows (spec cowork-sheet-row-enrich H5). DB-free.

Synthetic workbooks mirror the layout of the real list file (STT · Link with hyperlinks ·
Mô tả · dates · counts · note); one test reads the real sample read-only when present."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Font, PatternFill

from services.runtime.sheet_profile import (
    WORKBOOK_UNSUPPORTED,
    WorkbookUnsupportedError,
    _cell_kind,
    link_rows,
    parse_row_key,
    profile_sheet,
    row_key,
)

REAL_SAMPLE = Path(__file__).resolve().parents[2] / "tmp/uc01-spike/user-machine/List - Social post.xlsx"
HEADER = ["STT", "Link", "Mô tả", "Thời gian đăng", "Lượt reaction", "Lượt chia sẻ"]


def _workbook(*, title_rows: int = 0, extra_sheet: bool = False) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Danh sách"
    if title_rows:
        ws.cell(row=1, column=1, value="DANH SÁCH BÀI ĐĂNG")
    head = title_rows + 1
    for col, name in enumerate(HEADER, start=1):
        cell = ws.cell(row=head, column=col, value=name)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFD9E1F2")
    rows = [
        # (label shown in the cell, hyperlink target or None)
        ("Xem bài 1", "https://Social.Example/post/1"),    # hyperlink wins over the label
        ("https://www.social.example/post/2", None),        # plain URL text
        (None, None),                                       # empty link cell, row kept
        ("chưa có link", None),                             # not http(s) ⇒ invalid row
        ("Xem bài 5", "https://other.example/v/5"),
    ]
    for index, (text, target) in enumerate(rows, start=1):
        row = head + index
        ws.cell(row=row, column=1, value=index)
        cell = ws.cell(row=row, column=2, value=text)
        if target:
            cell.hyperlink = target
        ws.cell(row=row, column=3, value=f"Bài {index}")
        if index != 4:
            ws.cell(row=row, column=4, value=datetime(2026, 10, index, 9, 0)).number_format = "m/d/yy h:mm"
        ws.cell(row=row, column=5, value=100 * index)
    # A fully blank row inside the table and one more row after it.
    ws.cell(row=head + 7, column=1, value=7)
    ws.cell(row=head + 7, column=2, value="https://social.example/post/7")
    if extra_sheet:
        other = wb.create_sheet("Khác")
        other.append(["Tên", "Đường link"])
        other.append(["A", "https://third.example/a"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _with_part(data: bytes, name: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr(name, b"\x00binary")
    return out.getvalue()


# ── link_rows ─────────────────────────────────────────────────────────────────────


def test_link_rows_prefers_hyperlink_target_over_cell_text():
    rows = link_rows(_workbook(), "posts.xlsx", "Link")
    assert rows == [
        {"row_key": "r2", "url": "https://Social.Example/post/1"},
        {"row_key": "r3", "url": "https://www.social.example/post/2"},
        {"row_key": "r5", "url": "chưa có link"},      # returned so the run can report it
        {"row_key": "r6", "url": "https://other.example/v/5"},
        {"row_key": "r8", "url": "https://social.example/post/7"},
    ]


def test_link_rows_row_key_is_the_excel_row_under_a_title_block():
    rows = link_rows(_workbook(title_rows=2), "posts.xlsx", "link")  # loose header match
    assert rows[0] == {"row_key": "r4", "url": "https://Social.Example/post/1"}
    assert parse_row_key(rows[0]["row_key"]) == 4 and row_key(4) == "r4"


def test_link_rows_named_sheet_and_unknown_column():
    rows = link_rows(_workbook(extra_sheet=True), "posts.xlsx", "Đường link", sheet="Khác")
    assert rows == [{"row_key": "r2", "url": "https://third.example/a"}]
    with pytest.raises(ValueError, match="không có cột 'Liên kết'"):
        link_rows(_workbook(), "posts.xlsx", "Liên kết")


def test_link_rows_csv_has_no_hyperlinks_but_same_keys():
    csv = "STT,Link,Mô tả\n1,https://a.example/1,x\n2,,y\n3,không phải link,z\n".encode()
    assert link_rows(csv, "posts.csv", "Link") == [
        {"row_key": "r2", "url": "https://a.example/1"},
        {"row_key": "r4", "url": "không phải link"},
    ]


def test_parse_row_key_rejects_non_keys():
    assert [parse_row_key(v) for v in ("r12", "r0", "12", "R3", None, "r3x")] == [
        12, None, None, None, None, None]


# ── profile_sheet ─────────────────────────────────────────────────────────────────


def test_profile_counts_kinds_and_link_hosts():
    profile = profile_sheet(_workbook(title_rows=1, extra_sheet=True), "posts.xlsx")
    assert profile["sheet"] == "Danh sách"
    assert profile["sheets"] == ["Danh sách", "Khác"]
    assert profile["header_row"] == 2
    assert profile["row_count"] == 6  # 5 rows + the row after the blank one; blank row skipped
    by_name = {c["name"]: c for c in profile["columns"]}
    assert by_name["STT"] == {"name": "STT", "filled": 6, "kind": "number"}
    assert by_name["Link"] == {"name": "Link", "filled": 5, "kind": "url"}
    assert by_name["Mô tả"]["kind"] == "text" and by_name["Mô tả"]["filled"] == 5
    assert by_name["Thời gian đăng"] == {"name": "Thời gian đăng", "filled": 4, "kind": "date"}
    assert by_name["Lượt chia sẻ"] == {"name": "Lượt chia sẻ", "filled": 0, "kind": "empty"}
    assert profile["link_columns"] == [{
        "name": "Link",
        "hosts": {"social.example": 2, "www.social.example": 1, "other.example": 1},
        "valid": 4,
        "invalid_rows": ["r6"],
    }]


@pytest.mark.parametrize("text", ["١٢٣", "１２３", "١٢/٠٣/٢٠٢٦", "٢٠٢٦-٠٣-١٢", "１２/０３/２０２６"])
def test_non_ascii_digits_are_text_not_number_or_date(text):
    assert _cell_kind(text) == "text"


@pytest.mark.parametrize("text,kind", [
    ("123", "number"),
    ("-1,5", "number"),
    ("12/03/2026", "date"),
    ("2026-03-12 10:30:00", "date"),
])
def test_ascii_digits_keep_number_and_date_kinds(text, kind):
    assert _cell_kind(text) == kind


def test_profile_csv_reports_no_sheet():
    csv = "Link,Số\nhttps://a.example/1,3\nhttps://A.example/2,4\n".encode()
    profile = profile_sheet(csv, "list.csv")
    assert profile["sheet"] is None and profile["sheets"] == [] and profile["header_row"] == 1
    assert profile["row_count"] == 2
    assert [c["kind"] for c in profile["columns"]] == ["url", "number"]
    assert profile["link_columns"][0]["hosts"] == {"a.example": 2}


# ── unsupported workbooks ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("data_fn, filename", [
    (lambda: _workbook(), "posts.xlsm"),
    (lambda: _workbook(), "posts.xls"),
    (lambda: _with_part(_workbook(), "xl/vbaProject.bin"), "posts.xlsx"),
    (lambda: _with_part(_workbook(), "xl/media/image1.png"), "posts.xlsx"),
    (lambda: _with_part(_workbook(), "xl/drawings/drawing1.xml"), "posts.xlsx"),
    (lambda: _with_part(_workbook(), "xl/charts/chart1.xml"), "posts.xlsx"),
])
def test_unsupported_workbook_is_refused_with_code(data_fn, filename):
    for call in (lambda d: profile_sheet(d, filename), lambda d: link_rows(d, filename, "Link")):
        with pytest.raises(WorkbookUnsupportedError) as caught:
            call(data_fn())
        assert caught.value.code == WORKBOOK_UNSUPPORTED
        assert str(caught.value).startswith("workbook_unsupported: ")
        assert isinstance(caught.value, ValueError)


def test_not_a_zip_is_a_value_error():
    with pytest.raises(ValueError):
        profile_sheet(b"not a workbook", "posts.xlsx")


# ── the real list file (read-only) ───────────────────────────────────────────────


@pytest.mark.skipif(not REAL_SAMPLE.is_file(), reason="real sample not present on this machine")
def test_real_sample_profile_and_links():
    data = REAL_SAMPLE.read_bytes()
    profile = profile_sheet(data, REAL_SAMPLE.name)
    assert profile["header_row"] == 1 and profile["row_count"] == 3
    kinds = {c["name"]: c["kind"] for c in profile["columns"]}
    assert kinds["Link"] == "url" and kinds["Lượt reaction"] == "number"
    assert kinds["Thời gian cập nhật thông tin"] == "date"
    links = link_rows(data, REAL_SAMPLE.name, "Link")
    assert [r["row_key"] for r in links] == ["r2", "r3", "r4"]
    assert all(r["url"].startswith("https://") for r in links)
    assert profile["link_columns"][0]["valid"] == 3
