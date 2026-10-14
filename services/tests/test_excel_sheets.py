"""Sheet inventory + binding (spec excel-multi-sheet-selection R-1/R-2/R-6/R-7, T-1/T-2).

Fixtures are synthetic (``_excel_multisheet_fixtures``) — no real BRD file exists (OQ-5).
"""

import io

import pytest

from services.runtime.csv_io import read_excel_robust
from services.runtime.excel_sheets import (
    SheetInfo,
    SheetNotFoundError,
    find_sheet,
    is_workbook_name,
    list_sheets,
    match_sheet_pattern,
    resolve_configured_sheet,
    suggest_sheet_pattern,
    visible_sheet_names,
)
from services.tests._excel_multisheet_fixtures import (
    DIRECTORY_HEADER,
    OVERTIME_HEADER,
    TEMPLATE_HEADER,
    overtime_workbook,
    single_sheet_workbook,
)


def _sheets(*names, hidden=()):
    return [SheetInfo(name=n, index=i, visible=n not in hidden) for i, n in enumerate(names)]


# ── R-1 inventory ─────────────────────────────────────────────────────────────


def test_list_sheets_keeps_workbook_order_and_visibility():
    sheets = list_sheets(overtime_workbook(hidden_sheet=True))
    assert [s.name for s in sheets] == ["Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu", "Tham số"]
    assert [s.index for s in sheets] == [0, 1, 2, 3]
    assert visible_sheet_names(sheets) == ["Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu"]
    assert sheets[3].to_dict() == {"name": "Tham số", "index": 3, "visible": False}


def test_list_sheets_accepts_path_bytes_and_rewinds_bytesio(tmp_path):
    content = single_sheet_workbook("Dữ liệu")
    path = tmp_path / "one.xlsx"
    path.write_bytes(content)
    buf = io.BytesIO(content)
    assert [s.name for s in list_sheets(path)] == ["Dữ liệu"]
    assert [s.name for s in list_sheets(buf)] == ["Dữ liệu"]
    assert buf.tell() == 0


def test_list_sheets_fails_loud_on_unreadable_workbook():
    with pytest.raises(ValueError):
        list_sheets(b"not a workbook")


@pytest.mark.parametrize("name, expected", [
    ("a.xlsx", True), ("A.XLS", True), ("b.ods", True), ("c.csv", False), (None, False),
])
def test_is_workbook_name(name, expected):
    assert is_workbook_name(name) is expected


# ── R-2 binding user-named sheets ─────────────────────────────────────────────


def test_find_sheet_exact_then_loose_match():
    pool = _sheets("Danh bạ", "Tăng ca Tháng 8", "Biểu mẫu")
    assert find_sheet("Danh bạ", pool) == ("Danh bạ", ())
    assert find_sheet("  danh ba ", pool) == ("Danh bạ", ())
    assert find_sheet("TĂNG CA  tháng 8", pool) == ("Tăng ca Tháng 8", ())


def test_find_sheet_never_guesses_on_missing_or_ambiguous():
    pool = _sheets("Tổng hợp", "Tong hop", "Chi tiết")
    assert find_sheet("Báo cáo", pool) == (None, ())
    assert find_sheet("tong hop", pool) == (None, ("Tổng hợp", "Tong hop"))
    assert find_sheet("", pool) == (None, ())


def test_find_sheet_binds_hidden_sheet_when_named():
    pool = _sheets("Dữ liệu", "Tham số", hidden=("Tham số",))
    assert find_sheet("Tham số", pool) == ("Tham số", ())


# ── R-7 period pattern ────────────────────────────────────────────────────────


def test_suggest_pattern_replaces_digit_runs_only_when_present():
    assert suggest_sheet_pattern("Tăng ca Tháng 8") == "Tăng ca Tháng *"
    assert suggest_sheet_pattern("BC 08-2026") == "BC *-*"
    assert suggest_sheet_pattern("Danh bạ") is None


def test_pattern_wildcard_is_one_digit_run():
    pool = _sheets("Tăng ca Tháng 9", "Tăng ca Tháng 9 (nháp)", "Tăng ca Tháng X")
    assert match_sheet_pattern("Tăng ca Tháng *", pool) == ["Tăng ca Tháng 9"]
    assert match_sheet_pattern("Không có wildcard", pool) == []


# ── R-6 run-time resolution ───────────────────────────────────────────────────


def test_resolve_prefers_exact_then_pattern_then_loose():
    pool = _sheets("Danh bạ", "Tăng ca Tháng 9")
    assert resolve_configured_sheet(pool, sheet="Danh bạ") == "Danh bạ"
    assert resolve_configured_sheet(pool, sheet="Tăng ca Tháng 8", pattern="Tăng ca Tháng *") \
        == "Tăng ca Tháng 9"
    assert resolve_configured_sheet(pool, sheet="danh ba") == "Danh bạ"
    assert resolve_configured_sheet(pool) is None


@pytest.mark.parametrize("kwargs", [
    {"sheet": "Tăng ca Tháng 8"},
    {"sheet": "Tăng ca Tháng 8", "pattern": "Chấm công *"},
])
def test_resolve_fails_loud_listing_available_sheets(kwargs):
    pool = _sheets("Danh bạ", "Tăng ca Tháng 9")
    with pytest.raises(SheetNotFoundError) as exc:
        resolve_configured_sheet(pool, **kwargs)
    assert exc.value.available == ("Danh bạ", "Tăng ca Tháng 9")
    assert "Danh bạ, Tăng ca Tháng 9" in str(exc.value)


def test_resolve_pattern_matching_two_sheets_fails_loud():
    pool = _sheets("Tăng ca Tháng 8", "Tăng ca Tháng 9")
    with pytest.raises(SheetNotFoundError, match="2 sheet"):
        resolve_configured_sheet(pool, pattern="Tăng ca Tháng *")


# ── T-2 reader reads the requested sheet ──────────────────────────────────────


def test_read_excel_robust_reads_each_named_sheet_with_its_own_header():
    content = overtime_workbook()
    directory = read_excel_robust(content, dtype=str, sheet_name="Danh bạ")
    overtime = read_excel_robust(content, dtype=str, sheet_name="Tăng ca Tháng 8")
    template = read_excel_robust(content, dtype=str, sheet_name="Biểu mẫu")
    assert list(directory.columns) == DIRECTORY_HEADER and len(directory) == 3
    assert list(overtime.columns) == OVERTIME_HEADER and len(overtime) == 4
    assert list(template.columns) == TEMPLATE_HEADER


def test_read_excel_robust_default_still_reads_first_sheet():
    content = overtime_workbook()
    assert list(read_excel_robust(content, dtype=str).columns) == DIRECTORY_HEADER


def test_read_excel_robust_unknown_sheet_raises_value_error():
    with pytest.raises(ValueError):
        read_excel_robust(overtime_workbook(), dtype=str, sheet_name="Không tồn tại")
