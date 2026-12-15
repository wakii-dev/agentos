"""Spec work-intake S0 / T-1 (AD-2) — ``report_delivery.tabular_export`` (pure).

The shared csv / xlsx builders the feedback export (``test_feedback_lead_export.py``)
and the work-intake export use; the columns and the cell rendering stay with each caller.
"""
from __future__ import annotations

import csv
import io

from openpyxl import load_workbook

from services.runtime.report_delivery import tabular_export as tab
from services.runtime.report_delivery.cell_safety import safe_text

COLUMNS = (("Mã", "code"), ("Tiêu đề", "title"), ("Liên kết", "link"))
ROWS = [
    {"code": "OS-0001", "title": "=HYPERLINK(\"x\")", "link": "https://portal/x/1"},
    {"code": "OS-0002", "title": "Đối soát", "link": "javascript:alert(1)"},
    {"code": "OS-0003", "title": None, "link": None},
]


def _cell(row: dict, key: str):
    value = row.get(key)
    return "" if value is None else safe_text(str(value))


def test_csv_has_a_bom_the_header_and_the_callers_cells():
    raw = tab.csv_bytes(COLUMNS, ROWS, _cell)
    assert raw.startswith("\ufeff".encode())
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == ["Mã", "Tiêu đề", "Liên kết"]
    assert rows[1][1] == "'=HYPERLINK(\"x\")" and rows[2][1] == "Đối soát" and rows[3][1] == ""


def test_sheets_carry_the_header_rows_and_only_http_links():
    book = tab.new_workbook()
    tab.append_sheet(book, "Phiếu", COLUMNS, ROWS, _cell, links=("link",), first=True)
    tab.append_sheet(book, "Tệp", (("Mã", "code"),), [], _cell)
    loaded = load_workbook(io.BytesIO(tab.workbook_bytes(book)))
    assert loaded.sheetnames == ["Phiếu", "Tệp"]
    sheet = loaded["Phiếu"]
    assert [c.value for c in sheet[1]] == ["Mã", "Tiêu đề", "Liên kết"]
    assert sheet["B2"].value == "'=HYPERLINK(\"x\")"
    assert sheet["C2"].hyperlink.target == "https://portal/x/1"
    assert sheet["C3"].hyperlink is None and sheet["C3"].value == "javascript:alert(1)"
    assert sheet["C4"].hyperlink is None
    assert [c.value for c in loaded["Tệp"][1]] == ["Mã"] and loaded["Tệp"].max_row == 1


def test_local_time_renders_in_the_business_zone_and_feedback_reuses_it():
    from datetime import datetime, timezone

    from services.runtime.feedback import export as fb_export

    utc = datetime(2026, 12, 15, 17, 30, tzinfo=timezone.utc)
    assert tab.local_time(utc).strftime("%Y-%m-%d %H:%M") == "2026-12-16 00:30"
    assert tab.local_time("2026-12-15T17:30:00+00:00") == tab.local_time(utc)
    assert tab.local_time(datetime(2026, 1, 2, 3, 4)) == datetime(2026, 1, 2, 3, 4)
    assert tab.local_time(None) is None and tab.local_time("") is None
    assert fb_export.BUSINESS_TZ is tab.BUSINESS_TZ and fb_export._local is tab.local_time
