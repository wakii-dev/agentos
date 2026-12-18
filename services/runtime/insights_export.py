"""The ticket dashboard as ``xlsx`` — the whole screen or one list (spec insights-ticket-dashboard
§Design 5, R-7, R-8, R-15..R-21).

Pure rendering over the rows ``insights_tickets`` built for the screen (no DB, no HTTP):

* the whole-screen file is ONE sheet "Tổng quan" with the numbers of ``summary_of`` and two
  charts (``insights_export_overview``), then the blocks of §Design 9 (Monitor, Jira status,
  worker time, reasons) — no raw row, so it has no row ceiling;
* a one-list file is ONE sheet: a header block (list name, department, period and its dates,
  how it is counted, total rows, export time) and the table of EVERY row of that list; over
  :data:`MAX_ROWS` rows it fails loud (:class:`ExportTooLarge`, never a cut file). A list of
  tickets also holds the Jira status, the Monitor, the creation date, the reason and — when the
  department declares ``transitions`` — the time the digital worker took, as hours:minutes.

Every text cell goes through the ONE spreadsheet guard ``cell_safety.safe_text``. The look is
``insights_export_style``, the wording ``insights_export_labels``; openpyxl is imported lazily
(inside the workbook builders) as the shared ``tabular_export`` does.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from . import insights_export_labels as lb
from .insights_export_labels import (APPROVAL_COLUMNS, KIND_LABELS, LIST_HEADER_ROW,
                                     LIST_TOTAL_ROW, REMINDER_COLUMNS, STATE_LABELS, STATUS_HOW,
                                     STATUS_LABELS, TICKET_COLUMNS, ZERO_ROWS_NOTE, Col,
                                     filename, list_span, list_title_how)
from .insights_tickets import Period, Snapshot
from .insights_tickets_timing import summarize
from .report_delivery import tabular_export as tabular
from .report_delivery.cell_safety import safe_text

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: Ceiling per one-list file; over it ⇒ 422 with the row count (choose a shorter period).
MAX_ROWS = 20_000
OVERVIEW_SHEET, TICKET_SHEET, REMINDER_SHEET, APPROVAL_SHEET = (
    "Tổng quan", "Ticket", "Nhắc ticket", "Phiếu duyệt")
_TIME_KEYS = frozenset({"at", "created_at"})
SECONDS_PER_DAY = 86_400
#: The sheet + columns of a one-list export, per ``metric``.
LIST_SHEETS: dict[str, tuple[str, tuple[Col, ...]]] = {
    "status": (TICKET_SHEET, TICKET_COLUMNS), "project": (TICKET_SHEET, TICKET_COLUMNS),
    "request_type": (TICKET_SHEET, TICKET_COLUMNS),
    "monitor": (TICKET_SHEET, TICKET_COLUMNS), "jira_status": (TICKET_SHEET, TICKET_COLUMNS),
    "timing": (TICKET_SHEET, TICKET_COLUMNS), "reason": (TICKET_SHEET, TICKET_COLUMNS),
    "reminder": (REMINDER_SHEET, REMINDER_COLUMNS),
    "approval": (APPROVAL_SHEET, APPROVAL_COLUMNS)}


class ExportTooLarge(ValueError):
    """A list would hold more than :data:`MAX_ROWS` rows."""

    def __init__(self, sheet: str, rows: int) -> None:
        super().__init__(f"sheet {sheet!r} has {rows} rows (max {MAX_ROWS})")
        self.sheet, self.rows = sheet, rows


def cell(row: dict, key: str) -> Any:
    """Numbers stay numbers, a timestamp is a real datetime in business-local time (naive, as
    openpyxl needs), other text is guarded; none ⇒ empty (a ticket whose creation date could not
    be read says so)."""
    value = row.get(key)
    if value is None:
        return lb.NO_CREATED if key == "created_at" and row.get("created_unknown") else None
    if key in _TIME_KEYS:
        local = tabular.local_time(value)
        return local.replace(tzinfo=None) if local else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return safe_text(str(value))


def _days(seconds: float | None) -> float | None:
    """A duration as Excel keeps it: days (the cell shows hours:minutes)."""
    return None if seconds is None else seconds / SECONDS_PER_DAY


def _worker_cells(row: dict) -> dict[str, Any]:
    """The cells of the digital worker-time columns: a ticket the digital worker never moved says so in each."""
    if not row.get("moved_by_worker"):
        return dict.fromkeys(("worker_total", "worker_last", "worker_wait"), lb.NO_WORKER_MOVE)
    last = row.get("last_status")
    return {"worker_total": _days(row.get("total_seconds")),
            "worker_last": None if last is None else lb.status_name(last),
            "worker_wait": _days(row.get("waiting_seconds") or 0.0),
            **{f"{lb.TO_PREFIX}{m['status']}": _days(m["seconds"])
               for m in row.get("moves") or ()}}


def _labelled(rows: Iterable[dict]) -> list[dict]:
    return [{**r, "state_label": STATE_LABELS.get(str(r.get("state")), r.get("state")),
             "kind_label": KIND_LABELS.get(str(r.get("kind")), None),
             "jira_label": r.get("jira_status") or lb.JIRA_UNREAD,
             "monitor_label": r.get("monitor") or lb.NO_MONITOR_LABEL,
             "reason_label": lb.REASON_LABELS.get(r.get("reason")), **_worker_cells(r)} for r in rows]


def _check(sheet: str, rows: list[dict]) -> dict[str, int]:
    if len(rows) > MAX_ROWS:
        raise ExportTooLarge(sheet, len(rows))
    return {sheet: len(rows)}


def _ticket_columns(columns: tuple[Col, ...], rows: list[dict], timing: bool) -> tuple[Col, ...]:
    """The columns of a list of tickets; with ``timing`` the three worker-time columns follow
    "Lần đầu thấy", then one "Tới <status>" per status the digital worker moved a ticket to in ``rows``
    (quickest on average first, as the screen)."""
    if not timing:
        return columns
    extra = (*lb.TIMING_COLUMNS, *(lb.to_column(s["status"]) for s in summarize(rows)["statuses"]))
    at = next(i for i, col in enumerate(columns) if col.key == "at") + 1
    return (*columns[:at], *extra, *columns[at:])


def _durations(ws: Any, columns: tuple[Col, ...], first: int, last: int) -> None:
    """Show the numeric cells of the ``dur`` columns as hours:minutes (hours may pass 24)."""
    for index, col in enumerate(columns, start=1):
        if col.kind == "dur":
            for row_no in range(first, last + 1):
                target = ws.cell(row=row_no, column=index)
                if isinstance(target.value, float):
                    target.number_format = lb.DURATION_FORMAT


def list_workbook(metric: str, value: str, period: str, rows: list[dict], *, department: str,
                  span: Period, now: datetime, timing: bool = False
                  ) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows per sheet)`` of ONE list (every row, not one page). ``department``
    is the department NAME, ``span`` the period of ``period`` (``periods(...)``); the header
    block states the period, so the table has no "Kỳ" column. ``value`` is already validated.
    ``timing`` = the department declares ``transitions``: a list of tickets gets the digital worker-time
    columns."""
    from . import insights_export_style as sx

    name, columns = LIST_SHEETS[metric]
    labelled = _labelled(rows)
    counts = _check(name, labelled)
    if name == TICKET_SHEET:
        columns = _ticket_columns(columns, rows, timing)
    covered = list_span(metric, value, period, span)
    title, how = list_title_how(metric, value, covered.point)
    workbook = tabular.new_workbook()
    sx.register(workbook)
    ws = workbook.active
    ws.title = name
    sx.set_widths(ws, [col.width for col in columns])
    edge = min(len(columns), sx.META_COLS)
    after = sx.write_meta(ws, title, [
        ("Phòng", department, "ix_meta_text"),
        (covered.label, covered.text, "ix_meta_text"),
        ("Cách tính", f"{how} {lb.RESULT_NOTE}" if name == TICKET_SHEET else how,
         "ix_meta_text"),
        ("Tổng số dòng", len(labelled), "ix_meta_int"),
        ("Xuất lúc", sx.naive_local(now), "ix_meta_dt")], edge)
    if after + 1 != LIST_HEADER_ROW:
        raise RuntimeError(f"the header block ends at row {after - 1}, "
                           f"the heading is expected at row {LIST_HEADER_ROW}")
    if not labelled:   # in the header block: the table keeps only counted rows under its heading
        sx.put_merged(ws, LIST_TOTAL_ROW, 3, edge, ZERO_ROWS_NOTE, "ix_meta_note")
    top = LIST_HEADER_ROW
    last = sx.write_table(ws, top, columns, labelled, cell)
    _durations(ws, columns, top + 1, last)
    edge_letter = ws.cell(row=top, column=len(columns)).column_letter
    sx.finish(ws, freeze=f"A{top + 1}", print_titles=f"{top}:{top}",
              filter_ref=f"A{top}:{edge_letter}{last}")
    return tabular.workbook_bytes(workbook), counts


# ── the blocks of §Design 9 under the whole-screen tables ────────────────────

def _monitor_block(sheet: Any, monitors: list[dict] | None) -> None:
    """One total row per Monitor, then its tickets by "Kết quả" (groups with none left out)."""
    from . import insights_export_overview as ov

    sheet.section(lb.SECTION_MONITOR, lb.NOTE_MONITOR)
    if monitors is None:
        sheet.message(ov.NOT_CONFIGURED)
    elif not monitors:
        sheet.message("Chưa có ticket nào trong kỳ này.")
    else:
        sheet.heading(["Monitor / Kết quả", "Số ticket", "Tỉ lệ", "Cách tính"], wide_last=True)
        everyone = sum(m["total"] for m in monitors)
        for m in monitors:
            who = f"{lb.NO_MONITOR_LABEL} Monitor" if m["monitor"] is None else m["monitor"]
            sheet.line([(who, "ix_total_text"), (m["total"], "ix_total_int"),
                        (ov.share(m["total"], everyone), "ix_total_pct"),
                        (None, "ix_total_text")], wide_last=True)
            for state, count in m["groups"].items():
                if count:
                    sheet.line([(f"    {STATUS_LABELS[state]}", "ix_text"), (count, "ix_int"),
                                (ov.share(count, m["total"]), "ix_pct"), (None, "ix_text")],
                               wide_last=True)
    sheet.blank()


def _jira_block(sheet: Any, block: dict | None) -> None:
    """Tickets by the Jira status read now; the read time is written in the section note."""
    from . import insights_export_overview as ov
    from . import insights_export_style as sx

    read = sx.naive_local(block["read_at"]) if block else None
    when = f" lúc {read:%d/%m/%Y %H:%M}" if read else ""
    sheet.section(lb.SECTION_JIRA, f"Trạng thái Jira của ticket trong kỳ này, đọc từ Jira{when}. "
                  f'Ticket Jira không trả được trạng thái ghi "{lb.JIRA_UNREAD}"; không lấy '
                  "trạng thái cũ.")
    if block is None:
        sheet.message(ov.NOT_CONFIGURED)
    else:
        total = sum(g["count"] for g in block["groups"]) + block["unread"]
        sheet.heading(["Trạng thái Jira", "Số ticket", "Tỉ lệ", "Cách tính"], wide_last=True)
        sheet.line([("Tổng số ticket", "ix_total_text"), (total, "ix_total_int"),
                    (ov.share(total, total), "ix_total_pct"), (None, "ix_total_text")],
                   wide_last=True)
        for g in block["groups"]:
            sheet.line([(g["status"], "ix_text"), (g["count"], "ix_int"),
                        (ov.share(g["count"], total), "ix_pct"), (lb.HOW_JIRA, "ix_wrap")],
                       wide_last=True)
        sheet.line([(lb.JIRA_UNREAD, "ix_text"), (block["unread"], "ix_int"),
                    (ov.share(block["unread"], total), "ix_pct"),
                    (lb.HOW_JIRA_UNREAD, "ix_wrap")], wide_last=True)
    sheet.blank()


def _timing_block(sheet: Any, block: dict | None) -> None:
    """The mean time the digital worker took (hours:minutes) and the tickets it rests on."""
    from . import insights_export_overview as ov

    sheet.section(lb.SECTION_TIMING, lb.NOTE_TIMING)
    if block is None:
        sheet.message(ov.NOT_CONFIGURED)
    elif not block["total"]["count"]:
        sheet.message(lb.NO_WORKER_TICKETS)
    else:
        sheet.heading(["Mốc", "Thời gian trung bình", "Số ticket", "Cách tính"], wide_last=True)
        lines = [("Tổng (tới lần chuyển cuối)", block["total"], lb.HOW_TIMING_TOTAL, True),
                 *((f"Tới {lb.status_name(s['status'])}", s, lb.HOW_TIMING, False)
                   for s in block["statuses"])]
        for label, avg, how, bold in lines:
            row = sheet.line([(label, "ix_total_text" if bold else "ix_text"),
                              (_days(avg["avg_seconds"]), "ix_total_int" if bold else "ix_int"),
                              (avg["count"], "ix_total_int" if bold else "ix_int"),
                              (how, "ix_total_text" if bold else "ix_wrap")], wide_last=True)
            sheet.ws.cell(row=row, column=2).number_format = lb.DURATION_FORMAT
    sheet.blank()


def _reasons_block(sheet: Any, status: dict | None) -> None:
    """The "Chưa có kết luận" tickets by reason (they add up to the group's number)."""
    from . import insights_export_overview as ov

    sheet.section(lb.SECTION_REASONS, lb.NOTE_REASONS)
    if status is None:
        sheet.message(ov.NOT_CONFIGURED)
    else:
        reasons = status.get("reasons") or []
        total = sum(r["count"] for r in reasons)
        sheet.heading(["Lý do", "Số ticket", "Tỉ lệ", "Cách tính"], wide_last=True)
        sheet.line([(f"Tổng {STATUS_LABELS['unconcluded'].lower()}", "ix_total_text"),
                    (total, "ix_total_int"), (ov.share(total, total), "ix_total_pct"),
                    (None, "ix_total_text")], wide_last=True)
        for r in reasons:
            sheet.line([(lb.REASON_LABELS[r["id"]], "ix_text"), (r["count"], "ix_int"),
                        (ov.share(r["count"], total), "ix_pct"),
                        (lb.REASON_HOW[r["id"]], "ix_wrap")], wide_last=True)
    sheet.blank()


def _extra_blocks(ws: Any, summary: dict[str, Any], used: int) -> int:
    """Write the four blocks of §Design 9 below the ``used`` rows of the overview; returns the
    last row used. Every number is the one ``summary_of`` returned."""
    from . import insights_export_overview as ov

    sheet = ov._Sheet(ws)
    sheet.row = used + 2
    _monitor_block(sheet, summary.get("monitors"))
    _jira_block(sheet, summary.get("jira_status"))
    _timing_block(sheet, summary.get("timing"))
    _reasons_block(sheet, summary.get("status"))
    return sheet.row - 2


def screen_workbook(snap: Snapshot, summary: dict[str, Any]) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows of the sheet)`` of the whole screen: the one sheet "Tổng quan"."""
    from . import insights_export_overview as ov
    from . import insights_export_style as sx

    workbook = tabular.new_workbook()
    sx.register(workbook)
    ws = workbook.active
    ws.title = OVERVIEW_SHEET
    rows = _extra_blocks(ws, summary, ov.write_overview(ws, snap, summary))
    return tabular.workbook_bytes(workbook), {OVERVIEW_SHEET: rows}


__all__ = [
    "APPROVAL_SHEET", "ExportTooLarge", "LIST_HEADER_ROW", "LIST_SHEETS", "MAX_ROWS",
    "MEDIA_TYPE", "OVERVIEW_SHEET", "REMINDER_SHEET", "STATUS_HOW", "STATUS_LABELS",
    "TICKET_SHEET", "cell", "filename", "list_span", "list_workbook", "screen_workbook",
]
