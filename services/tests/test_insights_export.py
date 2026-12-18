"""insights-ticket-dashboard T-4, T-9 — the ``xlsx`` renderer (``runtime.insights_export``), offline.

Pure: rows in, workbook out, read back with openpyxl. The whole-screen file is ONE sheet of
numbers (no raw row); a one-list file is a header block + the table of that list.

Red when reverted:
  * a raw ticket / reminder / approval row in the overview              → test_overview_has_no_*
  * the dates of the period missing from either file                    → test_the_period_dates_*
  * a summary number missing from, or recounted in, the overview        → test_every_summary_number_*
  * a difference / % change / share not derived from those numbers      → test_derived_values_*
  * a null block not "Chưa cấu hình"; a null reminder point 0 / no gap  → test_a_block_not_*, test_a_reminder_*
  * a chart over a cell with content                                    → test_the_charts_*
  * a timestamp not a real Excel datetime                               → test_a_timestamp_*
  * no frozen heading / filter / widths / print setup                   → test_the_list_*_is_formatted
  * a text cell not through ``cell_safety.safe_text`` (a live formula)  → test_a_formula_*
  * the Jira link on the wrong row (header offset)                      → test_the_code_links_*
  * a file name without the exported period's dates                     → test_the_file_name_*
  * a sheet cut / not refused over the cap                              → test_over_the_cap_*
  * a list row count ≠ the rows given                                   → test_one_row_per_*
  * a chart title over the plot / black grid / one colour per point     → test_the_charts_are_styled_*
  * line chart: a colour per segment, rotated / crowded labels, no
    visible isolated point                                              → test_the_line_chart_*
  * a status bar not in its tone's colour                               → test_the_bars_*
  * a one-line row drawn double height / a wrapped row cut              → test_row_heights_*
  * a request type repeating its code                                   → test_a_request_type_*
  * a reminder list with a "d – d" date or a "Ngày / giờ" column        → test_a_reminder_list_*
  * "Kỳ này: …" in one cell; wide "Ca làm", narrow "Tiêu đề"            → test_the_list_header_*
  * no "Trang x / y" footer / default margins                           → test_both_files_have_*
  * a table narrower than its section band                              → test_every_table_*
  * the column "Trạng thái" not renamed "Kết quả"; a Jira / Monitor /
    created / reason / worker-time column missing or wrong                → test_ticket_list_*
  * a link cell not blue + underlined; a non-http link made clickable    → test_link_style_*
  * a block of §Design 9 missing from, or recounted in, the overview     → test_overview_new_blocks_*
"""
from __future__ import annotations

import io
import math
import re
import time
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string

from services.runtime import insights_export as ix
from services.runtime import insights_export_labels as lb
from services.runtime import insights_export_overview as ov
from services.runtime import insights_export_style as sx
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_enrich as en
from services.runtime.domain_packs.schema import parse
from services.runtime.report_delivery import tabular_export as tabular

NOW = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)   # 12:00 Asia/Ho_Chi_Minh
CUR, PREV = "11/12/2026 – 17/12/2026", "04/12/2026 – 10/12/2026"
HEAD = lb.LIST_HEADER_ROW
DEPT = it.Department("dept_x", "Phòng X", parse({
    "slug": "dept_x", "name": "Pack X", "department": {"slug": "dept_x", "name": "Phòng X"},
    "insights": {
        "intake": {"workflow": "wf_in", "ticket_step": "s_read", "title_field": "summary",
                   "type_path": ["s_type", "rows"], "type_field": "use_case"},
        "conclude": {"workflow": "wf_done"},
        "reminder": {"workflow": "wf_rm", "items_path": ["s_scan", "stale"], "key_field": "key",
                     "title_field": "summary", "write_step": "s_write"},
        "transitions": {"write_skill": "w_move", "list_skill": "w_list"}}}).insights)
UNCONFIGURED = it.Department("dept_y", "Phòng Y", None)
READ_AT = "2026-12-17T05:00:00+00:00"


def _row(key, state="auto_done", *, rt=None, **extra) -> dict:
    return {"ticket_key": key, "title": f"Tiêu đề {key}", "ticket_url": f"https://jira.test/{key}",
            "project": it.project_of(key), "request_type": rt, "state": state,
            "at": "2026-12-16T01:30:00+00:00", "run_id": "r1", "approval_id": None,
            "workflow_name": "w", "step": None, "decided_by": None, "reason_code": None,
            "tenant_id": "fptshop", **extra}


def _moved(*arrivals, total, last, wait=0.0) -> dict:
    return {"moved_by_worker": True, "total_seconds": total, "last_status": last,
            "waiting_seconds": wait,
            "moves": [{"status": s, "at": READ_AT, "seconds": sec} for s, sec in arrivals]}


def _book(content: bytes):
    return load_workbook(io.BytesIO(content))


def _seconds(value) -> float:
    """A duration cell as seconds (openpyxl reads a ``[h]:mm`` cell back as a ``timedelta``)."""
    return value.total_seconds() if isinstance(value, timedelta) else value * 86400


def _span(period: str = "current", window: str = "7") -> it.Period:
    return it.periods(window, NOW)[it.PERIODS.index(period)]


def _list(metric, rows, value="all", period="current", *, window="7", **kw):
    return ix.list_workbook(metric, value, period, rows, department="Phòng X",
                            span=_span(period, window), now=NOW, **kw)


def _snapshot(dept=DEPT, *, scanned=("2026-12-15", "2026-12-16")) -> it.Snapshot:
    cur, prev = it.periods("7", NOW)
    tickets = {
        "current": [
            _row("FADS-1", rt="UC1", monitor="Mon A", jira_status="Done", jira_read_at=READ_AT,
                 **_moved(("Confirm", 60.0), ("Testing", 600.0), total=600.0, last="Testing",
                          wait=120.0)),
            _row("FADS-2", "system_error", rt="UC1", monitor="Mon A", jira_status="Open",
                 jira_read_at=READ_AT, **_moved(("Confirm", 30.0), total=30.0, last="Confirm")),
            _row("TADS-3", "needs_review", rt="UC2", monitor="Mon B", jira_status="Open",
                 jira_read_at=READ_AT),
            _row("TADS-4", "running", jira_error="timeout", jira_read_at=READ_AT),
            _row("VADS-5", "unconcluded", reason="no_handoff", jira_status="Done",
                 jira_read_at=READ_AT)],
        "previous": [_row("FADS-10", "unconcluded", rt="UC1", reason="other"), _row("TADS-11"),
                     _row("TADS-12"), _row("ZADS-1")]}
    reminders = it.Reminders(
        [_row("FADS-1", "succeeded", bucket="2026-12-16"),
         _row("TADS-3", "succeeded", bucket="2026-12-16"),
         _row("FADS-2", "failed", bucket="2026-12-16")],
        frozenset(scanned), "2026-12-16T01:00:00+00:00")
    approvals = {"current": [_row("FADS-1", "approved", kind="auto"),
                             _row("FADS-2", "approved", kind="auto"),
                             _row("TADS-3", "rejected", kind="human")],
                 "previous": [_row("FADS-10", "approved", kind="human")]}
    if dept.config is None:
        return it.Snapshot(dept, "7", NOW, cur, prev, None, None, approvals)
    return it.Snapshot(dept, "7", NOW, cur, prev, tickets, reminders, approvals,
                       ("UC1 Cấp quyền",))


def _overview(snap: it.Snapshot | None = None):
    snap = snap or _snapshot()
    summary = it.summary_of(snap)
    body, counts = ix.screen_workbook(snap, summary)
    return _book(body), summary, counts


def _by_label(ws) -> dict[str, tuple]:
    """``{text of column A: the cells of its row}`` (the last row wins for a repeated text)."""
    return {str(row[0].value): row for row in ws.iter_rows() if isinstance(row[0].value, str)}


def _values(ws) -> list:
    return [c.value for row in ws.iter_rows() for c in row if c.value is not None]


# ── the whole-screen file: numbers only ──────────────────────────────────────

def test_overview_has_no_raw_data_sheets_and_no_raw_rows():
    wb, _, counts = _overview()
    assert wb.sheetnames == [ix.OVERVIEW_SHEET] and list(counts) == [ix.OVERVIEW_SHEET]
    text = " ".join(str(v) for v in _values(wb.active))
    for needle in ("FADS-1", "TADS-3", "Tiêu đề FADS", "jira.test"):
        assert needle not in text, needle
    assert not any(c.hyperlink for row in wb.active.iter_rows() for c in row)


def test_the_period_dates_are_in_both_files():
    wb, _, _ = _overview()
    cells = {str(v) for v in _values(wb.active)}
    assert any(CUR in c for c in cells) and any(PREV in c for c in cells)
    for metric, value in (("status", "all"), ("approval", "all")):
        listing = _book(_list(metric, [_row("FADS-1", kind="auto")], value)[0]).active
        assert listing.cell(row=3, column=1).value == "Kỳ này"
        assert listing.cell(row=3, column=2).value == CUR
    prior = _book(_list("status", [_row("FADS-1")], "all", "previous")[0]).active
    assert prior.cell(row=3, column=1).value == "Kỳ trước"
    assert prior.cell(row=3, column=2).value == PREV


def test_every_summary_number_is_in_the_overview_beside_its_label():
    wb, summary, _ = _overview()
    rows = _by_label(wb.active)

    def at(label, *cols):
        return [rows[label][c].value for c in cols]

    assert at("Ticket tiếp nhận", 1) == [summary["status"]["total"]]
    for group in summary["status"]["groups"]:
        assert at(lb.STATUS_LABELS[group["id"]], 1) == [group["count"]]
    for project in summary["projects"]:
        assert at(project["key"], 1, 2) == [project["count"], project["previous"]]
    for entry in summary["request_types"]["top"]:
        label = lb.type_label(entry["code"], entry["name"])
        assert at(label, 1, 2) == [entry["count"], entry["previous"]]
    types = summary["request_types"]
    assert at("Đã phân loại", 1) == [types["classified"]]
    assert at("Chưa phân loại", 1) == [types["unclassified"]]
    appr = summary["approvals"]
    assert at("Phiếu tự duyệt", 1, 3) == [appr["auto"], appr["previous"]["auto"]]
    assert at("Phiếu người duyệt", 1, 3) == [appr["human"], appr["previous"]["human"]]
    for point in summary["reminders"]["points"]:
        if point["tickets"] is not None:
            assert at(lb.bucket_text(point["at"]), 1, 2) == [point["tickets"], point["failed"]]


def test_derived_values_come_from_the_summary_numbers():
    wb, summary, _ = _overview()
    rows = _by_label(wb.active)
    total = summary["status"]["total"]
    for group in summary["status"]["groups"]:
        assert rows[lb.STATUS_LABELS[group["id"]]][2].value == pytest.approx(
            group["count"] / total)
    new, gone, same = rows["VADS"], rows["ZADS"], rows["TADS"]
    assert (new[1].value, new[2].value, new[3].value, new[4].value) == (1, 0, 1, "mới")
    assert (gone[3].value, gone[4].value) == (-1, -1.0)
    assert same[3].value == same[1].value - same[2].value
    assert same[4].value == pytest.approx((same[1].value - same[2].value) / same[2].value)
    assert rows["Phiếu tự duyệt"][2].value == pytest.approx(2 / 3)
    assert rows["UC1 Cấp quyền"][0].value == "UC1 Cấp quyền"   # the name already holds the code
    assert ov.pct_change(0, 0) == 0.0 and ov.pct_change(3, 0) == "mới"
    assert ov.share(1, 0) is None


def test_a_block_not_configured_says_so_and_the_screen_still_has_approvals():
    wb, summary, _ = _overview(_snapshot(UNCONFIGURED))
    ws = wb.active
    assert [summary[k] for k in ("status", "projects", "request_types", "reminders")] == [None] * 4
    assert sum(1 for v in _values(ws) if v == ov.NOT_CONFIGURED) == 8   # 4 old + Monitor, Jira,
    assert _by_label(ws)["Phiếu tự duyệt"][1].value == 2               # worker time, reasons
    assert not ws._charts    # nothing to draw ⇒ no chart over empty cells


def test_a_reminder_point_with_no_scan_is_text_never_zero_and_a_gap_on_the_chart():
    wb, summary, _ = _overview()
    rows = _by_label(wb.active)
    assert [c.value for c in rows["14/12/2026"][1:4]] == [None, None, ov.NO_SCAN]
    assert rows["15/12/2026"][1].value == 0 and rows["15/12/2026"][3].value is None  # a real zero
    assert rows["16/12/2026"][1].value == 2 and rows["16/12/2026"][3].value is None
    assert [p["tickets"] for p in summary["reminders"]["points"]][:5] == [None] * 4 + [0]
    ws = _fresh_overview_sheet()
    line = next(c for c in ws._charts if isinstance(c, ov.LineChart))
    assert line.display_blanks == "gap"
    assert "$B$" in line.series[0].val.numRef.f      # the chart reads the blank-capable column


def _fresh_overview_sheet():
    """The overview sheet before it is saved (charts still objects)."""
    from openpyxl import Workbook

    snap = _snapshot()
    ws = Workbook().active
    sx.register(ws.parent)
    ov.write_overview(ws, snap, it.summary_of(snap))
    return ws


def test_the_charts_sit_right_of_the_tables_and_never_over_each_other():
    ws = _fresh_overview_sheet()
    kinds = sorted(type(c).__name__ for c in ws._charts)
    assert kinds == ["BarChart", "LineChart"]
    widest = max(c.column for row in ws.iter_rows() for c in row if c.value is not None)
    anchors = []
    for chart in ws._charts:
        letters, row = coordinate_from_string(chart.anchor)
        assert column_index_from_string(letters) > widest, chart.anchor
        anchors.append(row)
    assert abs(anchors[0] - anchors[1]) >= ov.CHART_ROWS


def test_the_overview_is_formatted_and_print_ready():
    wb, _, _ = _overview()
    ws = wb.active
    assert ws.sheet_view.showGridLines is False and ws.freeze_panes == "A2"
    assert ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1
    assert ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert ws.column_dimensions["A"].width == ov.WIDTHS[0]
    header = _by_label(ws)["Trạng thái"][0]
    assert header.font.b and header.font.color.rgb.endswith("FFFFFF")
    assert header.fill.fgColor.rgb.endswith("1F3A5F")
    assert _by_label(ws)["Phòng"][1].value == "Phòng X"
    assert _by_label(ws)["Xuất lúc"][1].value == datetime(2026, 12, 17, 12, 0)
    assert _by_label(ws)["Ticket tiếp nhận"][1].number_format == "#,##0"


def test_a_formula_in_a_label_stays_text_in_the_overview():
    snap = _snapshot()
    snap.tickets["current"].append(_row("=CMD-1"))
    wb, _, _ = _overview(snap)
    assert "'=CMD" in _by_label(wb.active)
    assert not [v for v in _values(wb.active) if isinstance(v, str) and v.startswith("=")]


def test_the_overview_no_longer_raises_for_the_row_count(monkeypatch):
    monkeypatch.setattr(ix, "MAX_ROWS", 1)
    assert ix.screen_workbook(_snapshot(), it.summary_of(_snapshot()))[1][ix.OVERVIEW_SHEET] > 1


# ── a one-list file ──────────────────────────────────────────────────────────

def test_the_list_header_block_and_table_start_where_the_constant_says():
    ws = _book(_list("project", [_row("FADS-1"), _row("FADS-2")], "FADS")[0]).active
    assert ws.title == ix.TICKET_SHEET
    assert ws.cell(row=1, column=1).value == "Ticket dự án FADS"
    labels = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value for r in range(2, 7)}
    assert labels["Phòng"] == "Phòng X" and labels["Tổng số dòng"] == 2
    assert labels["Kỳ này"] == CUR    # the label cell names the period, the value only the dates
    assert "mã bắt đầu bằng FADS-" in labels["Cách tính"]
    assert labels["Xuất lúc"] == datetime(2026, 12, 17, 12, 0)
    assert [ws.cell(row=7, column=c).value for c in (1, 2)] == [None, None]
    heads = [ws.cell(row=HEAD, column=c).value for c in (1, 2, 3)]
    assert heads == ["Mã ticket", "Tiêu đề", "Dự án"]
    assert "Kỳ" not in [c.value for c in ws[HEAD]]


def test_a_timestamp_is_a_real_excel_datetime_in_vietnam_time():
    ws = _book(_list("status", [_row("FADS-1")])[0]).active
    stamp = ws.cell(row=HEAD + 1, column=_col(ws, "Lần đầu thấy"))
    assert isinstance(stamp.value, datetime) and stamp.value == datetime(2026, 12, 16, 8, 30)
    assert stamp.number_format == "dd/mm/yyyy hh:mm"


def _col(ws, header: str) -> int:
    """The column (1-based) of the heading ``header`` of a one-list file."""
    return [c.value for c in ws[HEAD]].index(header) + 1


def test_the_list_is_formatted_frozen_filtered_and_print_ready():
    rows = [_row("FADS-1", "auto_done"), _row("FADS-2", "system_error"),
            _row("FADS-3", "needs_review"), _row("FADS-4", "running")]
    ws = _book(_list("status", rows)[0]).active
    assert ws.freeze_panes == f"A{HEAD + 1}"
    last = ws.cell(row=HEAD, column=len(lb.TICKET_COLUMNS)).column_letter
    assert ws.auto_filter.ref == f"A{HEAD}:{last}{HEAD + 4}"
    assert ws.sheet_view.showGridLines is False
    assert ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1
    assert ws.page_setup.fitToHeight == 0 and ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert str(HEAD) in str(ws.print_title_rows)
    result = ws.cell(row=HEAD, column=_col(ws, "Kết quả")).column_letter
    assert [ws.column_dimensions[c].width for c in ("A", "B", result)] == [
        16, lb.TITLE_WIDTH, 24]
    head = ws.cell(row=HEAD, column=1)
    assert head.font.b and head.font.color.rgb.endswith("FFFFFF")
    assert head.fill.fgColor.rgb.endswith("1F3A5F") and head.border.left.style == "thin"
    assert ws.cell(row=HEAD + 1, column=2).alignment.wrap_text
    tones = [ws.cell(row=HEAD + i, column=_col(ws, "Kết quả")).fill.fgColor.rgb[-6:]
             for i in range(1, 5)]
    assert tones == ["DCF3EC", "FBE0E1", "FCEFD2", "E8EAEE"]   # ok / error / warn / neutral


def test_a_formula_in_a_title_stays_text():
    ws = _book(_list("status", [_row("FADS-1", title="=HYPERLINK(\"x\")")])[0]).active
    assert ws.cell(row=HEAD + 1, column=2).value == "'=HYPERLINK(\"x\")"


def test_a_formula_in_the_department_name_stays_text():
    body, _ = ix.list_workbook("status", "all", "current", [], department="=1+1",
                               span=_span(), now=NOW)
    assert _book(body).active.cell(row=2, column=2).value == "'=1+1"


def test_the_code_links_to_jira_on_the_right_row_only():
    rows = [_row("FADS-1"), _row("FADS-2", ticket_url="javascript:alert(1)"), _row("FADS-3")]
    ws = _book(_list("status", rows)[0]).active
    assert ws.cell(row=HEAD + 1, column=1).value == "FADS-1"
    assert ws.cell(row=HEAD + 1, column=1).hyperlink.target == "https://jira.test/FADS-1"
    assert ws.cell(row=HEAD + 2, column=1).hyperlink is None
    assert ws.cell(row=HEAD + 3, column=1).hyperlink.target == "https://jira.test/FADS-3"
    assert ws.cell(row=HEAD + 1, column=1).font.u == "single"
    assert ws.cell(row=HEAD + 2, column=1).font.u is None
    assert not [r for r in range(1, HEAD + 1) if ws.cell(row=r, column=1).hyperlink]


@pytest.mark.parametrize("metric,value,sheet", [
    ("status", "all", ix.TICKET_SHEET), ("project", "FADS", ix.TICKET_SHEET),
    ("request_type", "UC1", ix.TICKET_SHEET), ("reminder", "2026-12-16", ix.REMINDER_SHEET),
    ("approval", "all", ix.APPROVAL_SHEET)])
def test_one_row_per_row_given(metric, value, sheet):
    rows = [_row(f"FADS-{i}", bucket="2026-12-16", kind="auto") for i in range(7)]
    body, counts = _list(metric, rows, value, "previous" if metric != "reminder" else "current")
    ws = _book(body)[sheet]
    assert counts == {sheet: 7} and ws.max_row - HEAD == 7
    assert ws.cell(row=lb.LIST_TOTAL_ROW, column=2).value == 7
    assert "Kỳ" not in [c.value for c in ws[HEAD]]


def test_no_rows_keeps_the_heading_and_a_visible_note_outside_the_counted_data():
    ws = _book(_list("status", [])[0]).active
    assert ws.max_row == HEAD and ws.cell(row=HEAD, column=1).value == "Mã ticket"
    assert ws.cell(row=lb.LIST_TOTAL_ROW, column=2).value == 0
    assert ws.cell(row=lb.LIST_TOTAL_ROW, column=3).value == "Không có dòng nào"


def test_a_reminder_list_covers_that_day_or_that_hour():
    day = lb.list_span("reminder", "2026-12-16|failed", "current", _span())
    assert (day.first, day.last, day.text) == (date(2026, 12, 16), date(2026, 12, 16),
                                               "16/12/2026")   # ONE date, not "d – d"
    hour = lb.list_span("reminder", "2026-12-17T09:00", "current", _span(window="today"))
    assert hour.first == hour.last == date(2026, 12, 17)
    assert hour.text == "17/12/2026 09:00 – 17/12/2026 09:59" and hour.point == "17/12/2026 09:00"
    ws = _book(_list("reminder", [_row("FADS-1", "failed", bucket="2026-12-16")],
                     "2026-12-16|failed")[0]).active
    assert ws.cell(row=1, column=1).value == "Lần ghi nhắc lỗi 16/12/2026"
    assert ws.cell(row=3, column=1).value == "Mốc nhắc"
    assert ws.cell(row=3, column=2).value == "16/12/2026"
    heads = [c.value for c in ws[HEAD]]
    assert heads == ["Giờ nhắc", "Mã ticket", "Tiêu đề", "Kết quả", "Mã lỗi", "Ca làm"]
    assert "Ngày / giờ" not in heads            # "Giờ nhắc" and the header already say it
    assert ws.cell(row=HEAD + 1, column=1).value == datetime(2026, 12, 16, 8, 30)


def test_a_request_type_shows_its_code_once():
    assert lb.type_label("INC-09.1", "INC-09.1 Huỷ hợp đồng") == "INC-09.1 Huỷ hợp đồng"
    assert lb.type_label("inc-09.1", "INC-09.1 Huỷ hợp đồng") == "INC-09.1 Huỷ hợp đồng"
    assert lb.type_label("INC-09.1", "Huỷ hợp đồng") == "INC-09.1 - Huỷ hợp đồng"
    assert lb.type_label("INC-09.1", None) == "INC-09.1" == lb.type_label("INC-09.1", "  ")


def test_today_marks_the_day_as_not_finished():
    ws = _book(_list("status", [_row("FADS-1")], window="today")[0]).active
    assert ws.cell(row=3, column=1).value == "Kỳ này"
    assert ws.cell(row=3, column=2).value == "17/12/2026 (ngày chưa hết)"


def test_the_list_header_gives_the_title_room_and_the_run_id_little():
    for columns in (lb.TICKET_COLUMNS, lb.REMINDER_COLUMNS, lb.APPROVAL_COLUMNS):
        width = {col.header: col.width for col in columns}
        title = width.get("Tiêu đề") or width["Tiêu đề ticket"]
        assert title >= 60 and width["Ca làm"] <= 26 and width["Ca làm"] < title
        assert {col.header: col.kind for col in columns}["Ca làm"] == "wrap"   # narrow ⇒ wraps


def test_the_list_titles_mirror_the_drawer():
    assert lb.list_title_how("status", "running", "")[0] == "Ticket: Đang chạy / chờ người"
    assert lb.list_title_how("status", "all", "")[0] == "Ticket tiếp nhận"
    assert lb.list_title_how("request_type", it.UNCLASSIFIED, "")[0] == "Ticket chưa phân loại"
    assert lb.list_title_how("request_type", "UC1", "")[0] == "Ticket loại UC1"
    assert lb.list_title_how("approval", "auto", "")[0] == "Phiếu tự duyệt"
    assert lb.list_title_how("approval", "human", "")[0] == "Phiếu người duyệt"
    assert lb.list_title_how("approval", "all", "")[0] == "Phiếu đã quyết"


def test_the_file_name_carries_the_exported_dates_in_kebab_ascii():
    first, last = date(2026, 12, 11), date(2026, 12, 17)
    name = lb.filename("overview", "ams", first, last)
    assert name == "ams-overview-20261211-20261217.xlsx"
    assert lb.filename("request_type", "Dept_X", first, last) == (
        "dept-x-request-type-20261211-20261217.xlsx")
    assert lb.kebab("Phòng Đào Tạo / HR") == "phong-dao-tao-hr" and lb.kebab("!!!") == "x"


def test_over_the_cap_is_refused_with_the_row_count(monkeypatch):
    monkeypatch.setattr(ix, "MAX_ROWS", 3)
    with pytest.raises(ix.ExportTooLarge) as err:
        _list("status", [_row(f"K-{i}") for i in range(4)])
    assert (err.value.sheet, err.value.rows) == (ix.TICKET_SHEET, 4)
    _list("status", [_row(f"K-{i}") for i in range(3)])  # at the cap: ok


def test_twenty_thousand_rows_stay_fast():
    rows = [_row(f"FADS-{i}", "auto_done") for i in range(ix.MAX_ROWS)]
    started = time.perf_counter()
    body, counts = _list("status", rows)
    assert counts == {ix.TICKET_SHEET: ix.MAX_ROWS}
    assert time.perf_counter() - started < 60   # shared named styles, no per-cell style objects
    assert _book(body).active.max_row == HEAD + ix.MAX_ROWS


def test_every_status_group_has_a_label_and_a_rule():
    assert set(ix.STATUS_LABELS) == set(it.STATUS_IDS) == set(ix.STATUS_HOW)


# ── look: charts, row heights, bands, print ──────────────────────────────────

def _chart_xml(snap: it.Snapshot | None = None) -> dict[str, str]:
    """``{"bar" | "line": the chart part}`` of the saved whole-screen file."""
    snap = snap or _snapshot()
    body, _ = ix.screen_workbook(snap, it.summary_of(snap))
    parts = {}
    with zipfile.ZipFile(io.BytesIO(body)) as package:
        for name in package.namelist():
            if name.startswith("xl/charts/chart"):
                text = package.read(name).decode("utf-8")
                parts["bar" if "barChart" in text else "line"] = text
    return parts


def _line_chart(points: int):
    """The line chart over ``points`` rows (labels in the label column), as an object."""
    from openpyxl import Workbook

    ws = Workbook().active
    for index in range(points):
        ws.cell(row=2 + index, column=2, value=index)
        ws.cell(row=2 + index, column=ov.LABEL_COLUMN, value=str(index))
    ov._line_chart(ws, 2, 1 + points, "I2")
    return ws._charts[0]


def test_the_charts_are_styled_with_the_title_above_and_a_light_thin_grid():
    parts = _chart_xml()
    assert set(parts) == {"bar", "line"}
    for text in parts.values():
        assert re.search(r'<(?:\w+:)?title>.*?<(?:\w+:)?overlay val="0"', text, re.S)
        grid = re.search(r'<(?:\w+:)?majorGridlines>(.*?)</(?:\w+:)?majorGridlines>', text, re.S)
        assert grid and sx.GRID in grid.group(1) and 'w="6350"' in grid.group(1)
        assert "000000" not in grid.group(1)


def test_the_bars_have_one_colour_per_status_tone():
    snap = _snapshot()
    text = _chart_xml(snap)["bar"]
    assert re.search(r'varyColors val="0"', text)   # absent = Excel colours by point itself
    colours = re.findall(r'<(?:\w+:)?dPt>.*?srgbClr val="([0-9A-F]{6})"', text, re.S)
    groups = it.summary_of(snap)["status"]["groups"]
    assert colours == [sx.CHART_TONES[lb.tone_of(g["id"])] for g in groups]
    assert {sx.CHART_TONES[t] for t in ("ok", "warn", "error", "neutral")} <= set(colours)


def test_the_line_chart_has_one_colour_horizontal_labels_and_reads_the_short_ones():
    text = _chart_xml()["line"]
    assert re.search(r'varyColors val="0"', text)   # absent = a colour per segment and marker
    assert re.search(r'<(?:\w+:)?ln [^>]*w="25400"', text) and sx.ACCENT in text   # 2 pt, one colour
    assert re.search(r'<(?:\w+:)?bodyPr[^>]*rot="0"', text)                    # never rotated
    assert re.search(r'plotVisOnly val="0"', text)      # the labels are in a hidden column
    line = next(c for c in _fresh_overview_sheet()._charts if isinstance(c, ov.LineChart))
    assert "$H$" in line.series[0].cat.numRef.f


def test_the_short_chart_labels_are_in_the_hidden_column_beside_each_point():
    ws = _fresh_overview_sheet()
    rows = _by_label(ws)
    assert ws.column_dimensions["H"].hidden is True
    assert [rows[t][ov.LABEL_COLUMN - 1].value for t in ("14/12/2026", "16/12/2026")] == [
        "14/12", "16/12"]   # also on a point with no scan: the categories stay aligned
    assert lb.bucket_short("2026-12-17T09:00") == "09:00"


def test_the_line_chart_labels_every_few_points_and_always_the_last_day():
    assert ov.label_skip(1) == ov.label_skip(7) == ov.label_skip(ov.MAX_LABELS) == 1
    for points in (17, 29, 31, 61, 91):
        skip = ov.label_skip(points)
        assert skip > 1 and (points - 1) % skip == 0, points
        assert _line_chart(points).x_axis.tickLblSkip == skip
    for points in range(1, 200):   # never more labels than fit, with or without that luck
        assert math.ceil(points / ov.label_skip(points)) <= ov.MAX_LABELS, points


def test_an_isolated_point_keeps_a_marker_even_on_a_long_period():
    short, long = _line_chart(7).series[0].marker, _line_chart(60).series[0].marker
    assert short.symbol == long.symbol == "circle"
    assert long.size == ov.SMALL_MARKER_SIZE == 3 and short.size == ov.MARKER_SIZE


def test_row_heights_a_one_line_text_is_not_drawn_double_and_a_wrapped_one_is_not_cut():
    from openpyxl import Workbook

    ws = Workbook().active
    sx.set_widths(ws, [42] + [14] * 6)
    width = sx.chars_between(ws, 1, 7)                      # 126 units ≈ 150 characters
    one_line = ("abcd " * 28).strip()                        # 139 characters
    sx.fit_height(ws, 5, one_line, width)
    assert ws.row_dimensions[5].height is None
    two_lines = ("abcd " * 40).strip()                       # 199 characters
    sx.fit_height(ws, 6, two_lines, width)
    assert ws.row_dimensions[6].height == 2 * sx.LINE_HEIGHT + sx.HEIGHT_PAD
    for text in (one_line, two_lines, "x" * 500, "a\nb\n" + "word " * 60):
        for units in (14, 24, 64, 126):   # never fewer lines than the characters need
            assert sx.text_lines(text, units) >= max(
                1, math.ceil(len(text.replace("\n", "")) / (units * sx.CHARS_PER_UNIT)))


def test_row_heights_of_the_list_follow_the_wrapped_columns():
    fits = ("Tiêu đề " * 7)[:55]                    # 55 characters: one line in 64 units
    long = "Hợp đồng bảo hành mở rộng " * 8          # 208 characters: 3+ lines
    rows = [_row("FADS-1", title=fits), _row("FADS-2", title=long),
            _row("FADS-3", reason_code="R" * 70)]
    ws = _book(_list("status", rows)[0]).active
    assert ws.row_dimensions[HEAD + 1].height is None
    lines = sx.text_lines(long, lb.TITLE_WIDTH)
    assert lines >= 3
    assert ws.row_dimensions[HEAD + 2].height == sx.LINE_HEIGHT * lines + sx.HEIGHT_PAD
    assert ws.row_dimensions[HEAD + 3].height >= 2 * sx.LINE_HEIGHT     # a wrapped reason too


def _right_edge(ws, row: int, last: int) -> int:
    cells = [c.column for c in ws[row] if c.value is not None and c.column <= last]
    merged = [r.max_col for r in ws.merged_cells.ranges if r.min_row <= row <= r.max_row]
    return max(cells + merged)


def test_every_table_ends_at_the_right_edge_of_its_band():
    ws = _overview()[0].active
    last = len(ov.WIDTHS)

    def styled(name: str) -> list[int]:
        return [r for r in range(1, ws.max_row + 1) if ws.cell(row=r, column=1).style == name]

    bands, heads = styled("ix_section"), styled("ix_head")
    assert len(bands) == 9 and len(heads) == 9     # the five tables + Monitor, Jira, worker time, reasons
    assert all(_right_edge(ws, band, last) == last for band in bands)
    for head in heads:
        row = head
        while ws.cell(row=row, column=1).value is not None:
            assert _right_edge(ws, row, last) == last, (row, ws.cell(row=row, column=1).value)
            row += 1


def test_both_files_have_a_page_footer_and_small_margins():
    sheets = [_overview()[0].active, _book(_list("status", [_row("FADS-1")])[0]).active]
    for ws in sheets:
        assert ws.oddFooter.center.text == "Trang &P / &N"
        margins = ws.page_margins
        assert max(margins.left, margins.right, margins.top) <= 0.5   # openpyxl default 0.75
        assert margins.footer <= margins.bottom < 0.75


# ── #3370 slice D: the list of tickets, the link, the blocks of §Design 9 ────

#: What the screen's enrichment adds to a ticket row (``insights_tickets_enrich.enrich``).
def _enriched(key, state="auto_done", **extra) -> dict:
    base = {"monitor": None, "jira_status": "Done", "jira_error": None, "jira_read_at": READ_AT,
            "moved_by_worker": False, "total_seconds": None, "last_status": None,
            "waiting_seconds": None, "moves": [], "created_at": "2026-12-15T09:00:00+07:00",
            "created_unknown": False, "reason": None}
    return _row(key, state, **{**base, **extra})


def _ticket_rows() -> list[dict]:
    return [
        _enriched("FADS-1", monitor="Mon A", **_moved(
            ("Confirm", 60.0), ("Testing", 5400.0), total=5400.0, last="Testing", wait=3600.0)),
        _enriched("FADS-2", "unconcluded", monitor="Mon B", reason="asking_requester",
                  **_moved(("Confirm", 30.0), total=30.0, last="Confirm")),
        _enriched("FADS-3", "running", jira_status=None, jira_error="timeout",
                  created_at=None, created_unknown=True),
        _enriched("FADS-4", "unconcluded", reason="other", **_moved(
            ("unknown", 10.0), total=10.0, last="unknown"))]


def test_ticket_list_has_the_new_columns_in_order_and_says_what_result_means():
    body, counts = _list("status", _ticket_rows(), timing=True)
    ws = _book(body).active
    assert [c.value for c in ws[HEAD]] == [
        "Mã ticket", "Tiêu đề", "Dự án", "Loại yêu cầu", "Trạng thái Jira", "Monitor", "Ngày tạo",
        "Kết quả", "Lý do", "Lần đầu thấy", "Thời gian xử lý tự động (tổng)",
        "Trạng thái Nhân viên số chuyển tới", "Trong đó chờ duyệt",
        "Tới Không rõ trạng thái", "Tới Confirm", "Tới Testing",   # quickest on average first
        "Nguyên nhân lỗi", "Bước lỗi", "Quy trình", "Ca làm"]
    assert counts == {ix.TICKET_SHEET: 4}
    assert "Kết quả = kết quả xử lý của Nhân viên số." in ws.cell(row=4, column=2).value
    assert "Trạng thái" not in [c.value for c in ws[HEAD]]            # renamed, not kept beside


def test_ticket_list_cells_follow_the_rows():
    ws = _book(_list("status", _ticket_rows(), timing=True)[0]).active

    def at(key, header):
        row = next(r for r in range(HEAD + 1, ws.max_row + 1)
                   if ws.cell(row=r, column=1).value == key)
        return ws.cell(row=row, column=_col(ws, header))

    assert at("FADS-1", "Trạng thái Jira").value == "Done"
    assert at("FADS-3", "Trạng thái Jira").value == "Không đọc được"    # never an older status
    assert (at("FADS-1", "Monitor").value, at("FADS-3", "Monitor").value) == ("Mon A", "Chưa gắn")
    assert at("FADS-1", "Ngày tạo").value == datetime(2026, 12, 15, 9, 0)
    assert at("FADS-3", "Ngày tạo").value == "Không rõ ngày tạo"
    assert at("FADS-1", "Kết quả").value == "Trọn luồng"
    assert at("FADS-2", "Lý do").value == "Đang hỏi lại người yêu cầu"
    assert at("FADS-4", "Lý do").value == "Khác" and at("FADS-1", "Lý do").value is None
    for header, seconds in (("Thời gian xử lý tự động (tổng)", 5400), ("Trong đó chờ duyệt", 3600),
                            ("Tới Confirm", 60), ("Tới Testing", 5400)):
        cell = at("FADS-1", header)
        assert _seconds(cell.value) == pytest.approx(seconds) and cell.number_format == "[h]:mm"
    assert at("FADS-1", "Trạng thái Nhân viên số chuyển tới").value == "Testing"
    assert at("FADS-4", "Trạng thái Nhân viên số chuyển tới").value == "Không rõ trạng thái"
    assert _seconds(at("FADS-4", "Tới Không rõ trạng thái").value) == pytest.approx(10)
    assert at("FADS-2", "Tới Testing").value is None
    for header in ("Thời gian xử lý tự động (tổng)", "Trạng thái Nhân viên số chuyển tới", "Trong đó chờ duyệt"):
        assert at("FADS-3", header).value == "Chưa có Nhân viên số chuyển"
    assert at("FADS-3", "Tới Confirm").value is None


def test_ticket_list_without_transitions_has_no_worker_time_column():
    ws = _book(_list("status", _ticket_rows())[0]).active            # timing off (the default)
    heads = [c.value for c in ws[HEAD]]
    assert heads == [col.header for col in lb.TICKET_COLUMNS]
    assert not [h for h in heads if h.startswith(("Thời gian xử lý tự động", "Tới ", "Trong đó"))]


@pytest.mark.parametrize("metric,value,title,how", [
    ("monitor", "Mon A", "Ticket Monitor Mon A", lb.HOW_MONITOR),
    ("monitor", f"{en.NO_MONITOR}|running", "Ticket chưa gắn Monitor: Đang chạy / chờ người", None),
    ("monitor", "Ca|2|needs_review", "Ticket Monitor Ca|2: AI chưa chắc", None),
    ("jira_status", "Open", "Ticket ở trạng thái Jira Open", lb.HOW_JIRA),
    ("jira_status", en.UNREAD, "Ticket chưa đọc được trạng thái Jira", lb.HOW_JIRA_UNREAD),
    ("timing", en.TIMING_TOTAL, "Ticket Nhân viên số đã chuyển trạng thái", lb.HOW_TIMING_TOTAL),
    ("timing", "Testing", "Ticket Nhân viên số đã chuyển tới Testing", lb.HOW_TIMING),
    ("timing", "unknown", "Ticket Nhân viên số đã chuyển tới Không rõ trạng thái", lb.HOW_TIMING),
    ("reason", "no_handoff", "Chưa có kết luận: Chưa có quy trình cho loại yêu cầu", None)])
def test_ticket_list_titles_of_the_new_metrics(metric, value, title, how):
    got_title, got_how = lb.list_title_how(metric, value, "")
    assert got_title == title and (how is None or how in got_how)
    body, _ = _list(metric, [_enriched("FADS-1")], value)
    ws = _book(body).active
    assert ws.cell(row=1, column=1).value == title and ws.title == ix.TICKET_SHEET
    assert lb.filename(metric, "dept_x", date(2026, 12, 11), date(2026, 12, 17)) == (
        f"dept-x-{metric.replace('_', '-')}-20261211-20261217.xlsx")


def test_every_reason_has_a_label_and_a_rule():
    assert set(lb.REASON_LABELS) == set(lb.REASON_HOW) == set(it.REASONS)


def test_link_style_is_blue_and_underlined_and_only_http_is_a_link():
    ws = Workbook().active
    ws.append(["Mã"])
    for key in ("a", "b", "c"):
        ws.append([key])
    tabular.hyperlink(ws, 1, "url", [{"url": "https://jira.test/A-1"}, {"url": "javascript:x"},
                                     {"url": "http://jira.test/A-3"}])
    link, plain, http = (ws.cell(row=r, column=1) for r in (2, 3, 4))
    assert link.hyperlink.target == "https://jira.test/A-1"
    assert http.hyperlink.target == "http://jira.test/A-3"
    for cell in (link, http):
        assert cell.font.u == "single" and cell.font.color.rgb.endswith(tabular.LINK_COLOR)
    assert plain.hyperlink is None and plain.font.u is None
    assert plain.font.color is None or not str(plain.font.color.rgb).endswith(tabular.LINK_COLOR)


# ── the blocks of §Design 9 in the whole-screen file ─────────────────────────

def test_overview_new_blocks_hold_the_summary_numbers():
    wb, summary, _ = _overview()
    ws = wb.active
    rows = _by_label(ws)
    for title in (lb.SECTION_MONITOR, lb.SECTION_JIRA, lb.SECTION_TIMING, lb.SECTION_REASONS):
        assert title in rows, title
    monitors = {m["monitor"]: m for m in summary["monitors"]}
    assert monitors["Mon A"]["total"] == 2 and monitors[None]["total"] == 2
    for m in summary["monitors"]:
        who = "Chưa gắn Monitor" if m["monitor"] is None else m["monitor"]
        assert rows[who][1].value == m["total"]
    assert rows["    Trọn luồng"][1].value == 1 and rows["    Lỗi hệ thống"][1].value == 1
    jira = summary["jira_status"]
    assert rows["Tổng số ticket"][1].value == 5
    assert rows[lb.JIRA_UNREAD][1].value == jira["unread"] == 1
    for g in jira["groups"]:
        assert rows[g["status"]][1].value == g["count"]
    note = next(c.value for r in ws.iter_rows() for c in r
                if isinstance(c.value, str) and c.value.startswith("Trạng thái Jira của ticket"))
    assert "17/12/2026 12:00" in note
    timing = summary["timing"]
    total = rows["Tổng (tới lần chuyển cuối)"]
    assert _seconds(total[1].value) == pytest.approx(timing["total"]["avg_seconds"])
    assert total[2].value == timing["total"]["count"] == 2 and total[1].number_format == "[h]:mm"
    for s in timing["statuses"]:
        row = rows[f"Tới {s['status']}"]
        assert _seconds(row[1].value) == pytest.approx(s["avg_seconds"]) and row[2].value == s[
            "count"]
    reasons = {r["id"]: r["count"] for r in summary["status"]["reasons"]}
    assert reasons == {"asking_requester": 0, "no_handoff": 1, "no_conclusion_run": 0,
                       "other": 0}
    for key, count in reasons.items():
        assert rows[lb.REASON_LABELS[key]][1].value == count
    assert rows["Tổng chưa có kết luận"][1].value == sum(reasons.values())


def test_overview_new_blocks_without_a_role_or_data_say_so():
    snap = _snapshot()
    for rows in snap.tickets.values():
        for r in rows:
            r["moved_by_worker"], r["moves"], r["total_seconds"] = False, [], None
    wb, summary, _ = _overview(snap)
    assert summary["timing"]["total"]["count"] == 0
    assert lb.NO_WORKER_TICKETS in _values(wb.active)
    assert "Tổng (tới lần chuyển cuối)" not in _by_label(wb.active)
    # the Monitor table of a department with no conclusion has a total row only
    bare = it.Department("dept_z", "Phòng Z", parse({"slug": "dept_z", "name": "Z", "insights": {
        "intake": {"workflow": "wf_in", "ticket_step": "s", "title_field": "t"}}}).insights)
    cur, prev = it.periods("7", NOW)
    both = {"current": _snapshot().tickets["current"], "previous": []}
    wb, summary, _ = _overview(it.Snapshot(bare, "7", NOW, cur, prev, both, None, {
        "current": [], "previous": []}))
    rows = _by_label(wb.active)
    assert summary["timing"] is None and summary["status"] is None
    assert rows["Mon A"][1].value == 2 and "    Trọn luồng" not in rows
    # status bar, request types, reminders, worker time, reasons: a block the pack left out
    assert _values(wb.active).count(ov.NOT_CONFIGURED) == 5
