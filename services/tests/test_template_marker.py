"""Template ``mode: "marker"`` (spec hr-12-bhxh-decrease-resigned R-6 / R-7, T-1 / T-2).

Fixtures are built here with openpyxl (+ PIL for a logo): a government-style form with a
3-level merged header, a column-number row and a code row (the motivating case, used only as
a fixture), and a plain one-header-row list (the engine is generic). Every part of the zip
other than the target sheet must come out byte-identical.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime

import openpyxl
import pandas as pd
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image as PILImage

from services.runtime.report_delivery import template_marker
from services.runtime.report_delivery.capabilities import DeliveryRequest
from services.runtime.report_delivery.contracts import CanonicalReport
from services.runtime.report_delivery.renderers import render_delivery
from services.runtime.report_delivery.template_marker import fill_marker_template
from services.runtime.report_delivery.xlsx_sheet_xml import extend_sqref

FORM_SHEET = "Giảm - BHXH"
FORM_PART = "xl/worksheets/sheet1.xml"
MARKER_ROW = 7
FIELDS = ["stt", "ho_ten", "ma_so", "tu_ngay", "den_ngay", "muc_luong", "ghi_chu"]
# column of each marker; G (7) is a blank column INSIDE the table span (no marker)
COLS = {"stt": 1, "ho_ten": 2, "ma_so": 3, "tu_ngay": 4, "den_ngay": 5, "muc_luong": 6,
        "ghi_chu": 8}
DATE_FMT = "DD/MM/YYYY"
THIN = Side(style="thin")


def _png() -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", (8, 8), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


def _save(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _form(*, blank_rows: int = 6, extra_marker_row: bool = False, below=None, epoch=None,
          shared: bool = True) -> bytes:
    """Gov-style form: title row 1, merged header rows 2–4, column numbers row 5, code row 6,
    marker row 7, ``blank_rows`` pre-bordered blank rows, then a signature block. ``shared``
    moves the sheet's strings into ``sharedStrings.xml`` the way Excel saves them."""
    wb = openpyxl.Workbook()
    if epoch is not None:
        wb.epoch = epoch
    ws = wb.active
    ws.title = FORM_SHEET
    ws["A1"] = "DANH SÁCH LAO ĐỘNG"
    ws.merge_cells("A1:H1")
    for ref, text in {"A2": "STT", "B2": "Họ và tên", "C2": "Thông tin", "F2": "Mức lương",
                      "G2": "Để trống", "H2": "Ghi chú", "C3": "Mã số", "D3": "Thời gian",
                      "D4": "Từ", "E4": "Đến"}.items():
        ws[ref] = text
        ws[ref].font = Font(bold=True)
    for rng in ("A2:A4", "B2:B4", "C2:E2", "C3:C4", "D3:E3", "F2:F4", "G2:G4", "H2:H4"):
        ws.merge_cells(rng)
    for col in range(1, 9):
        ws.cell(row=5, column=col, value=f"({col})")
        ws.cell(row=6, column=col, value=chr(64 + col))
    for name, col in COLS.items():
        cell = ws.cell(row=MARKER_ROW, column=col, value=f"{{{{{name}}}}}")
        cell.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
    ws.cell(row=MARKER_ROW, column=2).font = Font(italic=True, color="FF1F4E79")
    ws.cell(row=MARKER_ROW, column=3).number_format = "@"
    for col in (4, 5):
        ws.cell(row=MARKER_ROW, column=col).number_format = DATE_FMT
    ws.cell(row=MARKER_ROW, column=6).number_format = "#,##0.00"
    for row in range(MARKER_ROW + 1, MARKER_ROW + 1 + blank_rows):  # styled, valueless cells
        for col in range(1, 9):
            ws.cell(row=row, column=col).border = Border(bottom=THIN)
    footer = MARKER_ROW + 1 + blank_rows
    ws.cell(row=footer, column=2, value="Người lập biểu")
    ws.merge_cells(start_row=footer, start_column=2, end_row=footer, end_column=4)
    if extra_marker_row:
        ws.cell(row=footer + 2, column=1, value="{{stt}}")
    dv = DataValidation(type="list", formula1='"A,B"')
    ws.add_data_validation(dv)
    dv.add("C7")
    other_dv = DataValidation(type="whole", operator="greaterThan", formula1="0")
    ws.add_data_validation(other_dv)
    other_dv.add("H30")
    ws.conditional_formatting.add(
        "F7", CellIsRule(operator="greaterThan", formula=["1000"],
                         fill=PatternFill("solid", fgColor="FFFFC7CE")))
    ws.add_image(XLImage(io.BytesIO(_png())), "J1")
    data = wb.create_sheet("Danh mục")
    for row, (name, value) in enumerate((("x", 1), ("y", 3), ("z", 2)), start=1):
        data.cell(row=row, column=1, value=name)
        data.cell(row=row, column=2, value=value)
    chart = BarChart()
    chart.add_data(Reference(data, min_col=2, min_row=1, max_row=3))
    ws.add_chart(chart, "J8")  # rows overlap the table, columns do not → never blocks
    if below:
        below(ws)
    return _with_shared_strings(_save(wb)) if shared else _save(wb)


def _with_shared_strings(data: bytes) -> bytes:
    """openpyxl writes inline strings; Excel writes a shared-string table. Move the form
    sheet's strings there, the ``{{ho_ten}}`` marker as rich text split over two runs."""
    parts = _parts(data)
    strings: list[str] = []

    def to_shared(match):
        strings.append(match.group(3))
        return f'<c r="{match.group(1)}"{match.group(2)} t="s"><v>{len(strings) - 1}</v></c>'

    parts[FORM_PART] = re.sub(
        r'<c r="([A-Z]+\d+)"((?: s="\d+")?) t="inlineStr"><is><t>(.*?)</t></is></c>', to_shared,
        parts[FORM_PART].decode()).encode()
    items = "".join(
        "<si><r><t>{{ho_</t></r><r><rPr><b/></rPr><t>ten}}</t></r></si>" if text == "{{ho_ten}}"
        else f"<si><t>{text}</t></si>" for text in strings)
    parts["xl/sharedStrings.xml"] = (
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(strings)}" uniqueCount="{len(strings)}">{items}</sst>').encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
        b'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
    parts["xl/_rels/workbook.xml.rels"] = parts["xl/_rels/workbook.xml.rels"].replace(
        b"</Relationships>", b'<Relationship Type="http://schemas.openxmlformats.org/'
        b'officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml" '
        b'Id="rId99"/></Relationships>')
    return _zip(parts)


def _zip(parts: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in parts.items():
            archive.writestr(name, body)
    return out.getvalue()


def _list(*, footer_gap: int | None = None) -> bytes:
    """Plain list: header row 1, marker row 2, nothing below (or a footer after ``footer_gap``)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    for col, (head, marker) in enumerate((("Mã", "{{code}}"), ("Số", "{{amount}}")), start=1):
        ws.cell(row=1, column=col, value=head)
        ws.cell(row=2, column=col, value=marker)
    if footer_gap is not None:
        ws.cell(row=3 + footer_gap, column=1, value="Tổng")
    return _save(wb)


def _record(stt, ho_ten, ma_so, tu_ngay, den_ngay, muc_luong, ghi_chu):
    return dict(zip(FIELDS, (stt, ho_ten, ma_so, tu_ngay, den_ngay, muc_luong, ghi_chu)))


FRAME = pd.DataFrame([
    _record(1, "Nguyễn Văn A", "0012345", pd.Timestamp("2026-09-01"), datetime(2026, 9, 30),
            5000000.5, "nghỉ việc"),
    _record(2, "=cmd|' /C calc'!A0", "0098765", date(2026, 9, 15), datetime(2026, 9, 30, 12),
            7000000, ""),
    _record(3, None, "0000001", pd.NaT, pd.NaT, float("nan"), "-5"),
])


def _fill(frame=FRAME, data=None, sheet=FORM_SHEET):
    return fill_marker_template(frame, data or _form(), sheet=sheet)


def _parts(content: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _ws(content: bytes, sheet: str = FORM_SHEET):
    return openpyxl.load_workbook(io.BytesIO(content))[sheet]


def _cell_xml(content: bytes, ref: str, part: str = FORM_PART) -> str:
    xml = _parts(content)[part].decode()
    match = re.search(rf'<c r="{ref}"[^>]*?(?:/>|>.*?</c>)', xml)
    assert match, f"cell {ref} not in sheet XML"
    return match.group()


def _style(cell_xml: str) -> str | None:
    match = re.search(r'\ss="(\d+)"', cell_xml)
    return match.group(1) if match else None


# ── layout + values ───────────────────────────────────────────────────────────────


def test_multi_level_header_column_numbers_and_code_row_are_preserved():
    template = _form()
    before, after = _ws(template), _ws(_fill(data=template).content)
    for row in range(1, MARKER_ROW):
        for col in range(1, 9):
            assert after.cell(row=row, column=col).value == before.cell(row=row, column=col).value
    assert sorted(map(str, after.merged_cells.ranges)) == sorted(map(str, before.merged_cells.ranges))
    assert after["B2"].font.b and after["H6"].value == "H" and after["E5"].value == "(5)"


def test_values_are_typed_and_read_back_with_openpyxl():
    result = _fill()
    assert (result.sheet, result.rows, result.warnings) == (FORM_SHEET, 3, ())
    ws = _ws(result.content)
    assert [ws.cell(row=r, column=1).value for r in (7, 8, 9)] == [1, 2, 3]
    assert ws["B7"].value == "Nguyễn Văn A"
    assert [ws.cell(row=r, column=3).value for r in (7, 8, 9)] == ["0012345", "0098765", "0000001"]
    assert ws["D7"].value == datetime(2026, 9, 1) and ws["D8"].value == datetime(2026, 9, 15)
    assert ws["E8"].value == datetime(2026, 9, 30, 12)
    assert ws["F7"].value == 5000000.5 and ws["F8"].value == 7000000
    assert ws["H7"].value == "nghỉ việc"
    # None / NaN / NaT / "" → empty cell; nothing written into the blank column G
    for ref in ("B9", "D9", "E9", "F9", "H8", "G7", "G8", "G9"):
        assert ws[ref].value is None, ref
    assert ws["B10"].value is None and ws["B14"].value == "Người lập biểu"


def test_numbers_and_dates_are_numeric_cells_and_text_is_inline():
    content = _fill().content
    assert re.search(r"<v>46266</v>", _cell_xml(content, "D7"))  # 2026-09-01, 1900 epoch
    assert ' t="' not in _cell_xml(content, "D7")
    assert ' t="' not in _cell_xml(content, "F7")
    assert 't="inlineStr"' in _cell_xml(content, "C7")  # leading-zero code stays text
    assert 't="inlineStr"' in _cell_xml(content, "B7")


def test_marker_style_is_reused_on_every_written_row():
    template = _form()
    content = _fill(data=template).content
    for name, col in COLS.items():
        letter = openpyxl.utils.get_column_letter(col)
        marker_style = _style(_cell_xml(template, f"{letter}7"))
        for row in (7, 8, 9):
            assert _style(_cell_xml(content, f"{letter}{row}")) == marker_style, (name, row)
    ws = _ws(content)
    assert ws["D8"].number_format == DATE_FMT and ws["B8"].font.i
    assert ws["D9"].number_format == DATE_FMT  # empty value keeps the style


def test_formula_triggers_are_neutralized():
    ws = _ws(_fill().content)
    assert ws["B8"].value == "'=cmd|' /C calc'!A0"
    assert ws["H9"].value == "'-5" and ws["B8"].data_type == "s"


def test_marker_in_shared_strings_leaves_shared_strings_untouched():
    template = _form()
    # split over two rich-text runs, the way Excel stores a partly formatted cell
    assert b"<t>{{ho_</t></r><r><rPr><b/></rPr><t>ten}}</t>" in _parts(template)["xl/sharedStrings.xml"]
    assert 't="s"' in _cell_xml(template, "B7")
    content = _fill(data=template).content
    assert _parts(content)["xl/sharedStrings.xml"] == _parts(template)["xl/sharedStrings.xml"]
    assert _ws(content)["B7"].value == "Nguyễn Văn A"


def test_inline_string_marker_with_surrounding_spaces_is_found():
    template = _form(shared=False)
    parts = _parts(template)
    assert "xl/sharedStrings.xml" not in parts
    parts[FORM_PART] = parts[FORM_PART].replace(b"<t>{{ho_ten}}</t>", b"<t> {{ho_ten}} </t>")
    assert b"<t> {{ho_ten}} </t>" in parts[FORM_PART]
    ws = _ws(_fill(data=_zip(parts)).content)
    assert ws["B7"].value == "Nguyễn Văn A" and ws["B8"].value == "'=cmd|' /C calc'!A0"


def test_every_other_part_is_byte_identical_including_drawings():
    template = _form()
    before, after = _parts(template), _parts(_fill(data=template).content)
    assert list(before) == list(after)
    assert any(name.startswith("xl/media/") for name in before)
    assert any(name.startswith("xl/charts/") for name in before)
    assert any(name.startswith("xl/drawings/") for name in before)
    for name in before:
        if name != FORM_PART:
            assert before[name] == after[name], name
    assert before[FORM_PART] != after[FORM_PART]


def test_untouched_sheet_xml_regions_are_kept_verbatim():
    template = _form()
    before = _parts(template)[FORM_PART].decode()
    after = _parts(_fill(data=template).content)[FORM_PART].decode()
    for tag in ("sheetViews", "mergeCells", "drawing", "pageMargins"):
        chunk = re.search(rf"<{tag}\b.*?(?:</{tag}>|/>)", before, re.S)
        assert chunk and chunk.group() in after, tag
    head = before[: before.index("<sheetData")]
    assert after.startswith(re.sub(r'<dimension ref="[^"]*"', "", head)[:40])


def test_validation_and_conditional_format_ranges_grow_with_the_rows():
    ws = _ws(_fill().content)
    dv_ranges = sorted(str(dv.sqref) for dv in ws.data_validations.dataValidation)
    assert dv_ranges == ["C7:C9", "H30"]
    assert [str(cf.sqref) for cf in ws.conditional_formatting] == ["F7:F9"]


@pytest.mark.parametrize(("sqref", "expected"), [
    ("C7", "C7:C9"), ("C7:D7", "C7:D9"), ("C5:C7", "C5:C9"), ("A:A", "A:A"),
    ("C8:C9", "C8:C9"), ("C7:C20", "C7:C20"), ("C7 E1 $F$7:$F$7", "C7:C9 E1 $F$7:$F$9"),
])
def test_extend_sqref_only_grows_ranges_holding_the_marker_row(sqref, expected):
    assert extend_sqref(sqref, 7, 9) == expected


def test_dimension_grows_past_the_last_template_row():
    template = _list()
    assert '<dimension ref="A1:B2"/>' in _parts(template)[FORM_PART].decode()
    frame = pd.DataFrame({"code": ["001", "002", "003"], "amount": [1, 2.5, 3]})
    content = fill_marker_template(frame, template, sheet="Data").content
    assert '<dimension ref="A1:B4"/>' in _parts(content)[FORM_PART].decode()
    ws = _ws(content, "Data")
    assert [[c.value for c in row] for row in ws.iter_rows(min_row=1, max_row=4)] == [
        ["Mã", "Số"], ["001", 1], ["002", 2.5], ["003", 3]]


def test_1904_workbook_dates_use_its_epoch():
    from openpyxl.utils.datetime import CALENDAR_MAC_1904

    content = _fill(data=_form(epoch=CALENDAR_MAC_1904)).content
    assert re.search(r"<v>44804</v>", _cell_xml(content, "D7"))
    assert _ws(content)["D7"].value == datetime(2026, 9, 1)


def test_empty_frame_clears_the_markers_but_keeps_the_style():
    template = _form()
    result = _fill(frame=FRAME.iloc[0:0], data=template)
    assert result.rows == 0
    ws = _ws(result.content)
    assert all(ws.cell(row=7, column=col).value is None for col in COLS.values())
    assert _style(_cell_xml(result.content, "D7")) == _style(_cell_xml(template, "D7"))


# ── fail-loud ─────────────────────────────────────────────────────────────────────


def test_field_mismatch_names_both_directions():
    frame = FRAME.drop(columns=["ghi_chu"]).assign(extra=1)
    with pytest.raises(ValueError, match=r"không có cột dữ liệu: ghi_chu.*không có ô đánh dấu: extra"):
        _fill(frame=frame)


def test_no_marker_row_and_two_marker_rows_are_refused():
    with pytest.raises(ValueError, match="không có dòng nào"):
        fill_marker_template(FRAME, _form(), sheet="Danh mục")
    with pytest.raises(ValueError, match=r"có 2 dòng \(7, 16\)"):
        _fill(data=_form(extra_marker_row=True))


def test_footer_right_below_the_marker_row_is_not_overwritten():
    with pytest.raises(ValueError, match="cần 2 dòng trống .*hiện chỉ có 0 — dòng 8 ô B8"):
        _fill(data=_form(blank_rows=0))
    frame = pd.DataFrame({"code": ["1", "2", "3"], "amount": [1, 2, 3]})
    with pytest.raises(ValueError, match="hiện chỉ có 1 — dòng 4 ô A4 đã có nội dung"):
        fill_marker_template(frame, _list(footer_gap=1), sheet="Data")


def test_merged_range_below_blocks_the_write():
    def merge(ws):
        ws.merge_cells("E9:F9")

    with pytest.raises(ValueError, match="hiện chỉ có 1 — dòng 9 thuộc vùng gộp ô E9:F9"):
        _fill(data=_form(below=merge))


def test_drawing_anchored_inside_the_table_blocks_the_write():
    def logo(ws):
        ws.add_image(XLImage(io.BytesIO(_png())), "C9")

    with pytest.raises(ValueError, match="hiện chỉ có 1 — dòng 9 có hình ảnh/biểu đồ"):
        _fill(data=_form(below=logo))


def test_enough_blank_rows_exactly_fits():
    frame = pd.concat([FRAME] * 3, ignore_index=True).iloc[:7]  # marker row + 6 blank rows
    assert _fill(frame=frame).rows == 7
    with pytest.raises(ValueError, match="cần 7 dòng trống .*hiện chỉ có 6"):
        _fill(frame=pd.concat([FRAME] * 3, ignore_index=True).iloc[:8])


def test_macro_workbook_is_refused():
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_form())) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        dst.writestr("xl/vbaProject.bin", b"\x00")
    with pytest.raises(ValueError, match="macro"):
        _fill(data=out.getvalue())


def test_xml_with_a_dtd_is_refused():
    parts = _parts(_form())
    parts[FORM_PART] = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + parts[FORM_PART]
    with pytest.raises(ValueError, match="không đọc được"):
        _fill(data=_zip(parts))


def test_fidelity_check_rejects_a_changed_foreign_part(monkeypatch):
    real = template_marker._write_parts

    def tamper(infos, parts, target, sheet_xml):
        return real(infos, {**parts, "xl/styles.xml": parts["xl/styles.xml"] + b" "}, target, sheet_xml)

    monkeypatch.setattr(template_marker, "_write_parts", tamper)
    with pytest.raises(ValueError, match="đổi phần ngoài sheet đích: xl/styles.xml"):
        _fill()


# ── renderer dispatch ────────────────────────────────────────────────────────────


def test_render_delivery_dispatches_marker_mode():
    template = _form()
    request = DeliveryRequest("download", "xlsx", "giam.xlsx",
                              template={"input": "file", "sheet": FORM_SHEET, "mode": "marker"})
    report = CanonicalReport("table", (), {}, {}, FRAME)
    warnings: list = []
    delivery = render_delivery(report, request, "vi", template_loader=lambda _t: template,
                               warnings=warnings)
    assert _parts(delivery.content)["xl/drawings/drawing1.xml"] == _parts(template)["xl/drawings/drawing1.xml"]
    ws = _ws(delivery.content)
    assert ws["B8"].value == "'=cmd|' /C calc'!A0" and ws["C7"].value == "0012345"
    assert ws["A1"].value == "DANH SÁCH LAO ĐỘNG" and warnings == []


def test_marker_mode_passes_deliverable_normalization():
    from services.runtime.report_delivery.capabilities import normalize_deliverables

    def deliverable(template):
        return {"deliverables": [{"channel": "download", "format": "xlsx",
                                  "filename": "out.xlsx", "template": template}]}

    (request,) = normalize_deliverables(deliverable({"input": "file", "sheet": "S", "mode": "marker"}))
    assert request.template == {"input": "file", "sheet": "S", "mode": "marker"}
    with pytest.raises(ValueError, match="'input' and 'sheet'"):
        normalize_deliverables(deliverable({"input": "file", "mode": "marker"}))


def test_date_text_under_a_date_formatted_marker_becomes_a_real_date():
    # Tables travel between steps as JSON, so dates reach the writer as text.
    frame = pd.DataFrame([
        _record(1, "A", "01/10/2026", "01/10/2026", "2026-10-31", 1, ""),
        _record(2, "B", "0012345", "31/02/2026", None, 2, ""),
    ])
    result = _fill(frame)
    ws = _ws(result.content)
    assert ws["D7"].value == datetime(2026, 10, 1) and ws["E7"].value == datetime(2026, 10, 31)
    assert ws["C7"].value == "01/10/2026"  # a text-formatted marker keeps the text
    assert ws["D8"].value == "31/02/2026"  # unreadable ⇒ kept as text, never guessed
    assert len(result.warnings) == 1 and "tu_ngay" in result.warnings[0]


def _month_marker(ws):
    ws.cell(row=MARKER_ROW, column=5).number_format = "mm/yyyy"  # den_ngay shows a month


def test_month_text_under_a_month_only_marker_becomes_the_first_of_that_month():
    """Review pass 1: ``"09/2026"`` under ``mm/yyyy`` is a month (R-6c), not text + warning;
    under a ``dd/mm/yyyy`` marker the same text is NOT read (a day would be invented)."""
    frame = pd.DataFrame([_record(1, "A", "x", "09/2026", "09/2026", 1, "")])
    result = _fill(frame, data=_form(below=_month_marker))
    ws = _ws(result.content)
    assert ws["E7"].value == datetime(2026, 9, 1) and ws["E7"].number_format == "mm/yyyy"
    assert ws["D7"].value == "09/2026"
    assert len(result.warnings) == 1 and "tu_ngay" in result.warnings[0]


@pytest.mark.parametrize(("code", "kind"), [
    ("dd/mm/yyyy", "date"), ("mm/yyyy", "month"), ("[$-409]mmm", "month"), ("mmmm", "month"),
    ("[$-42A]d mmmm yyyy", "date"), ("0.00", None), ("@", None), ("h:mm", "date"), ("hh:mm:ss.0", None),
    ('_-* #,##0 "đ"_-', None), ("#,##0", None), ("General", None),
])
def test_date_styles_reads_the_number_format_codes(code, kind):
    from services.runtime.report_delivery.xlsx_sheet_xml import date_styles

    wb = openpyxl.Workbook()
    wb.active["A1"] = 1
    wb.active["A1"].number_format = code
    parts = _parts(_save(wb))
    style = re.search(r'<c r="A1" s="(\d+)"', parts["xl/worksheets/sheet1.xml"].decode())
    assert date_styles(parts).get(style.group(1) if style else "0") == kind


def test_a_date_value_under_a_text_marker_is_written_but_warned():
    frame = FRAME.assign(ma_so=[datetime(2026, 9, 1), "0098765", "0000001"])
    result = _fill(frame)
    assert len(result.warnings) == 1 and "ma_so" in result.warnings[0]


# ── optional_columns (template_report_fill@1.4.0, spec hr-12c v10 R-13) ─────────────────


@pytest.mark.parametrize("empty", [None, "", "  ", float("nan"), pd.NA])
def test_an_optional_column_without_a_marker_leaves_the_table_when_all_empty(empty):
    """One definition, two templates: the tenant whose form has no {{ma_shop}} cell gets the
    file it always had — the empty column leaves the table, nothing else moves."""
    result = fill_marker_template(FRAME.assign(ma_shop=[empty] * len(FRAME)), _form(),
                                  sheet=FORM_SHEET, optional=("ma_shop",))
    plain = _fill()
    assert result.rows == plain.rows and result.warnings == ()
    assert _parts(result.content) == _parts(plain.content)


def test_an_optional_column_with_data_but_no_marker_stops_the_fill():
    frame = FRAME.assign(ma_shop=[None, "80000", ""])
    with pytest.raises(ValueError, match=r"cột ma_shop có dữ liệu.*\{\{ma_shop\}\}"):
        fill_marker_template(frame, _form(), sheet=FORM_SHEET, optional=["ma_shop"])
    with pytest.raises(ValueError, match="không có ô đánh dấu: ma_shop"):
        _fill(frame)  # not declared optional: the 1.3.0 rule, unchanged


def test_an_optional_column_with_a_marker_is_filled_like_any_other():
    result = fill_marker_template(FRAME, _form(), sheet=FORM_SHEET, optional=("ghi_chu",))
    assert _parts(result.content) == _parts(_fill().content)
    with pytest.raises(ValueError, match="không có cột dữ liệu: ghi_chu"):  # a marker still
        fill_marker_template(FRAME.drop(columns=["ghi_chu"]), _form(),  # needs its column
                             sheet=FORM_SHEET, optional=("ghi_chu",))


def test_optional_columns_pass_normalization_and_reach_the_marker_fill():
    from services.runtime.report_delivery.capabilities import normalize_deliverables

    def deliverable(**template):
        return {"deliverables": [{"channel": "download", "format": "xlsx",
                                  "filename": "out.xlsx", "template": template}]}

    (request,) = normalize_deliverables(deliverable(
        input="file", sheet=FORM_SHEET, mode="marker", optional_columns=["ma_shop", "ma_shop"]))
    assert request.template["optional_columns"] == ["ma_shop"]
    for absent in (None, "", []):  # an unset usage parameter ⇒ the 1.3.0 shape
        (request,) = normalize_deliverables(deliverable(
            input="file", sheet="S", mode="marker", optional_columns=absent))
        assert request.template == {"input": "file", "sheet": "S", "mode": "marker"}
    for bad in (deliverable(input="file", sheet="S", optional_columns=["x"]),  # fill mode
                deliverable(input="file", sheet="S", mode="marker", optional_columns="x")):
        with pytest.raises(ValueError, match="optional_columns"):
            normalize_deliverables(bad)
    report = CanonicalReport("table", (), {}, {}, FRAME.assign(ma_shop=None))
    request = DeliveryRequest("download", "xlsx", "out.xlsx", template={
        "input": "file", "sheet": FORM_SHEET, "mode": "marker", "optional_columns": ["ma_shop"]})
    delivery = render_delivery(report, request, "vi", template_loader=lambda _t: _form())
    assert "ma_shop" not in str(_parts(delivery.content)["xl/worksheets/sheet1.xml"])


def test_duplicate_columns_are_named_before_the_optional_check():
    frame = pd.concat([FRAME, FRAME[["ghi_chu"]]], axis=1)  # two "ghi_chu" columns
    with pytest.raises(ValueError, match="cột trùng tên"):
        fill_marker_template(frame, _form(), sheet=FORM_SHEET, optional=("ghi_chu",))
