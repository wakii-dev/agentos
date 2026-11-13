"""``uploaded_table_intake@1.1.0`` — a sheet per step + declared columns (spec
``hr-12-bhxh-decrease-resigned`` R-19 / R-20, T-19); ``@1.2.0`` — + a key of several columns
(``unique_key_columns``), a row bound (``max_rows``) and fully blank rows dropped (op constant
``drop_blank_rows``) (spec ``hr-07a-econtract-import-prep`` R-15, OQ-T13).

DB-free: the definition is bound exactly like a usage (``contract_trial.bind_usage``), the
file is a LOCAL upload under ``UPLOAD_DIR`` (the LFI-bounded branch of the upload bridge) and
the bound spec runs through the interpreter. Synthetic workbook only (no HR data).
"""
from __future__ import annotations

import asyncio
import io
import json
import re
import shutil
import uuid

import openpyxl
import pandas as pd
import pytest

from services.api.config import UPLOAD_DIR
from services.runtime.operations import _intake_checks
from services.runtime.operations.base import OperationError
from services.runtime.reconciliation import provenance
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.upload_data import _upload_input_sheets, materialize_upload_inputs
from services.runtime.workforce_seed import load_pack

STORE_SHEET = "Bảng kho (giả)"
TITLE_SHEET = "Bảng chức danh (giả)"
#: 2 data rows; a fully blank row between them and 3 after them (R-15, Review Focus 3)
STAFF_SHEET = "Nhân viên (giả)"
#: 2 data rows followed by 3 fully blank rows
STAFF_TAIL_SHEET = "Nhân viên cuối trống (giả)"
STAFF_HEADER = ["Mã NV", "Họ tên", "Mã loại HĐ"]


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
    first_row = ["NV-MOCK-0701", "Nhân viên A", "0008"]
    second_row = ["NV-MOCK-0702", "Nhân viên B", "0005"]
    staff = book.create_sheet(STAFF_SHEET)
    for row in (STAFF_HEADER, first_row, [], second_row, [], [], []):
        staff.append(row)
    tail = book.create_sheet(STAFF_TAIL_SHEET)
    for row in (STAFF_HEADER, first_row, second_row, [], [], []):
        tail.append(row)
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


def test_1_2_0_is_1_1_0_plus_the_pair_key_and_the_row_bound():
    old, new = entry("1.1.0"), entry("1.2.0")
    assert "provenance" not in new["spec"]  # no library key: form_upload:file stays 1.0.0
    keyed = [e["version"] for e in load_pack("library-table")["skills"]
             if e["skill_id"] == "uploaded_table_intake" and "provenance" in e["spec"]]
    assert keyed == ["1.0.0"]
    added = ["unique_key_columns", "max_rows"]
    assert [p["name"] for p in new["parameters"]] == [p["name"] for p in old["parameters"]] + added
    inputs = {i["name"]: i for i in new["spec"]["inputs"]}
    assert [i["name"] for i in new["spec"]["inputs"]] == [
        i["name"] for i in old["spec"]["inputs"]] + added
    assert (inputs["unique_key_columns"]["type"], inputs["max_rows"]["type"]) == (
        "array", "integer")
    assert not inputs["unique_key_columns"]["required"] and not inputs["max_rows"]["required"]
    # drop_blank_rows is a constant of the op, never a usage parameter / input
    assert new["spec"]["operations"][0]["params"]["drop_blank_rows"] is True
    assert "drop_blank_rows" not in old["spec"]["operations"][0]["params"]
    assert bind_usage(new, {})["operations"][0]["params"] == {
        "mode": "concat", "drop_blank_rows": True}
    bound = bind_usage(new, {"unique_key_columns": ["Mã", "Mẫu"], "max_rows": 200})
    assert bound["operations"][0]["params"] == {
        "mode": "concat", "drop_blank_rows": True, "unique_key_columns": ["Mã", "Mẫu"],
        "max_rows": 200}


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


# ── 1.2.0: a key of several columns + a row bound (spec hr-07a-econtract-import-prep R-15) ──

def test_a_two_column_key_stops_on_a_duplicate_pair_naming_it():
    frame = pd.DataFrame({"Mã": ["0008", "0008", "0005"], "Mẫu": ["HD24T", "HD24T", "HD12T"]})
    with pytest.raises(OperationError, match=r"Mã = '0008' / Mẫu = 'HD24T'.*bị trùng"):
        _intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})


def test_a_two_column_key_accepts_the_same_code_with_another_template():
    frame = pd.DataFrame({"Mã": ["0008", "0008"], "Mẫu": ["HD24T", "HD24T_PLBN"]})
    assert len(_intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})) == 2


def test_a_row_with_a_blank_key_cell_is_not_a_key():
    frame = pd.DataFrame({"Mã": ["0012", "0012"], "Mẫu": [None, ""]})
    assert len(_intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})) == 2


@pytest.mark.parametrize("missing", [pd.NaT, pd.NA], ids=["nat", "pd-na"])
def test_a_missing_date_or_nullable_key_cell_is_not_a_duplicate(missing):
    """A date / nullable key column holds ``NaT`` / ``pd.NA`` for its empty cells: two such
    rows are two rows without a key, not one key repeated (no false stop)."""
    day = pd.Timestamp("2026-11-15")
    pair = pd.DataFrame({"Mã": ["0008", "0008", "0008"], "Ngày": [missing, missing, day]},
                        dtype=object)
    assert len(_intake_checks.apply(pair, {"unique_key_columns": ["Mã", "Ngày"]})) == 3
    single = pd.DataFrame({"Ngày": [missing, missing, day]}, dtype=object)
    assert len(_intake_checks.apply(single, {"unique_key": "Ngày"})) == 3


@pytest.mark.parametrize("bad", [["Mã"], "Mã", ["Mã", "Mã"], []])
def test_unique_key_columns_needs_two_distinct_names(bad):
    with pytest.raises(OperationError, match="unique_key_columns"):
        _intake_checks.apply(pd.DataFrame({"Mã": ["1"]}), {"unique_key_columns": bad})


def test_unique_key_and_unique_key_columns_are_exclusive():
    with pytest.raises(OperationError, match="chỉ khai một"):
        _intake_checks.apply(pd.DataFrame({"a": ["1"], "b": ["2"]}),
                             {"unique_key": "a", "unique_key_columns": ["a", "b"]})


@pytest.mark.parametrize(("rows", "ok"), [(0, False), (1, True), (200, True), (201, False)])
def test_max_rows_bounds_the_table(rows, ok):
    frame = pd.DataFrame({"Mã NV": [f"NV-{i}" for i in range(rows)]})
    if ok:
        assert len(_intake_checks.apply(frame, {"max_rows": 200})) == rows
    else:
        with pytest.raises(OperationError, match=rf"có {rows} dòng|không có dòng"):
            _intake_checks.apply(frame, {"max_rows": 200})


@pytest.mark.parametrize("bad", [0, -1, True, "200", 2.5])
def test_max_rows_must_be_a_positive_integer(bad):
    with pytest.raises(OperationError, match="max_rows"):
        _intake_checks.apply(pd.DataFrame({"a": ["1"]}), {"max_rows": bad})


def test_the_pair_key_is_compared_after_the_text_coercion_and_names_the_sheet():
    frame = pd.DataFrame({"Mã": [8, "8"], "Mẫu": ["HD24T", "HD24T"]}, dtype=object)
    with pytest.raises(OperationError, match=rf"{re.escape(STORE_SHEET)}'.*Mã = '8' / Mẫu"):
        _intake_checks.apply(frame, {"text_columns": ["Mã"], "sheet": STORE_SHEET,
                                     "unique_key_columns": ["Mã", "Mẫu"]})
    with pytest.raises(OperationError, match="khoá: Mẫu"):
        _intake_checks.apply(pd.DataFrame({"Mã": ["1"]}), {"unique_key_columns": ["Mã", "Mẫu"]})


# ── 1.2.0: fully blank rows are not rows (drop_blank_rows, Review Focus 3) ───────

def _with_blank_rows() -> pd.DataFrame:
    """[data, blank, data, partly blank, blank, blank] — blank = None / NaN / NaT / spaces."""
    nat = pd.NaT
    return pd.DataFrame({
        "Mã NV": ["NV-MOCK-0701", None, "NV-MOCK-0702", None, float("nan"), "  "],
        "Ngày": [pd.Timestamp("2024-01-02"), nat, pd.Timestamp("2024-01-03"), nat, nat, nat],
        "Mã loại HĐ": [8, float("nan"), 5, 12, None, float("nan")],
    })


def test_drop_blank_rows_drops_middle_and_trailing_blank_rows_before_the_row_bound():
    frame = provenance.attach_source_rows(_with_blank_rows(), source_id="s",
                                          first_row_number=2)
    out = _intake_checks.apply(frame, {"drop_blank_rows": True, "max_rows": 3,
                                       "text_columns": ["Mã loại HĐ"]})
    assert out["Mã NV"].tolist()[:2] == ["NV-MOCK-0701", "NV-MOCK-0702"]
    assert out["Mã loại HĐ"].tolist() == ["8", "5", "12"]  # the partly blank row stays
    assert list(out.index) == [0, 1, 2]
    # each kept row keeps the Excel row it came from
    assert [r.sources[0].row_number for r in provenance.lineage_rows(out)] == [2, 4, 5]
    assert len(frame) == 6  # the input is not mutated
    with pytest.raises(OperationError, match="có 3 dòng, quá 2 dòng"):
        _intake_checks.apply(_with_blank_rows(), {"drop_blank_rows": True, "max_rows": 2})
    blank_only = _with_blank_rows().iloc[[1, 4, 5]]
    with pytest.raises(OperationError, match="không có dòng dữ liệu nào"):
        _intake_checks.apply(blank_only, {"drop_blank_rows": True, "max_rows": 2})


def test_without_drop_blank_rows_every_row_is_kept_as_before():
    frame = _with_blank_rows()
    assert len(_intake_checks.apply(frame, {"max_rows": 6})) == 6
    assert len(_intake_checks.apply(frame, {"drop_blank_rows": False, "max_rows": 6})) == 6
    with pytest.raises(OperationError, match="có 6 dòng"):
        _intake_checks.apply(frame, {"max_rows": 3})
    assert _intake_checks.apply(frame, {"drop_blank_rows": True}).shape[0] == 3


@pytest.mark.parametrize("bad", ["true", 1, 0, "yes", ["true"]])
def test_drop_blank_rows_must_be_true_or_false(bad):
    with pytest.raises(OperationError, match="'drop_blank_rows' phải là true/false"):
        _intake_checks.apply(pd.DataFrame({"a": ["1"]}), {"drop_blank_rows": bad})


# ── 1.2.0 end to end: blank rows of the file are not rows (Review Focus 3) ───────

def _staff_spec(sheet: str) -> dict:
    return bind_usage(entry("1.2.0"), {
        "sheet": sheet, "required_columns": ["Mã NV", "Mã loại HĐ"],
        "text_columns": ["Mã loại HĐ"], "unique_key": "Mã NV", "max_rows": 2})


def test_trailing_blank_rows_are_not_counted_against_max_rows(upload):
    rows = run(_staff_spec(STAFF_TAIL_SHEET), upload)
    assert rows["Mã NV"].tolist() == ["NV-MOCK-0701", "NV-MOCK-0702"]


def test_blank_rows_in_the_middle_and_at_the_end_are_not_counted_against_max_rows(upload):
    rows = run(_staff_spec(STAFF_SHEET), upload)
    assert rows["Mã NV"].tolist() == ["NV-MOCK-0701", "NV-MOCK-0702"]
    assert rows["Mã loại HĐ"].tolist() == ["0008", "0005"]


def test_1_1_0_still_hands_on_the_middle_blank_row_the_reader_keeps(upload):
    spec = bind_usage(entry("1.1.0"), {
        "sheet": STAFF_SHEET, "required_columns": ["Mã NV", "Mã loại HĐ"],
        "text_columns": ["Mã loại HĐ"], "unique_key": "Mã NV"})
    codes = run(spec, upload)["Mã NV"].tolist()
    assert len(codes) == 3 and codes[0] == "NV-MOCK-0701" and codes[2] == "NV-MOCK-0702"
    assert pd.isna(codes[1])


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
