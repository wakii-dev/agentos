"""TD-0200: the no-calamine sheet-list fallback reads ``xl/workbook.xml`` through the ONE
bounded xlsx metadata reader — an oversized (zip-bomb) workbook part is refused with a
``ValueError``, never inflated into an element tree."""
from __future__ import annotations

import io
import zipfile

import pytest

from services.runtime import _csv_io_xlsx
from services.runtime.excel_sheets import _list_sheets_from_xml

_WORKBOOK = (
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    "<sheets>"
    '<sheet name="Tháng 8" sheetId="1"/><sheet name="Ẩn" sheetId="2" state="hidden"/>'
    "</sheets>" + "<!-- pad -->" * 200 + "</workbook>"
).encode("utf-8")


def _book() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", _WORKBOOK)
    return buf.getvalue()


def test_sheet_list_fallback_reads_a_normal_workbook_part():
    sheets = _list_sheets_from_xml(_book())
    assert [(s.name, s.visible) for s in sheets] == [("Tháng 8", True), ("Ẩn", False)]


def test_oversized_workbook_part_is_refused_not_parsed(monkeypatch):
    monkeypatch.setattr(_csv_io_xlsx, "_XLSX_META_MAX_BYTES", 256)
    with pytest.raises(ValueError, match="sheet"):
        _list_sheets_from_xml(_book())
