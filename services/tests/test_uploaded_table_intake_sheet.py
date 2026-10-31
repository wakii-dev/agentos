"""``uploaded_table_intake@1.1.0`` — a sheet per step + declared columns (spec
``hr-12-bhxh-decrease-resigned`` R-19 / R-20, T-19).

DB-free: the definition is bound exactly like a usage (``contract_trial.bind_usage``), the
file is a LOCAL upload under ``UPLOAD_DIR`` (the LFI-bounded branch of the upload bridge) and
the bound spec runs through the interpreter. Synthetic workbook only (no HR data).
"""
from __future__ import annotations

import asyncio
import io
import json
import shutil
import uuid

import openpyxl
import pandas as pd
import pytest

from services.api.config import UPLOAD_DIR
from services.runtime.operations import _intake_checks
from services.runtime.operations.base import OperationError
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.upload_data import _upload_input_sheets, materialize_upload_inputs
from services.runtime.workforce_seed import load_pack

STORE_SHEET = "Bảng kho (giả)"
TITLE_SHEET = "Bảng chức danh (giả)"


def entry(version: str) -> dict:
    return next(s for s in load_pack("library-table")["skills"]
                if s["skill_id"] == "uploaded_table_intake" and s["version"] == version)


def mapping_workbook() -> bytes:
    """Two sheets; the store sheet has a title row above its header (header detection) and
    a store code typed as an Excel NUMBER; the title code is TEXT with a leading zero."""
    book = openpyxl.Workbook()
    first = book.active
    first.title = "Ghi chú"
    first["A1"] = "sheet đầu, không phải bảng cần đọc"
    stores = book.create_sheet(STORE_SHEET)
    stores.append(["BẢNG QUY ĐỔI KHO (DỮ LIỆU GIẢ)"])
    stores.append([])
    stores.append(["Mã kho", "Mã QH", "Vùng"])
    stores.append([10001, "QH-01", "Vùng 1"])
    stores.append([10002, "QH-02", "Vùng 2"])
    titles = book.create_sheet(TITLE_SHEET)
    titles.append(["Mã chức danh", "Chức danh", "Chức danh chuyển đổi"])
    titles.append(["00791", "Nhân viên mẫu", "Nhân viên"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture()
def upload(tmp_path):
    folder = UPLOAD_DIR / f"pytest_intake_{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "quy-doi.xlsx"
    path.write_bytes(mapping_workbook())
    yield str(path)
    shutil.rmtree(folder, ignore_errors=True)


def run(spec: dict, ref: str) -> pd.DataFrame:
    inputs = materialize_upload_inputs(spec, {"file": ref})
    result = asyncio.run(Interpreter().run_skill_spec(spec, inputs, extra={"run_id": "t"}))
    return result.outputs["rows"]


# ── the definition ────────────────────────────────────────────────────────────────

def test_old_version_is_unchanged_and_new_version_without_params_reads_like_it():
    old = entry("1.0.0")
    assert old["parameters"] == [] and old["spec"]["provenance"] == {
        "library_key": "form_upload:file"}
    assert old["spec"]["operations"][0]["params"] == {"mode": "concat"}
    new = entry("1.1.0")
    assert "provenance" not in new["spec"]  # no library key: the generator keeps 1.0.0
    assert bind_usage(new, {})["operations"][0]["params"] == {"mode": "concat"}


def test_the_step_sheet_reaches_the_upload_bridge():
    spec = bind_usage(entry("1.1.0"), {"sheet": STORE_SHEET})
    assert _upload_input_sheets(spec) == {"file": (STORE_SHEET, None)}
    assert _upload_input_sheets(bind_usage(entry("1.1.0"), {})) == {}


def test_two_ops_naming_different_sheets_for_one_input_fail_loud():
    spec = bind_usage(entry("1.1.0"), {"sheet": STORE_SHEET})
    other = json.loads(json.dumps(spec["operations"][0]))
    other.update(id="again", params={"mode": "concat", "sheet": TITLE_SHEET})
    spec["operations"].append(other)
    with pytest.raises(OperationError, match="hai cấu hình sheet"):
        _upload_input_sheets(spec)


# ── run: sheet + columns + text keys ──────────────────────────────────────────────

def test_reads_the_chosen_sheet_with_its_detected_header_and_number_codes_as_text(upload):
    spec = bind_usage(entry("1.1.0"), {
        "sheet": STORE_SHEET, "required_columns": ["Mã kho", "Mã QH"],
        "text_columns": ["Mã kho"], "unique_key": "Mã kho"})
    rows = run(spec, upload)
    assert list(rows.columns)[:3] == ["Mã kho", "Mã QH", "Vùng"]
    assert rows["Mã kho"].tolist() == ["10001", "10002"]
    assert rows["Mã QH"].tolist() == ["QH-01", "QH-02"]


def test_another_step_reads_another_sheet_of_the_same_file_keeping_leading_zeros(upload):
    spec = bind_usage(entry("1.1.0"), {
        "sheet": TITLE_SHEET, "required_columns": ["Mã chức danh", "Chức danh chuyển đổi"],
        "text_columns": ["Mã chức danh"], "unique_key": "Mã chức danh"})
    assert run(spec, upload)["Mã chức danh"].tolist() == ["00791"]


def test_missing_columns_stop_naming_the_sheet_and_every_missing_column(upload):
    spec = bind_usage(entry("1.1.0"), {
        "sheet": STORE_SHEET, "required_columns": ["Mã kho", "Mã vùng BHXH", "Loại"]})
    with pytest.raises(OperationError) as err:
        run(spec, upload)
    message = str(err.value)
    assert f"sheet '{STORE_SHEET}'" in message
    assert "Mã vùng BHXH, Loại" in message and "Mã QH" in message  # found columns listed


def test_a_sheet_the_file_lacks_stops_the_run(upload):
    spec = bind_usage(entry("1.1.0"), {"sheet": "Không có"})
    with pytest.raises(OperationError, match="Không có"):
        run(spec, upload)


# ── the checks themselves (operations/_intake_checks.py) ─────────────────────────

def test_no_declared_check_returns_the_same_table():
    frame = pd.DataFrame({"a": [1]})
    assert _intake_checks.apply(frame, {"mode": "concat", "sheet": "x"}) is frame


def test_text_columns_turn_numbers_into_codes_and_keep_text_and_gaps():
    frame = pd.DataFrame({"code": [57013, 57014], "f": [57013.0, None],
                          "t": ["00791", None], "n": [1.5, 2]})
    out = _intake_checks.apply(frame, {"text_columns": ["code", "f", "t", "n"]})
    assert out["code"].tolist() == ["57013", "57014"]
    assert out["f"].tolist()[0] == "57013" and pd.isna(out["f"].tolist()[1])
    assert out["t"].tolist()[0] == "00791" and out["t"].tolist()[1] is None
    assert out["n"].tolist() == ["1.5", "2"]
    assert frame["code"].tolist() == [57013, 57014]  # the input is not mutated


def test_duplicate_key_after_text_coercion_stops_naming_the_value():
    frame = pd.DataFrame({"code": [57013, "57013", None, None]}, dtype=object)
    with pytest.raises(OperationError, match="'57013'.*bị trùng"):
        _intake_checks.apply(frame, {"text_columns": ["code"], "unique_key": "code",
                                     "sheet": STORE_SHEET})
    # empty keys are not keys
    _intake_checks.apply(pd.DataFrame({"code": ["1", None, None, ""]}), {"unique_key": "code"})


def test_a_key_or_text_column_the_table_lacks_fails_loud():
    frame = pd.DataFrame({"a": [1]})
    with pytest.raises(OperationError, match="khoá: b"):
        _intake_checks.apply(frame, {"unique_key": "b"})
    with pytest.raises(OperationError, match="dạng chữ: c"):
        _intake_checks.apply(frame, {"text_columns": ["c"]})


# ── declared columns pick the header row (CI run_6d496627b00f411b) ───────────────

def test_declared_columns_win_over_a_two_row_header_guess(upload, monkeypatch):
    """On the real HR mapping sheet the heuristic guessed a TWO-row header (row 2 is
    text-heavy), so every name got the first data cell appended ("Mã kho 80303") and the
    required check failed. The row carrying every declared column is the header."""
    from services.runtime import csv_io

    monkeypatch.setattr(csv_io, "detect_excel_header_row", lambda *_a, **_k: [2, 3])
    spec = bind_usage(entry("1.1.0"), {
        "sheet": STORE_SHEET, "required_columns": ["Mã kho", "Mã QH"],
        "text_columns": ["Mã kho"], "unique_key": "Mã kho"})
    rows = run(spec, upload)
    assert list(rows.columns)[:3] == ["Mã kho", "Mã QH", "Vùng"]
    assert rows["Mã kho"].tolist() == ["10001", "10002"]


def test_without_declared_columns_the_header_guess_is_unchanged(upload, monkeypatch):
    from services.runtime import csv_io
    from services.runtime.excel_sheets import read_sheet_table

    calls = []
    real = csv_io.detect_excel_header_row
    monkeypatch.setattr(csv_io, "detect_excel_header_row",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    read_sheet_table(upload, sheet_name=STORE_SHEET)
    assert calls  # no header_names ⇒ the heuristic still decides
