"""issue #3399 — the Excel file of the platform summary (``insights_export_platform``): a pure
rendering test, no PostgreSQL, no HTTP. A hand-built summary goes in, the workbook is read back.

Red when reverted:
  * a sheet missing, renamed or out of order                          → test_four_sheets_*
  * a number counted again / read from the wrong key                  → test_kpi_numbers_*
  * "no data" written as 0 instead of an empty cell                   → test_kpi_numbers_*
  * a process / department / tenant name that starts a formula        → test_names_cannot_*
  * an empty top list drawn as a bare table instead of one note       → test_an_empty_top_*
  * a department's tenants or a process's department / tenant not
    looked up from the summary                                        → test_*_lookup_*
"""
from __future__ import annotations

from io import BytesIO
from typing import Any

import pytest

pytest.importorskip("openpyxl")

from openpyxl import load_workbook  # noqa: E402

from services.runtime import insights_export_platform as xp  # noqa: E402
from services.runtime.report_delivery.cell_safety import safe_text  # noqa: E402

FORMULA = "=cmd|' /C calc'!A0"
TOP = {"id": "wf_1", "name": "Đối soát", "department": "ams", "tenant": "fptshop", "runs": 9,
       "full_auto": 6, "human": 2, "failed": 1, "machine_p50_s": 12.5, "wait_p50_s": None}


def _summary(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "period": {"from": "2026-12-11", "to": "2026-12-17"},
        "previous": {"from": "2026-12-04", "to": "2026-12-10"},
        "window": "7", "tenant": None, "hourly": False,
        "tenants": [{"id": "fptshop", "name": "FPT Shop"},
                    {"id": "long_chau", "name": "Long Châu"}],
        "as_of": "2026-12-17T05:00:00+00:00",
        "kpis": {
            "workers_active": {"current": 4, "previous": 3, "total": 7},
            "workflows": {"published": 11, "ran": 8, "previous_ran": 6},
            "runs": {"current": 12, "previous": 10, "series": []},
            "full_auto_rate": {"current": 0.5, "previous": None, "series": []},
            "error_rate": {"current": 0.0833, "previous": 0.1, "series": []},
            "duration_p50_s": {"current": 42.5, "previous": None, "machine": 30.0, "wait": None,
                               "series": []}},
        "outcomes": {"full_auto": 6, "human": 3, "failed": 1, "running": 2},
        "departments": [
            {"id": "ams", "name": "AMS", "tenants": ["fptshop", "long_chau"], "workers": 2,
             "workflows": 5, "runs": 12, "full_auto": 6, "human": 3, "failed": 1, "p50_s": 42.5},
            {"id": "unassigned", "name": "Chưa gắn phòng", "tenants": [], "workers": 0,
             "workflows": 0, "runs": 0, "full_auto": 0, "human": 0, "failed": 0, "p50_s": None}],
        "top_workflows_auto": [TOP], "top_workflows_manual": []}
    base.update(over)
    return base


def _read(summary: dict[str, Any]):
    body, counts = xp.platform_workbook(summary)
    return load_workbook(BytesIO(body)), counts


def _row(ws: Any, label: str) -> list[Any]:
    """The values of the first row whose column A is ``label``."""
    for cells in ws.iter_rows(values_only=True):
        if cells[0] == label:
            return list(cells)
    raise AssertionError(f"no row {label!r} in {ws.title!r}")


def _texts(ws: Any) -> list[str]:
    return [str(c) for cells in ws.iter_rows(values_only=True) for c in cells if c is not None]


def test_four_sheets_in_order_with_row_counts():
    wb, counts = _read(_summary())
    assert wb.sheetnames == ["Chỉ số chính", "Theo phòng ban", "Top quy trình tự động",
                             "Top quy trình kích hoạt"]
    assert all(len(name) <= 31 for name in wb.sheetnames)
    assert counts == {"Chỉ số chính": 14, "Theo phòng ban": 2, "Top quy trình tự động": 1,
                      "Top quy trình kích hoạt": 0}
    for ws in wb.worksheets:                                # a header block on every sheet
        assert _row(ws, "Kỳ này")[1] == "11/12/2026 – 17/12/2026"
        assert _row(ws, "Kỳ trước")[1] == "04/12/2026 – 10/12/2026"
        assert _row(ws, "Pháp nhân")[1] == "Tất cả"
        assert _row(ws, "Xuất lúc")[1].strftime("%d/%m/%Y %H:%M") == "17/12/2026 12:00"


def test_the_effective_tenant_is_named_in_the_header():
    wb, _ = _read(_summary(tenant="fptshop"))
    assert _row(wb["Chỉ số chính"], "Pháp nhân")[1] == "FPT Shop"


def test_kpi_numbers_come_from_the_summary_and_no_data_is_empty():
    ws = _read(_summary())[0]["Chỉ số chính"]
    assert _row(ws, "Nhân viên số có chạy trong kỳ")[1:3] == [4, 3]
    assert _row(ws, "Nhân viên số đã tạo (đang hoạt động)")[1:3] == [7, None]
    assert _row(ws, "Quy trình đã phát hành")[1:3] == [11, None]
    assert _row(ws, "Quy trình có chạy")[1:3] == [8, 6]
    assert _row(ws, "Lượt chạy")[1:3] == [12, 10]
    assert _row(ws, "Tỉ lệ trọn luồng")[1:3] == [0.5, None]       # no previous run ≠ 0 %
    assert _row(ws, "Tỉ lệ lỗi")[1:3] == [0.0833, 0.1]
    assert _row(ws, "Thời gian xử lý p50 (giây)")[1:3] == [42.5, None]
    assert _row(ws, "   Trong đó máy chạy p50 (giây)")[1:3] == [30.0, None]
    assert _row(ws, "   Trong đó chờ duyệt p50 (giây)")[1:3] == [None, None]
    assert _row(ws, "Trọn luồng")[1:3] == [6, 0.5]
    assert _row(ws, "Có người duyệt")[1:3] == [3, 0.25]
    assert _row(ws, "Lỗi")[1] == 1 and _row(ws, "Đang chạy / chờ người")[1] == 2


def test_a_period_without_runs_has_empty_shares_not_zero():
    summary = _summary(outcomes={"full_auto": 0, "human": 0, "failed": 0, "running": 0})
    summary["kpis"]["runs"] = {"current": 0, "previous": 0, "series": []}
    ws = _read(summary)[0]["Chỉ số chính"]
    assert _row(ws, "Trọn luồng")[1:3] == [0, None]


def test_department_and_tenant_lookup_in_the_tables():
    wb, _ = _read(_summary())
    ams = _row(wb["Theo phòng ban"], "AMS")
    assert ams[1:9] == ["fptshop, long_chau", 2, 5, 12, 6, 3, 1, 42.5]
    assert _row(wb["Theo phòng ban"], "Chưa gắn phòng")[1:9] == [None, 0, 0, 0, 0, 0, 0, None]
    top = _row(wb["Top quy trình tự động"], 1)
    assert top[1:10] == ["Đối soát", "AMS", "FPT Shop", 9, 6, 2, 1, 12.5, None]


def test_a_department_or_tenant_missing_from_the_lists_shows_its_id():
    top = {**TOP, "department": "gone", "tenant": "other"}
    ws = _read(_summary(top_workflows_auto=[top]))[0]["Top quy trình tự động"]
    assert _row(ws, 1)[2:4] == ["gone", "other"]
    ws = _read(_summary(top_workflows_auto=[{**TOP, "tenant": None}]))[0]["Top quy trình tự động"]
    assert _row(ws, 1)[3] is None


def test_names_cannot_start_a_formula():
    top = {**TOP, "name": FORMULA, "department": "x", "tenant": "t"}
    summary = _summary(
        tenant="t", tenants=[{"id": "t", "name": "@tenant"}],
        departments=[{**_summary()["departments"][0], "id": "x", "name": "+dept"}],
        top_workflows_auto=[top], top_workflows_manual=[top])
    wb, _ = _read(summary)
    for name in ("Top quy trình tự động", "Top quy trình kích hoạt"):
        row = _row(wb[name], 1)
        assert row[1] == safe_text(FORMULA) and row[1].startswith("'")
        assert row[2] == safe_text("+dept") and row[3] == safe_text("@tenant")
    assert _row(wb["Theo phòng ban"], safe_text("+dept"))[0].startswith("'")
    assert _row(wb["Chỉ số chính"], "Pháp nhân")[1] == safe_text("@tenant")
    for ws in wb.worksheets:                    # no cell of the file is a formula
        assert not any(c.data_type == "f" for cells in ws.iter_rows() for c in cells)


def test_an_empty_top_list_is_one_note_not_an_empty_table():
    wb, _ = _read(_summary())
    ws = wb["Top quy trình kích hoạt"]
    assert xp.NO_RUNS in _texts(ws)
    assert "Quy trình" not in _texts(ws)                         # no heading row
    assert xp.NO_RUNS not in _texts(wb["Top quy trình tự động"])
