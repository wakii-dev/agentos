"""Sample upload sheet inventory (spec excel-multi-sheet-selection R-1/R-3/R-4, T-3)
plus the per-sheet ROW samples that make a later sheet pick restore real data
(spec trial-sample-grounding R-1/R-5, T-1/T-2).

DB-free: exercises the sampler helpers the ``/intake/sample-columns`` route delegates to.
"""

import json

import pytest
from fastapi import HTTPException

from services.api._intake_column_gate import (
    apply_sheet_choice,
    promote_sheet_columns,
    sample_sheets_by_source,
)
from services.api._intake_sampling import detect_columns_from_bytes, merge_sample_columns
from services.tests._excel_multisheet_fixtures import (
    DIRECTORY_HEADER,
    OVERTIME_HEADER,
    TEMPLATE_HEADER,
    overtime_workbook,
    single_sheet_workbook,
    workbook_with_real_date_cells,
)


def test_multi_sheet_sample_lists_sheets_and_never_reads_first_sheet_as_columns():
    out = detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook(hidden_sheet=True))
    assert [s["name"] for s in out["sheets"]] == ["Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu", "Tham số"]
    assert out["sheets"][3]["visible"] is False
    assert out["sheet_used"] is None
    assert out["columns"] == [] and "row_sample" not in out
    assert set(out["sheet_columns"]) == {"Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu"}
    assert out["sheet_columns"]["Tăng ca Tháng 8"] == OVERTIME_HEADER


def test_explicit_sheet_reads_that_sheet_with_row_sample():
    out = detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook(), sheet="danh ba")
    assert out["sheet_used"] == "Danh bạ"
    assert out["columns"] == DIRECTORY_HEADER
    assert out["row_sample"][0]["Họ và tên"] == "Nguyễn Văn An"


def test_single_sheet_sample_reports_the_sheet_used():
    out = detect_columns_from_bytes("one.xlsx", single_sheet_workbook("Dữ liệu"))
    assert out["sheet_used"] == "Dữ liệu"
    assert out["columns"] == ["Mã", "Tên", "Số lượng"]
    assert "sheet_columns" not in out


def test_unknown_sheet_is_a_400_not_a_silent_first_sheet():
    with pytest.raises(HTTPException) as exc:
        detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook(), sheet="Không có")
    assert exc.value.status_code == 400


def test_slot_keeps_latest_workbook_inventory_and_source_map_strips_prefix():
    payload = {"filename": "tang_ca.xlsx", "columns": [],
               **{k: v for k, v in detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook()).items()
                  if k in ("sheets", "sheet_used")}}
    spec = merge_sample_columns(None, "intake:Tăng ca", payload)
    assert [s["name"] for s in spec["sample_columns"]["intake:Tăng ca"]["sheets"]][:2] == \
        ["Danh bạ", "Tăng ca Tháng 8"]
    by_source = sample_sheets_by_source(spec)
    assert list(by_source) == ["Tăng ca"] and len(by_source["Tăng ca"]) == 3


def test_csv_slot_has_no_sheets_key():
    spec = merge_sample_columns(None, "intake:CSV", {"filename": "a.csv", "columns": ["A"]})
    assert "sheets" not in spec["sample_columns"]["intake:CSV"]
    assert sample_sheets_by_source(spec) == {}


# ── spec trial-sample-grounding R-1/R-5 · T-1: per-sheet ROW samples ──────────
#
# Root cause these guard: a multi-sheet workbook deliberately reports NO columns until the
# user picks a sheet, so the api layer's row-sample read short-circuits and the slot is
# persisted WITHOUT ``row_sample``. By the time the sheet IS picked the upload bytes are gone
# (nothing retains them), so the Mode-A trial silently ran on a fabricated frame. Keeping a
# bounded row sample PER SHEET at upload time is what makes the later pick restore real data.


def _slot_payload(filename: str, content: bytes) -> dict:
    """The payload the ``/intake/sample-columns`` route persists for one upload (it supplies
    ``filename``; the detector supplies the rest)."""
    return {"filename": filename, **detect_columns_from_bytes(filename, content)}


def test_multi_sheet_sample_keeps_row_samples_for_every_offered_sheet():
    out = detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook(hidden_sheet=True))
    # Same sheets that are OFFERED as options carry rows — no more, no fewer (a hidden sheet
    # is neither offered nor sampled).
    assert set(out["sheet_row_samples"]) == set(out["sheet_columns"])
    assert "Tham số" not in out["sheet_row_samples"]
    # Columns still deliberately empty — T-1 must not turn the picker into "first sheet wins".
    assert out["columns"] == [] and out["sheet_used"] is None

    overtime = out["sheet_row_samples"]["Tăng ca Tháng 8"]
    assert len(overtime) == 4, "all 4 data rows under the real header row (title rows skipped)"
    assert list(overtime[0]) == OVERTIME_HEADER
    # The header row is detected BELOW the document-style title rows — a row sample taken from
    # row 0 would carry "BẢNG CHẤM CÔNG…" as a column value instead.
    assert overtime[0]["Mail"] == "annv"

    # A sheet whose header also sits below a title still samples correctly.
    assert list(out["sheet_row_samples"]["Biểu mẫu"][0]) == TEMPLATE_HEADER


def test_row_sample_values_stay_NATIVE_not_stringified():
    """The two-read decision in ``_sheet_header_and_rows`` exists for this: columns are read
    with ``dtype=str`` (the multi-row/dated-header flatten needs it) but rows must keep native
    dtypes. A stringified numeric column makes a downstream ``aggregate sum`` fail on data that
    is perfectly fine — a FALSE red, which is the whole class of bug this spec removes."""
    out = detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook())
    hours = out["sheet_row_samples"]["Tăng ca Tháng 8"][1]["Số giờ tăng ca"]
    assert not isinstance(hours, str), f"numeric column arrived stringified: {hours!r}"
    assert hours == 3.5


def test_row_samples_are_json_safe_for_REAL_date_cells():
    """A genuine date cell reads back as a ``pandas.Timestamp`` — not JSON-serializable, and
    the exact shape that once 500'd this response on real đối-soát data. Rows go through the
    shared ``preview._clean_record``, so the whole map must serialize."""
    out = detect_columns_from_bytes("gd.xlsx", workbook_with_real_date_cells())
    json.dumps(out["sheet_row_samples"])  # must not raise
    assert out["sheet_row_samples"]["Giao dịch"][0]["Ngày giao dịch"].startswith("2026-05-19")
    assert out["sheet_row_samples"]["Bản sao của Giao dịch"][0]["Ngày"].startswith("2026-05-21")


# ── spec trial-sample-grounding R-1 · T-2: picking a sheet promotes its rows ──


def test_choosing_a_sheet_promotes_THAT_sheets_rows_to_row_sample():
    spec = merge_sample_columns(None, "intake:Tăng ca",
                                _slot_payload("tang_ca.xlsx", overtime_workbook()))
    new_spec, error = apply_sheet_choice(spec, "intake:Tăng ca", "Tăng ca Tháng 8", "tang_ca.xlsx")
    assert error is None

    entry = new_spec["sample_columns"]["intake:Tăng ca"]["files"][0]
    assert entry["sheet_used"] == "Tăng ca Tháng 8"
    assert entry["columns"] == OVERTIME_HEADER
    # The promoted rows belong to the CHOSEN sheet, not to whichever sheet came first.
    assert list(entry["row_sample"][0]) == OVERTIME_HEADER
    assert entry["row_sample"][0]["Mail"] == "annv"

    # Re-picking a different sheet re-promotes that sheet's rows (no stale carry-over).
    other, error = apply_sheet_choice(new_spec, "intake:Tăng ca", "Danh bạ", "tang_ca.xlsx")
    assert error is None
    other_entry = other["sample_columns"]["intake:Tăng ca"]["files"][0]
    assert other_entry["columns"] == DIRECTORY_HEADER
    assert list(other_entry["row_sample"][0]) == DIRECTORY_HEADER


def test_choosing_SEVERAL_sheets_binds_them_all_and_unions_their_columns():
    """One workbook feeding the process from two sheets (reference list + data): the pick
    lands on ``sources[i].sheets`` as the full list (the builder makes one producer per
    sheet) and the column pickers see every column of both sheets."""
    spec = merge_sample_columns(None, "intake:Tăng ca",
                                _slot_payload("tang_ca.xlsx", overtime_workbook()))
    spec["intake"] = {"sources": [{"name": "Tăng ca", "kind": "file", "role": "input"}]}
    new_spec, error = apply_sheet_choice(
        spec, "intake:Tăng ca", ["Danh bạ", "Tăng ca Tháng 8"], "tang_ca.xlsx")
    assert error is None
    assert new_spec["intake"]["sources"][0]["sheets"] == ["Danh bạ", "Tăng ca Tháng 8"]
    entry = new_spec["sample_columns"]["intake:Tăng ca"]["files"][0]
    assert entry["sheets_used"] == ["Danh bạ", "Tăng ca Tháng 8"]
    assert set(DIRECTORY_HEADER) | set(OVERTIME_HEADER) == set(entry["columns"])

    # Back to ONE sheet clears the multi marker (no stale list).
    one, _ = apply_sheet_choice(new_spec, "intake:Tăng ca", ["Danh bạ"], "tang_ca.xlsx")
    assert "sheets_used" not in one["sample_columns"]["intake:Tăng ca"]["files"][0]


def test_choosing_an_unknown_or_empty_sheet_list_is_refused():
    spec = merge_sample_columns(None, "intake:Tăng ca",
                                _slot_payload("tang_ca.xlsx", overtime_workbook()))
    assert apply_sheet_choice(spec, "intake:Tăng ca", [], "tang_ca.xlsx")[1]
    assert "NOPE" in apply_sheet_choice(spec, "intake:Tăng ca", ["Danh bạ", "NOPE"])[1]


def test_choosing_a_sheet_leaves_the_OTHER_files_of_the_slot_untouched():
    """TD-0053 class: one file's pick must never rewrite a sibling file's sample."""
    spec = merge_sample_columns(None, "intake:Tăng ca",
                                _slot_payload("thang8.xlsx", overtime_workbook(month=8)))
    spec = merge_sample_columns(spec, "intake:Tăng ca",
                                _slot_payload("thang9.xlsx", overtime_workbook(month=9)))
    before = spec["sample_columns"]["intake:Tăng ca"]["files"][1]

    new_spec, error = apply_sheet_choice(spec, "intake:Tăng ca", "Danh bạ", "thang8.xlsx")
    assert error is None
    files = new_spec["sample_columns"]["intake:Tăng ca"]["files"]
    assert files[0]["sheet_used"] == "Danh bạ"
    assert files[1] == before, "sibling upload was rewritten by another file's sheet pick"


def test_legacy_slot_without_stored_rows_gets_NO_invented_row_sample():
    """A session sampled BEFORE T-1 has no ``sheet_row_samples``. The pick must not fabricate
    a sample — healing it is the dry-run's job (T-2b), and inventing one here would recreate
    exactly the silent-wrong this spec removes."""
    payload = _slot_payload("tang_ca.xlsx", overtime_workbook())
    payload.pop("sheet_row_samples")
    spec = merge_sample_columns(None, "intake:Tăng ca", payload)

    new_spec, error = apply_sheet_choice(spec, "intake:Tăng ca", "Danh bạ", "tang_ca.xlsx")
    assert error is None
    entry = new_spec["sample_columns"]["intake:Tăng ca"]["files"][0]
    assert entry["columns"] == DIRECTORY_HEADER  # the pick still works
    assert "row_sample" not in entry


def test_promote_sheet_columns_read_path_keeps_the_row_sample():
    """``promote_sheet_columns`` is a read-path projection over the same entries — it must not
    drop the keys T-1/T-2 added (else a resumed session loses its sample again)."""
    spec = merge_sample_columns(None, "intake:Tăng ca",
                                _slot_payload("tang_ca.xlsx", overtime_workbook()))
    picked, _ = apply_sheet_choice(spec, "intake:Tăng ca", "Danh bạ", "tang_ca.xlsx")

    projected = promote_sheet_columns(picked)
    entry = projected["sample_columns"]["intake:Tăng ca"]["files"][0]
    assert entry["row_sample"] == picked["sample_columns"]["intake:Tăng ca"]["files"][0]["row_sample"]


# ── TD-0191: picking a sheet must restore its real-date flags too ─────────────
#
# Same root cause as the row samples above: a workbook needing a sheet pick reported no
# columns at upload, so the sampler short-circuited and the slot was persisted without
# ``column_meta``. The pick then restored `columns` but not the flags, so the derive picker
# demanded a date format for a column that already arrives as a real date (derive-date-format
# R-6 says such a column needs none).


def test_multi_sheet_sample_flags_real_date_columns_per_sheet():
    out = detect_columns_from_bytes("gd.xlsx", workbook_with_real_date_cells())

    assert out["sheet_column_meta"]["Giao dịch"]["Ngày giao dịch"] == {"is_datetime": True}
    # A text/number column is ABSENT rather than False — a string date needs an explicit format.
    assert "Số tiền" not in out["sheet_column_meta"]["Giao dịch"]
    assert out["sheet_column_meta"]["Bản sao của Giao dịch"]["Ngày"] == {"is_datetime": True}


def test_date_columns_written_as_TEXT_are_not_flagged():
    """The guard against the opposite silent-wrong: flagging a date-looking STRING would make
    the picker skip the format input for a column runtime cannot parse without one."""
    out = detect_columns_from_bytes("tang_ca.xlsx", overtime_workbook())
    # ``overtime_workbook`` writes its dates as strings ("05/08/2026").
    assert out["sheet_column_meta"]["Tăng ca Tháng 8"].get("Ngày") is None


def test_choosing_a_sheet_promotes_THAT_sheets_column_meta():
    spec = merge_sample_columns(None, "intake:GD",
                                _slot_payload("gd.xlsx", workbook_with_real_date_cells()))

    picked, error = apply_sheet_choice(spec, "intake:GD", "Giao dịch", "gd.xlsx")
    assert error is None
    entry = picked["sample_columns"]["intake:GD"]["files"][0]
    assert entry["column_meta"]["Ngày giao dịch"] == {"is_datetime": True}
    # The slot-level union (what flat consumers read) carries it as well.
    assert picked["sample_columns"]["intake:GD"]["column_meta"]["Ngày giao dịch"] == {
        "is_datetime": True}

    # Re-picking the other sheet swaps in ITS flags — no stale carry-over.
    other, error = apply_sheet_choice(picked, "intake:GD", "Bản sao của Giao dịch", "gd.xlsx")
    assert error is None
    other_meta = other["sample_columns"]["intake:GD"]["files"][0]["column_meta"]
    assert "Ngày" in other_meta and "Ngày giao dịch" not in other_meta


def test_legacy_slot_without_stored_meta_gets_NO_invented_flags():
    """A session sampled before TD-0191 has no ``sheet_column_meta``. Inventing a flag would be
    worse than having none: the picker would skip the format input for an unparseable column."""
    payload = _slot_payload("gd.xlsx", workbook_with_real_date_cells())
    payload.pop("sheet_column_meta")
    spec = merge_sample_columns(None, "intake:GD", payload)

    picked, error = apply_sheet_choice(spec, "intake:GD", "Giao dịch", "gd.xlsx")
    assert error is None
    assert not picked["sample_columns"]["intake:GD"]["files"][0].get("column_meta")


def test_ONE_classifier_backs_both_sampling_lanes():
    """TD-0191 removed a second copy of the per-frame loop. Pinning the delegation keeps the
    picker and the runtime from ever disagreeing about which columns need a format."""
    import pandas as pd

    from services.api._intake_sampling import _column_datetime_meta
    from services.runtime.datetime_util import column_datetime_meta

    frame = pd.DataFrame({
        "real": pd.to_datetime(["2026-05-19", "2026-05-20"]),
        "text": ["19/05/2026", "20/05/2026"],
    })
    assert _column_datetime_meta(frame) == column_datetime_meta(frame)
    assert _column_datetime_meta(frame) == {"real": {"is_datetime": True}}
