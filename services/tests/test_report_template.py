"""Report written into a sheet of an input workbook (spec excel-multi-sheet-selection
R-9/R-13/R-14, OQ-7/OQ-8, T-11/T-12). DB-free, synthetic BRD-shaped workbook (OQ-5)."""

import asyncio
import hashlib
import io

import openpyxl
import pandas as pd
import pytest

from services.runtime.ai._intake_build_parts import build_report_skill_for
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.operations.report import execute as report_execute
from services.runtime.report_delivery.capabilities import normalize_deliverables
from services.runtime.report_delivery.template_source import template_loader_from_context
from services.runtime.report_delivery.template_writer import fill_template_sheet
from services.tests._excel_multisheet_fixtures import (
    DIRECTORY_HEADER,
    TEMPLATE_HEADER,
    overtime_workbook,
)

RESULT = pd.DataFrame({
    "Mã nhân viên": ["NV001", "NV002"],
    "Họ và tên": ["Nguyễn Văn An", "=HYPERLINK(\"x\")"],
    "Ngày": ["05/08/2026", "06/08/2026"],
    "Số giờ tăng ca": [2.0, 3.5],
})


def _sheet_rows(content: bytes, sheet: str):
    ws = openpyxl.load_workbook(io.BytesIO(content))[sheet]
    return [[c.value for c in row] for row in ws.iter_rows()], ws


# ── template_writer ───────────────────────────────────────────────────────────


def test_fill_writes_under_header_replaces_old_rows_keeps_other_sheets_and_style():
    template = overtime_workbook()
    digest = hashlib.sha256(template).hexdigest()
    filled = fill_template_sheet(RESULT, template, sheet="biểu mẫu")
    assert filled.sheet == "Biểu mẫu" and filled.rows == 2 and filled.warnings == ()
    rows, ws = _sheet_rows(filled.content, "Biểu mẫu")
    assert rows[0][0] == "BIỂU MẪU IMPORT GIỜ CÔNG TĂNG CA"
    assert rows[2] == TEMPLATE_HEADER
    assert rows[3] == ["NV001", "Nguyễn Văn An", "05/08/2026", 2, None]
    assert rows[4][:4] == ["NV002", "=HYPERLINK(\"x\")", "06/08/2026", 3.5]
    assert len(rows) == 5  # the old "Dòng mẫu cũ" row is gone
    assert ws.cell(row=5, column=1).fill.fgColor.rgb.endswith("FFF2CC")  # first data row style
    directory, _ = _sheet_rows(filled.content, "Danh bạ")
    assert directory[0] == DIRECTORY_HEADER
    assert hashlib.sha256(template).hexdigest() == digest  # input bytes untouched


def test_fill_finds_the_real_header_not_the_signature_block():
    """A form template with a ``Người lập biểu / Kế toán trưởng`` block made the generic
    header detector return the SIGNATURE row, so the write refused a valid template with
    "cột kết quả không có trong header … header hiện có: Người lập biểu, Kế toán trưởng".

    The writer locates the header by matching the columns it is about to write, so the target
    is the real header row regardless of what sits below the table."""
    from services.tests._excel_multisheet_fixtures import template_workbook_with_footer

    filled = fill_template_sheet(RESULT, template_workbook_with_footer(), sheet="Biểu mẫu")
    rows, _ws = _sheet_rows(filled.content, "Biểu mẫu")
    assert rows[2] == TEMPLATE_HEADER, "header row moved — the data was written elsewhere"
    assert rows[3][0] == "NV001" and filled.rows == 2


def test_fill_keeps_the_total_and_signature_block_under_the_table():
    """TD-0199: replace the DATA block, not everything under the header.

    A real ``Biểu mẫu`` keeps a ``TỔNG CỘNG`` line and a ``Người lập biểu / Kế toán trưởng``
    signature block below the table. Clearing to ``max_row`` deletes them from the delivered
    file and the user only finds out by opening it. The block must still be there, and it must
    sit BELOW the newly written rows (not be overwritten by them)."""
    from services.tests._excel_multisheet_fixtures import template_workbook_with_footer

    filled = fill_template_sheet(RESULT, template_workbook_with_footer(), sheet="Biểu mẫu")
    rows, _ws = _sheet_rows(filled.content, "Biểu mẫu")
    column_a = [row[0] for row in rows]

    # The two data rows replaced the single sample row …
    assert rows[2] == TEMPLATE_HEADER
    assert [rows[3][0], rows[4][0]] == ["NV001", "NV002"]
    assert "Dòng mẫu cũ" not in [row[1] for row in rows]
    # … and the footer survived, in order, strictly BELOW the data.
    for marker in ("TỔNG CỘNG", "Người lập biểu", "Kế toán trưởng"):
        assert marker in column_a or marker in [row[3] for row in rows], f"footer lost: {marker}"
    assert column_a.index("TỔNG CỘNG") > 4, "footer was not pushed below the written rows"
    assert column_a.index("Người lập biểu") > column_a.index("TỔNG CỘNG")


def test_fill_with_fewer_rows_than_the_template_still_keeps_the_footer():
    """The shrink direction: one output row against a one-row sample must not leave the
    footer stranded inside the table or duplicated."""
    from services.tests._excel_multisheet_fixtures import template_workbook_with_footer

    filled = fill_template_sheet(RESULT.head(1), template_workbook_with_footer(), sheet="Biểu mẫu")
    rows, _ws = _sheet_rows(filled.content, "Biểu mẫu")
    column_a = [row[0] for row in rows]
    assert rows[3][0] == "NV001"
    assert column_a.count("TỔNG CỘNG") == 1 and column_a.count("Người lập biểu") == 1
    assert column_a.index("TỔNG CỘNG") > 3


def test_fill_fails_loud_on_column_missing_from_header():
    frame = RESULT.assign(**{"Phòng ban": ["A", "B"]})
    with pytest.raises(ValueError, match="Phòng ban"):
        fill_template_sheet(frame, overtime_workbook(), sheet="Biểu mẫu")


def test_fill_fails_loud_on_missing_target_sheet():
    with pytest.raises(ValueError, match="Danh bạ"):
        fill_template_sheet(RESULT, overtime_workbook(), sheet="Không có")


def test_fill_refuses_macro_workbook_and_warns_on_images():
    import zipfile

    buf = io.BytesIO()

    with zipfile.ZipFile(io.BytesIO(overtime_workbook())) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("xl/vbaProject.bin", b"macro")
    with pytest.raises(ValueError, match="macro"):
        fill_template_sheet(RESULT, buf.getvalue(), sheet="Biểu mẫu")

    pytest.importorskip("PIL")
    from services.tests._excel_multisheet_fixtures import workbook_with_shape_like_parts

    filled = fill_template_sheet(RESULT, workbook_with_shape_like_parts(), sheet="Biểu mẫu")
    assert filled.warnings and "hình ảnh" in filled.warnings[0]


# ── deliverable contract ──────────────────────────────────────────────────────


def test_template_deliverable_requires_xlsx_download_and_input_sheet():
    (req,) = normalize_deliverables({"deliverables": [{
        "channel": "download", "format": "xlsx", "filename": "out.xlsx",
        "template": {"input": "tang_ca_upload", "sheet": "Biểu mẫu", "extra": 1}}]})
    assert req.template == {"input": "tang_ca_upload", "sheet": "Biểu mẫu"}
    # HR-16 (25cead7e, #1930) also allows a docx marker template: "xlsx or docx download".
    with pytest.raises(ValueError, match="xlsx or docx download"):
        normalize_deliverables({"deliverables": [{
            "channel": "download", "format": "csv", "template": {"input": "a", "sheet": "b"}}]})
    with pytest.raises(ValueError, match="'input' and 'sheet'"):
        normalize_deliverables({"deliverables": [{
            "channel": "download", "format": "xlsx", "template": {"input": "a"}}]})


# ── report op end-to-end (R-14 upload template via run inputs) ────────────────


def _params():
    return {"deliverables": [{"channel": "download", "format": "xlsx", "filename": "import.xlsx",
                              "template": {"input": "tang_ca_upload", "sheet": "Biểu mẫu"}}]}


def test_report_op_fills_template_from_run_inputs_and_neutralizes_formulas():
    ctx = OpContext(expr=None, extra={"run_inputs": {"tang_ca_upload": overtime_workbook()}})
    artifact = asyncio.run(report_execute(_params(), RESULT, ctx))
    (delivery,) = artifact.deliveries
    rows, _ = _sheet_rows(delivery.content, "Biểu mẫu")
    assert rows[4][1] == "'=HYPERLINK(\"x\")"
    assert delivery.filename == "import.xlsx"


def test_report_op_without_template_workbook_fails_loud():
    ctx = OpContext(expr=None, extra={"run_inputs": {}})
    with pytest.raises(OperationError, match="tang_ca_upload"):
        asyncio.run(report_execute(_params(), RESULT, ctx))


def test_template_loader_prefers_preloaded_files():
    load = template_loader_from_context({"template_files": {"x_upload": b"abc"}, "run_inputs": {}})
    assert load({"input": "x_upload"}) == b"abc"


class _Store:
    def __init__(self, artifacts):
        self._artifacts = artifacts

    def list_artifacts(self, run_id):
        return self._artifacts


def test_template_loader_uses_the_single_portal_workbook_artifact(monkeypatch):
    from services.runtime.specs import artifact_data

    store = _Store([
        {"name": "recording_screenshot_1", "path": "tenants/t/runs/r/browser/a-shot"},
        {"name": "tang_ca.xlsx", "path": "tenants/t/runs/r/browser/b-tang_ca.xlsx"},
    ])
    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes",
                        lambda _store, key: (f"bytes:{key}".encode(), None))
    load = template_loader_from_context({"store": store, "run_id": "r", "run_inputs": {}})
    assert load({"input": "cong_portal_upload"}) == b"bytes:tenants/t/runs/r/browser/b-tang_ca.xlsx"


def test_template_loader_refuses_to_guess_between_portal_workbooks():
    store = _Store([
        {"name": "a.xlsx", "path": "runs/r/browser/1-a.xlsx"},
        {"name": "b.xlsx", "path": "runs/r/browser/2-b.xlsx"},
    ])
    load = template_loader_from_context({"store": store, "run_id": "r", "run_inputs": {}})
    with pytest.raises(ValueError, match="2 workbook"):
        load({"input": "cong_portal_upload"})


# ── builder (T-12) ────────────────────────────────────────────────────────────


def test_output_template_builds_xlsx_deliverable_naming_source_upload():
    output = {"name": "Import tăng ca", "format": "csv", "description": "d",
              "template": {"source": "Tăng ca", "sheet": "Biểu mẫu"}}
    spec, _node = build_report_skill_for(output, "t_out", index=None)
    (deliverable,) = spec["operations"][0]["params"]["deliverables"]
    assert deliverable["format"] == "xlsx" and deliverable["filename"].endswith(".xlsx")
    assert deliverable["template"] == {"input": "tang_ca_upload", "sheet": "Biểu mẫu"}


# ── zip-bomb bound on the untrusted template workbook (self-review DAA-157) ───

def _zip_bomb(payload_mb: int = 64) -> bytes:
    """A tiny .xlsx-shaped zip whose member inflates to ``payload_mb`` MB (ratio ~1000×)."""
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b"<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", b"\0" * (payload_mb * 1024 * 1024))
    return buf.getvalue()


def test_fill_refuses_zip_bomb_template_before_loading_it():
    """The template is an UNTRUSTED upload / portal download and ``load_workbook`` builds a
    full element tree of EVERY sheet — a small, highly compressed workbook would OOM the pod
    before a row is written. The guard streams the ACTUAL inflated bytes (never trusts the
    declared sizes) and aborts at a ratio ceiling."""
    bomb = _zip_bomb()
    assert len(bomb) < 1024 * 1024, "fixture phải nhỏ khi nén (mới là bomb)"
    with pytest.raises(ValueError, match="zip-bomb|giải nén vượt giới hạn"):
        fill_template_sheet(pd.DataFrame({"A": [1]}), bomb, sheet="Biểu mẫu")


def test_fill_accepts_a_normal_workbook_of_the_same_shape():
    """Ceiling must not fire on a real workbook: the ratio floor covers small templates."""
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Biểu mẫu"
    sheet["A1"] = "A"
    for row in range(2, 400):
        sheet.cell(row=row, column=1, value=f"giá trị {row}")
    buf = io.BytesIO()
    workbook.save(buf)
    filled = fill_template_sheet(pd.DataFrame({"A": [1, 2]}), buf.getvalue(), sheet="Biểu mẫu")
    assert filled.sheet == "Biểu mẫu" and filled.rows == 2


def _typed_template() -> bytes:
    """A ``Biểu mẫu`` whose sample row pins the types: text code, real date, number."""
    from datetime import datetime

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Biểu mẫu"
    sheet.append(["GIỜ CÔNG TĂNG CA T9.2026"])
    sheet.append(["Mã nhân viên", "Ngày", "Số giờ đi làm"])
    sheet.append(["105001", datetime(2026, 9, 1), 4.5])
    sheet["B3"].number_format = "DD/MM/YYYY"
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def test_fill_writes_a_real_date_where_the_template_sample_is_a_date():
    """TD-0241 (V6 of the overtime process): ``normalize date`` hands the report the TEXT
    ``dd/MM/yyyy``; the payroll import needs a date. The template's sample cell is a date, so
    the written cell must be a date too — keeping the sample's ``DD/MM/YYYY`` format."""
    from datetime import datetime

    frame = pd.DataFrame({"Mã nhân viên": [105002], "Ngày": ["02/09/2026"], "Số giờ đi làm": [4.0]})
    filled = fill_template_sheet(frame, _typed_template(), sheet="Biểu mẫu")
    ws = openpyxl.load_workbook(io.BytesIO(filled.content))["Biểu mẫu"]
    date_cell = ws["B3"]
    assert date_cell.is_date and date_cell.value == datetime(2026, 9, 2)
    assert date_cell.number_format == "DD/MM/YYYY"
    assert ws["A3"].value == "105002", "a text code column keeps the code as text"
    assert ws["C3"].value == 4.0 and filled.warnings == ()


def test_fill_keeps_an_unreadable_date_as_text_and_says_so():
    """A value that is not one of the exact day-first formats is never guessed into a date."""
    frame = pd.DataFrame({"Mã nhân viên": ["105003"], "Ngày": ["sáng 2/9"], "Số giờ đi làm": [3.0]})
    filled = fill_template_sheet(frame, _typed_template(), sheet="Biểu mẫu")
    ws = openpyxl.load_workbook(io.BytesIO(filled.content))["Biểu mẫu"]
    assert ws["B3"].value == "sáng 2/9"
    assert any("Ngày" in w and "không đọc được thành ngày" in w for w in filled.warnings)


def test_fill_keeps_an_upcast_float_code_as_text():
    """A missing value upcasts an int code column to float (``105002.0``); it is still a code."""
    frame = pd.DataFrame({"Mã nhân viên": [105002, None], "Ngày": ["02/09/2026", "03/09/2026"],
                          "Số giờ đi làm": [4.0, 3.0]})
    assert frame["Mã nhân viên"].dtype == "float64"
    filled = fill_template_sheet(frame, _typed_template(), sheet="Biểu mẫu")
    ws = openpyxl.load_workbook(io.BytesIO(filled.content))["Biểu mẫu"]
    assert ws["A3"].value == "105002" and ws["A4"].value is None


def test_fill_never_turns_a_negative_number_into_a_formula_trigger_string():
    """The caller neutralizes ``= + - @`` strings BEFORE the write; a number coerced to text
    here must not create a new ``"-5"`` string behind that guard — it stays a number."""
    from services.runtime.report_delivery.renderers import _neutralize_csv_injection

    frame = pd.DataFrame({"Mã nhân viên": [-5], "Ngày": ["02/09/2026"], "Số giờ đi làm": [1.0]})
    filled = fill_template_sheet(_neutralize_csv_injection(frame), _typed_template(), sheet="Biểu mẫu")
    cell = openpyxl.load_workbook(io.BytesIO(filled.content))["Biểu mẫu"]["A3"]
    assert cell.value == -5 and cell.data_type == "n"


# ── TD-0186: the template loader reads cap+1 and refuses ──────────────────────


def test_template_loader_refuses_an_oversized_template_on_every_source(monkeypatch, tmp_path):
    from services.runtime.report_delivery import template_source
    from services.runtime.specs import artifact_data, upload_data

    monkeypatch.setattr(template_source, "TEMPLATE_MAX_BYTES", 10)
    big = b"x" * 11
    with pytest.raises(ValueError, match="vượt giới hạn"):
        template_loader_from_context({"template_files": {"t": big}})({"input": "t"})
    with pytest.raises(ValueError, match="vượt giới hạn"):
        template_loader_from_context({"run_inputs": {"t": big}})({"input": "t"})
    local = tmp_path / "mau.xlsx"
    local.write_bytes(big * 100)
    monkeypatch.setattr(upload_data, "_is_safe_local_upload", lambda _p: True)
    with pytest.raises(ValueError, match="vượt giới hạn"):
        template_loader_from_context({"run_inputs": {"t": str(local)}})({"input": "t"})
    monkeypatch.setattr(upload_data, "_is_safe_local_upload", lambda _p: False)
    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", lambda _s, _k: (big, None))
    store = _Store([{"name": "a.xlsx", "path": "runs/r/browser/1-a.xlsx"}])
    with pytest.raises(ValueError, match="vượt giới hạn"):
        template_loader_from_context({"store": store, "run_id": "r"})({"input": "t"})
    # At the cap the bytes pass through unchanged.
    assert template_loader_from_context({"template_files": {"t": b"x" * 10}})({"input": "t"}) == b"x" * 10


# ── TD-0249: column kinds come only from a real sample DATA row ──────────────


def _template_with_row_under_header(row: list) -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Biểu mẫu"
    sheet.append(["Số lượng", "Ngày", "Ghi chú"])
    sheet.append(row)
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("row", [
    ["TỔNG CỘNG", None, "đã đối chiếu"],   # footer label (≥ half filled)
    [None, None, "Người lập biểu"],          # sparse note / signature line
])
def test_fill_ignores_kinds_of_a_footer_or_sparse_row_under_the_header(row):
    frame = pd.DataFrame({"Số lượng": [5], "Ngày": ["02/09/2026"], "Ghi chú": [12]})
    filled = fill_template_sheet(frame, _template_with_row_under_header(row), sheet="Biểu mẫu")
    ws = openpyxl.load_workbook(io.BytesIO(filled.content))["Biểu mẫu"]
    # No text kind leaked from the footer: numbers stay numbers.
    assert ws["A2"].value == 5 and ws["A2"].data_type == "n"
    assert ws["C2"].value == 12 and ws["C2"].data_type == "n"
