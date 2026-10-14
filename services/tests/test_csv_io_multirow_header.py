"""Tests for the multi-row / merged-header capability added to ``csv_io``.

Covers ONLY the three surfaces the batch introduced (not the pre-existing single-row
detector, not the unrelated CSV path):

- ``read_merged_ranges`` (new): parses xlsx merge metadata to zero-based ``(r0, c0, r1, c1)``.
- ``detect_excel_header_row`` (widened): returns ``int`` (single-row header, existing
  behavior) OR ``list[int]`` (multi-row header signaled by a vertical merge at the
  header start).
- ``read_excel_robust`` (widened): when the detected header is a list, does a two-pass
  read that flattens the merged-header block to plain string column names.

Fixture strategy: build tiny xlsx workbooks in-memory with ``openpyxl`` (already a
project dep) so every case controls its own merged-cell layout and does not depend on
a captured customer file. Each test cleans up its temp file via ``tmp_path``.
"""

import io
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from openpyxl.utils import get_column_letter

from services.runtime.csv_io import (
    _col_letters_to_index,
    _flatten_header_grid,
    _header_cell_text,
    _parse_a1_range,
    detect_excel_header_row,
    read_excel_robust,
    read_merged_ranges,
)


# ── Fixture builders ──────────────────────────────────────────────────────────

def _write_workbook(path: Path, rows: "list[list]", *, merges: "list[str] | None" = None) -> Path:
    """Write a workbook to ``path`` with the given cell grid + A1-style merge refs."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, value in enumerate(row, start=1):
            ws.cell(row=r_idx, column=c_idx, value=value)
    for ref in merges or []:
        ws.merge_cells(ref)
    wb.save(str(path))
    return path


def _schedule_workbook(path: Path) -> Path:
    """Mirror the user's real schedule shape: 5 identifier cols VERTICALLY merged across
    rows 1–2, 7 day cols with 'Thứ X' on row 1 and a date on row 2, data from row 3."""
    header_row_1 = [
        "STT", "Tên Nhân Viên", "Mail", "Mã nhân viên", "Nhóm",
        "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "CN",
    ]
    header_row_2 = [
        None, None, None, None, None,
        "06/07/2026", "07/07/2026", "08/07/2026", "09/07/2026",
        "10/07/2026", "11/07/2026", "12/07/2026",
    ]
    data = [
        [1, "Nguyễn Phan Quỳnh Anh", "AnhNPQ3", 41996, "Leader Chat",
         "Ca 1", "Ca 1", "Ca 3", "Ca 3", "Ca 1", "Ca 3", "Ca 3"],
        [2, "Nguyễn Thị Bảo Nghi", "NghiNTB2", 46292, "Chat",
         "Ca 1", "Ca 2", "Ca 3", "Ca 1", "Ca 2", "Ca 2", "Ca 1"],
        [3, "Võ Kiều Nguyệt Nhi", "NhiVKN", 53357, "Chat",
         "Ca 1", "Off", "Ca 1", "Ca 2", "Ca 1", "Ca 3", "Ca 1"],
    ]
    merges = [f"{get_column_letter(c)}1:{get_column_letter(c)}2" for c in range(1, 6)]
    return _write_workbook(path, [header_row_1, header_row_2] + data, merges=merges)


def _schedule_workbook_realdates(path: Path, *, merged: bool) -> Path:
    """The schedule shape but with the row-2 day cells as REAL Excel DATE values (what a
    typed-in Vietnamese schedule actually stores), and identity cols EITHER merged or NOT
    (the 'visual-centre without a real merge' case the E2E exposed)."""
    import datetime as dt

    wb = openpyxl.Workbook()
    ws = wb.active
    ident = ["STT", "Tên Nhân Viên", "Mail", "Mã nhân viên", "Nhóm"]
    days = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "CN"]
    dates = [dt.date(2026, 7, d) for d in range(6, 13)]
    for c, h in enumerate(ident, start=1):
        ws.cell(row=1, column=c, value=h)
    for i, d in enumerate(days):
        ws.cell(row=1, column=6 + i, value=d)
        ws.cell(row=2, column=6 + i, value=dates[i])  # a real date cell
    row3 = [1, "Nguyễn Phan Quỳnh Anh", "AnhNPQ3", 41996, "Leader Chat",
            "Ca 1", "Ca 1", "Ca 3", "Ca 3", "Ca 1", "Ca 3", "Ca 2"]
    for c, v in enumerate(row3, start=1):
        ws.cell(row=3, column=c, value=v)
    if merged:
        for c in range(1, 6):
            ws.merge_cells(f"{get_column_letter(c)}1:{get_column_letter(c)}2")
    wb.save(str(path))
    return path


_EXPECTED_SCHEDULE_COLS = [
    "STT", "Tên Nhân Viên", "Mail", "Mã nhân viên", "Nhóm",
    "Thứ 2 06/07/2026", "Thứ 3 07/07/2026", "Thứ 4 08/07/2026",
    "Thứ 5 09/07/2026", "Thứ 6 10/07/2026", "Thứ 7 11/07/2026", "CN 12/07/2026",
]


# ── E2E-regression: no-merge sub-header + real-date header (the schedule bug) ──────

def test_detect_no_merge_subheader_returns_list(tmp_path):
    # The Vietnamese form pattern the merge path MISSES: identity cols visually centred
    # (blank row-2 cell, NOT a real merge), day cols carry a 2nd header line. Must still
    # be detected as a 2-row header via the sparse-sub-header fallback.
    p = _schedule_workbook_realdates(tmp_path / "nomerge.xlsx", merged=False)
    assert read_merged_ranges(p) == []          # confirms there is NO real merge
    assert detect_excel_header_row(p) == [0, 1]  # …yet a 2-row header is detected


def test_read_no_merge_subheader_realdates_flatten(tmp_path):
    # No merge + real Excel dates → the header still flattens to plain dd/MM/yyyy names,
    # the date row does NOT leak into the data, and one employee row remains.
    p = _schedule_workbook_realdates(tmp_path / "nomerge2.xlsx", merged=False)
    df = read_excel_robust(p, dtype=str)
    assert list(df.columns) == _EXPECTED_SCHEDULE_COLS
    assert len(df) == 1  # the date row was consumed as header, not a data row
    assert df["Mã nhân viên"].iloc[0] == "41996"
    assert df["Thứ 3 07/07/2026"].iloc[0] == "Ca 1"


def test_read_merged_realdates_flatten_dd_mm_yyyy(tmp_path):
    # Merged + real Excel dates → a date header cell renders dd/MM/yyyy (NOT the ISO
    # str(Timestamp) '2026-07-06 00:00:00' the bug produced).
    p = _schedule_workbook_realdates(tmp_path / "merged.xlsx", merged=True)
    df = read_excel_robust(p, dtype=str)
    assert list(df.columns) == _EXPECTED_SCHEDULE_COLS
    for col in df.columns[5:]:
        assert "00:00:00" not in col  # no ISO time leaked
        assert "/" in col             # dd/MM/yyyy


def _sparse_pivot_workbook(path: Path) -> Path:
    """A SPARSE wide pivot (overtime-log shape): 3 identity cols, weekday labels on row 1,
    REAL dates on row 2 with the identity cells left blank (no merge), and data rows that
    fill the identity cols plus only a FEW day cells — so every data row is NARROWER than
    the date sub-header (the density gate alone would reject the sub-header)."""
    import datetime as dt

    wb = openpyxl.Workbook()
    ws = wb.active
    days = ["T3", "T4", "T5", "T6", "T7", "CN", "T2"]
    for c, h in enumerate(["Tên Nhân Viên", "Mail", "Nhóm", *days], start=1):
        ws.cell(row=1, column=c, value=h)
    for i in range(len(days)):
        ws.cell(row=2, column=4 + i, value=dt.date(2026, 9, 1 + i))
    data = [
        ["Nguyễn Phạm Quỳnh Anh", "AnhNPQ1", "Chat", None, "17h-21h00", None, "16h-20h00"],
        ["Trần Thị Bích Ngọc", "NgocTTB2", "Chat", None, "17h-21h00"],
        ["Lê Văn Hùng", "HungLV3", "Hotline", None, None, None, "19h-15h00"],
    ]
    for r, row in enumerate(data, start=3):
        for c, v in enumerate(row, start=1):
            if v is not None:
                ws.cell(row=r, column=c, value=v)
    wb.save(str(path))
    return path


def test_detect_sparse_pivot_date_subheader_without_merge(tmp_path):
    # Data rows fill FEWER cells than the date sub-header — the sub-header must still be
    # detected because the rows below re-fill the identity columns it leaves blank.
    p = _sparse_pivot_workbook(tmp_path / "overtime.xlsx")
    assert read_merged_ranges(p) == []
    assert detect_excel_header_row(p) == [0, 1]


def test_read_sparse_pivot_keeps_dates_out_of_data(tmp_path):
    # The date row is consumed as header: the day columns carry the date, and no phantom
    # row with blank identity cells leaks into the data (it would unpivot into fake rows).
    p = _sparse_pivot_workbook(tmp_path / "overtime2.xlsx")
    df = read_excel_robust(p, dtype=str)
    assert list(df.columns[:4]) == ["Tên Nhân Viên", "Mail", "Nhóm", "T3 01/09/2026"]
    assert len(df) == 3
    assert df["Mail"].notna().all()
    assert df["T4 02/09/2026"].iloc[0] == "17h-21h00"


def test_single_col_sparse_row_is_not_a_subheader(tmp_path):
    # GUARD (no false positive): a header row + a first data row that fills only ONE
    # column (a section-label-ish sparse row) followed by a full row must NOT be mistaken
    # for a 2-row header — the ≥2-column sub-header gate keeps it single-row.
    p = _write_workbook(
        tmp_path / "sparse1.xlsx",
        [["A", "B", "C"], ["x", None, None], ["y", "z", "w"]],
    )
    assert detect_excel_header_row(p) == 0


def test_normal_single_header_unaffected_by_subheader_fallback(tmp_path):
    # A plain full-first-data-row file stays a single-row header (the fallback needs a
    # PROPER-SUBSET sparse row; a full data row is not a subset).
    p = _write_workbook(
        tmp_path / "plain.xlsx",
        [["A", "B", "C"], [1, 2, 3], [4, 5, 6]],
    )
    assert detect_excel_header_row(p) == 0


def test_header_cell_text_formats_date_and_datetime():
    import datetime as dt

    assert _header_cell_text(dt.date(2026, 7, 6)) == "06/07/2026"
    assert _header_cell_text(dt.datetime(2026, 7, 6)) == "06/07/2026"  # midnight → date only
    assert _header_cell_text(dt.datetime(2026, 7, 6, 8, 30, 0)) == "06/07/2026 08:30:00"
    assert _header_cell_text("Thứ 2") == "Thứ 2"
    assert _header_cell_text(41996) == "41996"


def test_preview_detect_columns_matches_run_reader(tmp_path):
    """TD-0026 / schedule E2E: the column PICKER (preview.detect_columns) MUST return the
    SAME flattened multi-row header the dry-run/run reader (read_excel_robust) does — else
    a value_vars/column pick can never match at run time. Both must yield the dated names.
    """
    from services.runtime.preview import detect_columns

    p = _schedule_workbook_realdates(tmp_path / "picker.xlsx", merged=False)
    picker_cols = detect_columns(p)["columns"]
    run_cols = list(read_excel_robust(p, dtype=str).columns)
    assert picker_cols == run_cols == _EXPECTED_SCHEDULE_COLS


# ── read_merged_ranges ────────────────────────────────────────────────────────

def test_read_merged_ranges_returns_zero_based_inclusive_rects(tmp_path):
    p = _write_workbook(
        tmp_path / "wb.xlsx",
        [["a", "b", "c"], ["d", "e", "f"], ["g", "h", "i"]],
        merges=["A1:A2", "B1:C1"],
    )
    ranges = sorted(read_merged_ranges(p))
    # A1:A2 → (0,0,1,0); B1:C1 → (0,1,0,2).
    assert ranges == [(0, 0, 1, 0), (0, 1, 0, 2)]


def test_read_merged_ranges_empty_when_no_merges(tmp_path):
    p = _write_workbook(tmp_path / "nomerge.xlsx", [["a", "b"], ["c", "d"]])
    assert read_merged_ranges(p) == []


def test_read_merged_ranges_from_bytesio(tmp_path):
    p = _write_workbook(tmp_path / "bio.xlsx", [["a", "b"], ["c", "d"]], merges=["A1:B1"])
    buf = io.BytesIO(p.read_bytes())
    assert read_merged_ranges(buf) == [(0, 0, 0, 1)]
    # After the call, the buffer is rewound so pandas can re-read from it.
    assert buf.tell() == 0


def test_read_merged_ranges_degrades_empty_on_non_xlsx_suffix(tmp_path):
    # A .xls suffix short-circuits (BIFF binary — no zip xml). Never raises.
    fake = tmp_path / "legacy.xls"
    fake.write_bytes(b"not really an xls file")
    assert read_merged_ranges(fake) == []


def test_read_merged_ranges_degrades_empty_on_corrupt_zip(tmp_path):
    bad = tmp_path / "corrupt.xlsx"
    bad.write_bytes(b"PK\x03\x04 not a real zip")
    assert read_merged_ranges(bad) == []


def test_read_merged_ranges_by_sheet_name(tmp_path):
    """Position 0 (default) hits the first sheet; a NAME selects any sheet."""
    p = tmp_path / "twosheets.xlsx"
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "First"
    ws1["A1"] = "a"
    ws1["B1"] = "b"
    ws1.merge_cells("A1:B1")
    ws2 = wb.create_sheet("Second")
    ws2["A1"] = "x"
    ws2["A2"] = "y"
    ws2.merge_cells("A1:A2")
    wb.save(str(p))

    assert read_merged_ranges(p, sheet_name=0) == [(0, 0, 0, 1)]
    assert read_merged_ranges(p, sheet_name="Second") == [(0, 0, 1, 0)]
    # An unknown name → empty (no raise).
    assert read_merged_ranges(p, sheet_name="Nope") == []


# ── A1 helpers (unit-level sanity) ────────────────────────────────────────────

@pytest.mark.parametrize(
    "letters,expected",
    [("A", 0), ("B", 1), ("Z", 25), ("AA", 26), ("AZ", 51), ("BA", 52)],
)
def test_col_letters_to_index(letters, expected):
    assert _col_letters_to_index(letters) == expected


@pytest.mark.parametrize(
    "ref,expected",
    [
        ("A1", (0, 0, 0, 0)),
        ("A1:A2", (0, 0, 1, 0)),
        ("B1:E2", (0, 1, 1, 4)),
        ("AA10:AB12", (9, 26, 11, 27)),
    ],
)
def test_parse_a1_range(ref, expected):
    assert _parse_a1_range(ref) == expected


def test_parse_a1_range_malformed_returns_none():
    assert _parse_a1_range("garbage") is None
    assert _parse_a1_range("A") is None
    assert _parse_a1_range("1A") is None


# ── _flatten_header_grid ──────────────────────────────────────────────────────

def test_flatten_header_grid_joins_non_empty_rows_with_space():
    rows = [
        ["STT", "Thứ 2", "Thứ 3"],
        [None, "06/07/2026", "07/07/2026"],
    ]
    assert _flatten_header_grid(rows) == ["STT", "Thứ 2 06/07/2026", "Thứ 3 07/07/2026"]


def test_flatten_header_grid_deduplicates_consecutive_identical_parts():
    # Same value on both rows (rare — some engines fill merged cells) → keep only one.
    rows = [["STT", "Thứ 2"], ["STT", "06/07/2026"]]
    assert _flatten_header_grid(rows) == ["STT", "Thứ 2 06/07/2026"]


def test_flatten_header_grid_empty_column_becomes_unnamed():
    rows = [[None, "Thứ 2"], [None, "06/07/2026"]]
    assert _flatten_header_grid(rows) == ["Unnamed: 0", "Thứ 2 06/07/2026"]


def test_flatten_header_grid_skips_nan_and_none_and_blank():
    import math

    rows = [["A", math.nan, "  ", None], ["a1", "b1", "c1", "d1"]]
    assert _flatten_header_grid(rows) == ["A a1", "b1", "c1", "d1"]


def test_flatten_header_grid_empty_input():
    assert _flatten_header_grid([]) == []


# ── detect_excel_header_row ───────────────────────────────────────────────────

def test_detect_returns_int_for_single_row_header(tmp_path):
    # Backwards-compat: no merges, header on row 0 → int 0 (existing behavior preserved).
    p = _write_workbook(
        tmp_path / "single.xlsx",
        [["A", "B", "C"], [1, 2, 3], [4, 5, 6]],
    )
    assert detect_excel_header_row(p) == 0


def test_detect_returns_int_for_offset_header_without_merges(tmp_path):
    # CQT-style: sparse title rows on top, dense header at row 2, data below.
    p = _write_workbook(
        tmp_path / "offset.xlsx",
        [
            ["Báo cáo tháng 7", None, None],
            [None, None, None],
            ["A", "B", "C"],
            [1, 2, 3],
        ],
    )
    assert detect_excel_header_row(p) == 2


def test_detect_returns_list_for_schedule_multi_row_header(tmp_path):
    # User's real schedule: 5 ident cols merged rows 1–2, day cols 2-row header. → [0, 1].
    p = _schedule_workbook(tmp_path / "sched.xlsx")
    assert detect_excel_header_row(p) == [0, 1]


def test_detect_multi_row_header_after_offset(tmp_path):
    # Title row 0, then merged header spanning rows 1–2, then data. → [1, 2].
    rows = [
        ["Bảng lịch tuần", None, None, None],
        ["STT", "Tên NV", "Thứ 2", "Thứ 3"],
        [None, None, "06/07/2026", "07/07/2026"],
        [1, "An", "Ca 1", "Ca 2"],
    ]
    merges = ["A2:A3", "B2:B3"]
    p = _write_workbook(tmp_path / "offset_multi.xlsx", rows, merges=merges)
    assert detect_excel_header_row(p) == [1, 2]


def test_detect_ignores_horizontal_only_title_merges(tmp_path):
    # A title merged HORIZONTALLY (A1:C1) with no vertical span → NOT a header block
    # extender. Existing offset logic picks the real header on row 1 (int, not list).
    rows = [
        ["Báo cáo tháng 7", None, None],
        ["A", "B", "C"],
        [1, 2, 3],
    ]
    p = _write_workbook(tmp_path / "hz.xlsx", rows, merges=["A1:C1"])
    assert detect_excel_header_row(p) == 1


def test_detect_ignores_merges_outside_header_start(tmp_path):
    # A vertical merge that starts BELOW the detected header start should NOT extend the
    # header — only merges at r0 == header_start count.
    rows = [
        ["A", "B", "C"],
        [1, 2, 3],
        [4, 5, 6],
    ]
    p = _write_workbook(tmp_path / "data_merge.xlsx", rows, merges=["A2:A3"])  # inside data
    assert detect_excel_header_row(p) == 0


def test_detect_caps_header_end_by_max_scan(tmp_path):
    # A pathological workbook with a full-column merge (A1:A50) must NOT report the whole
    # sheet as header — the ``max_scan-1`` + ``n-1`` cap keeps it bounded.
    rows = [["A", "B"]] + [[i, i + 1] for i in range(1, 20)]
    p = _write_workbook(tmp_path / "big_merge.xlsx", rows, merges=["A1:A50"])
    detected = detect_excel_header_row(p, max_scan=12)
    # We asked for max_scan=12; scan sees rows 0..11 (12 rows). Cap ⇒ ≤ 11.
    # (Also, only n-1 = 11 within scanned rows.)
    assert isinstance(detected, list)
    assert max(detected) <= 11


# ── read_excel_robust with a multi-row header ─────────────────────────────────

def test_read_excel_robust_flattens_multi_row_header_to_plain_names(tmp_path):
    p = _schedule_workbook(tmp_path / "sched_read.xlsx")
    df = read_excel_robust(p, dtype=str)
    # Column names are FLAT strings — the identifier columns keep just their row-1 label
    # (row-2 blank from vertical merge), the day columns join label + date with a space.
    assert list(df.columns) == [
        "STT", "Tên Nhân Viên", "Mail", "Mã nhân viên", "Nhóm",
        "Thứ 2 06/07/2026",
        "Thứ 3 07/07/2026",
        "Thứ 4 08/07/2026",
        "Thứ 5 09/07/2026",
        "Thứ 6 10/07/2026",
        "Thứ 7 11/07/2026",
        "CN 12/07/2026",
    ]
    # Data starts at the row IMMEDIATELY below the header block — 3 employees preserved.
    assert len(df) == 3
    # Row-order is preserved (deterministic — same file, same rows).
    assert df["Tên Nhân Viên"].tolist() == [
        "Nguyễn Phan Quỳnh Anh",
        "Nguyễn Thị Bảo Nghi",
        "Võ Kiều Nguyệt Nhi",
    ]
    # A day-cell reads out as the shift code the user entered (no coercion).
    assert df.loc[df["Tên Nhân Viên"] == "Nguyễn Thị Bảo Nghi", "Thứ 3 07/07/2026"].iloc[0] == "Ca 2"


def test_read_excel_robust_multi_header_preserves_date_string(tmp_path):
    """A header cell that LOOKS like a date must NOT be coerced to a Timestamp — pass-1
    reads header rows with ``dtype=str``, so the flat name stays ``"Thứ 2 06/07/2026"``."""
    p = _schedule_workbook(tmp_path / "sched_dates.xlsx")
    df = read_excel_robust(p)  # no dtype override on data — still expect string headers
    for col in df.columns[5:]:
        assert isinstance(col, str)
        assert "/" in col  # the date fragment survived as a raw string


def test_read_excel_robust_single_row_header_unchanged(tmp_path):
    # A single-row-header workbook still reads via the ORIGINAL one-pass path (no
    # regression). We assert the frame shape + first column name are what pandas would
    # produce without the batch's changes.
    p = _write_workbook(
        tmp_path / "single_pass.xlsx",
        [["A", "B", "C"], [1, 2, 3], [4, 5, 6]],
    )
    df = read_excel_robust(p)
    assert list(df.columns) == ["A", "B", "C"]
    assert df.shape == (2, 3)


def test_read_excel_robust_multi_row_header_respects_max_rows(tmp_path):
    p = _schedule_workbook(tmp_path / "sched_cap.xlsx")
    df = read_excel_robust(p, dtype=str, max_rows=2)
    assert len(df) == 2  # trimmed AFTER the header block, not including it


def test_read_excel_robust_explicit_list_header_wins_over_detection(tmp_path):
    # A caller may FORCE a specific header layout — the two-pass flatten still runs.
    p = _write_workbook(
        tmp_path / "explicit.xlsx",
        [
            ["Top", "Top"],
            ["A", "B"],
            [1, 2],
            [3, 4],
        ],
    )
    df = read_excel_robust(p, header=[0, 1])
    # Row 0 has "Top" merged into both cells (open-format single-value repetition would
    # dedupe, but here they were WRITTEN twice) → deduplicated by _flatten_header_grid,
    # producing "Top A" and "Top B".
    assert list(df.columns) == ["Top A", "Top B"]
    assert len(df) == 2


def test_read_excel_robust_header_length_1_list_normalises_to_int(tmp_path):
    # ``header=[0]`` is equivalent to ``header=0`` — avoid a pointless two-pass read.
    p = _write_workbook(
        tmp_path / "single_list.xlsx",
        [["A", "B"], [1, 2]],
    )
    df = read_excel_robust(p, header=[0])
    assert list(df.columns) == ["A", "B"]
    assert df.shape == (1, 2)


def test_read_excel_robust_multi_row_header_from_bytes(tmp_path):
    p = _schedule_workbook(tmp_path / "sched_bytes.xlsx")
    data = p.read_bytes()
    df = read_excel_robust(data, dtype=str)
    assert "Thứ 2 06/07/2026" in df.columns
    assert len(df) == 3


def test_read_excel_robust_deterministic_repeated_reads(tmp_path):
    p = _schedule_workbook(tmp_path / "sched_det.xlsx")
    a = read_excel_robust(p, dtype=str)
    b = read_excel_robust(p, dtype=str)
    pd.testing.assert_frame_equal(a, b)
