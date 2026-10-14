"""Synthetic multi-sheet workbooks for spec ``excel-multi-sheet-selection`` (DAA-157, T-0).

No real customer file exists for acceptance (OQ-5), so these builders reproduce the SHAPE of
the BRD "ghi nhận giờ công tăng ca" workbook plus the edge cases the requirements name:
a directory sheet, a raw overtime sheet whose name changes per period, a template sheet
with a document-style title and a formatted sample row, a hidden sheet, a single-sheet file
and two sources that reuse the same sheet names with different data. Test/fixture only —
production code never keys on these names (architecture-conformance §2).
"""

from __future__ import annotations

import datetime
import io

import openpyxl
from openpyxl.styles import Border, Font, PatternFill, Side

_THIN = Side(style="thin")
_BOX = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

DIRECTORY_HEADER = ["STT", "Mã nhân viên", "Họ và tên", "Mail", "Phòng ban"]
OVERTIME_HEADER = ["STT", "Mail", "Ngày", "Giờ bắt đầu", "Giờ kết thúc", "Số giờ tăng ca"]
TEMPLATE_HEADER = ["Mã nhân viên", "Họ và tên", "Ngày", "Số giờ tăng ca", "Ghi chú"]

EMPLOYEES = [
    ("NV001", "Nguyễn Văn An", "annv", "Kế toán"),
    ("NV002", "Trần Thị Bình", "binhtt", "Kho vận"),
    ("NV003", "Lê Minh Châu", "chaulm", "Bán hàng"),
]


def _boxed_row(ws, row: int, values: list, *, bold: bool = False) -> None:
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.border = _BOX
        if bold:
            cell.font = Font(bold=True)


def _to_bytes(wb: openpyxl.Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def overtime_workbook(month: int = 8, year: int = 2026, *, hidden_sheet: bool = False,
                      mail_suffix: str = "") -> bytes:
    """The BRD workbook: ``Danh bạ`` / ``Tăng ca Tháng {month}`` / ``Biểu mẫu``.

    ``Biểu mẫu`` carries a document-style title above its header, one formatted sample row
    and an old data row that a template write must replace (OQ-7). ``hidden_sheet`` adds a
    hidden ``Tham số`` sheet that must never be offered as an option (OQ-6)."""
    wb = openpyxl.Workbook()

    directory = wb.active
    directory.title = "Danh bạ"
    _boxed_row(directory, 1, DIRECTORY_HEADER, bold=True)
    for i, (code, name, mail, dept) in enumerate(EMPLOYEES, start=1):
        _boxed_row(directory, i + 1, [i, code, name, f"{mail}{mail_suffix}", dept])

    overtime = wb.create_sheet(f"Tăng ca Tháng {month}")
    overtime["A1"] = f"BẢNG CHẤM CÔNG TĂNG CA THÁNG {month}/{year}"
    overtime["A2"] = "Đơn vị: Khối văn phòng"
    _boxed_row(overtime, 4, OVERTIME_HEADER, bold=True)
    rows = [
        ("annv", f"05/{month:02d}/{year}", "18:00", "20:00", 2),
        ("binhtt", f"06/{month:02d}/{year}", "18:00", "21:30", 3.5),
        ("annv", f"12/{month:02d}/{year}", "17:30", "19:30", 2),
        ("chaulm", f"20/{month:02d}/{year}", "18:00", "22:00", 4),
    ]
    for i, (mail, day, start, end, hours) in enumerate(rows, start=1):
        _boxed_row(overtime, i + 4, [i, f"{mail}{mail_suffix}", day, start, end, hours])

    template = wb.create_sheet("Biểu mẫu")
    template["A1"] = "BIỂU MẪU IMPORT GIỜ CÔNG TĂNG CA"
    template["A1"].font = Font(bold=True, size=14)
    _boxed_row(template, 3, TEMPLATE_HEADER, bold=True)
    sample = ["NV000", "Dòng mẫu cũ", "01/01/2000", 0, "xoá khi ghi"]
    _boxed_row(template, 4, sample)
    for col in range(1, len(TEMPLATE_HEADER) + 1):
        template.cell(row=4, column=col).fill = PatternFill("solid", fgColor="FFF2CC")

    if hidden_sheet:
        params = wb.create_sheet("Tham số")
        params["A1"] = "định mức"
        params.sheet_state = "hidden"
    return _to_bytes(wb)


#: The signature/total block a real Vietnamese form keeps UNDER its table. Row 0 is the blank
#: separator that marks the end of the data block (see ``template_writer._data_block_len``).
TEMPLATE_FOOTER = [
    [None, None, None, None, None],
    ["TỔNG CỘNG", None, None, 0, None],
    [None, None, None, None, None],
    ["Người lập biểu", None, None, "Kế toán trưởng", None],
    ["(Ký, ghi rõ họ tên)", None, None, "(Ký, ghi rõ họ tên)", None],
]


def template_workbook_with_footer() -> bytes:
    """The ``Biểu mẫu`` template as real BRD forms ship it: title, header, ONE sample data
    row, then a blank separator and a TỔNG + signature block underneath.

    ``overtime_workbook`` has nothing under its data row, so it cannot catch a writer that
    clears everything below the header (TD-0199): the whole block would vanish from the
    delivered file and every existing assertion would still pass."""
    wb = openpyxl.Workbook()
    template = wb.active
    template.title = "Biểu mẫu"
    template["A1"] = "BIỂU MẪU IMPORT GIỜ CÔNG TĂNG CA"
    template["A1"].font = Font(bold=True, size=14)
    _boxed_row(template, 3, TEMPLATE_HEADER, bold=True)
    _boxed_row(template, 4, ["NV000", "Dòng mẫu cũ", "01/01/2000", 0, "xoá khi ghi"])
    for offset, values in enumerate(TEMPLATE_FOOTER, start=5):
        for col, value in enumerate(values, start=1):
            if value is not None:
                template.cell(row=offset, column=col, value=value)
    return _to_bytes(wb)


def workbook_with_real_date_cells() -> bytes:
    """A 2-visible-sheet workbook whose cells carry REAL dates (not date-looking text).

    Needed by spec ``trial-sample-grounding``: a genuine date cell reads back as a
    ``pandas.Timestamp`` / ``datetime``, which is NOT JSON-serializable — the shape that
    once 500'd the sample-columns response on real đối-soát data. The other builders here
    write dates as strings, so they cannot catch that regression."""
    wb = openpyxl.Workbook()
    first = wb.active
    first.title = "Giao dịch"
    _boxed_row(first, 1, ["Ngày giao dịch", "Số tiền"], bold=True)
    _boxed_row(first, 2, [datetime.datetime(2026, 5, 19, 8, 30), 1500])
    _boxed_row(first, 3, [datetime.datetime(2026, 5, 20, 9, 0), 2500])

    second = wb.create_sheet("Bản sao của Giao dịch")
    _boxed_row(second, 1, ["Ngày", "Ghi chú"], bold=True)
    _boxed_row(second, 2, [datetime.date(2026, 5, 21), "bản sao"])
    return _to_bytes(wb)


def single_sheet_workbook(title: str = "Dữ liệu") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    _boxed_row(ws, 1, ["Mã", "Tên", "Số lượng"], bold=True)
    for i in range(1, 4):
        _boxed_row(ws, i + 1, [f"M{i}", f"Mặt hàng {i}", i * 10])
    return _to_bytes(wb)


def workbook_with_shape_like_parts() -> bytes:
    """A template workbook carrying an image — openpyxl drops it on load/save (R-13)."""
    from openpyxl.drawing.image import Image as XLImage
    from PIL import Image as PILImage

    wb = openpyxl.load_workbook(io.BytesIO(overtime_workbook()))
    png = io.BytesIO()
    PILImage.new("RGB", (4, 4), "red").save(png, format="PNG")
    png.seek(0)
    wb["Biểu mẫu"].add_image(XLImage(png), "G1")
    return _to_bytes(wb)
