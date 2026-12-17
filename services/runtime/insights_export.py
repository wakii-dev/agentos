"""The ticket dashboard as ``xlsx`` — the whole screen or one list (spec insights-ticket-dashboard
§Design 5, R-7, R-8).

Pure rendering over the rows ``insights_tickets`` built for the screen (no DB, no HTTP):

* the whole-screen file is ONE sheet "Tổng quan" with the numbers of ``summary_of`` and two
  charts (``insights_export_overview``) — no raw row, so it has no row ceiling;
* a one-list file is ONE sheet: a header block (list name, department, period and its dates,
  how it is counted, total rows, export time) and the table of EVERY row of that list; over
  :data:`MAX_ROWS` rows it fails loud (:class:`ExportTooLarge`, never a cut file).

Every text cell goes through the ONE spreadsheet guard ``cell_safety.safe_text``. The look is
``insights_export_style``, the wording ``insights_export_labels``; openpyxl is imported lazily
(inside the two workbook builders) as the shared ``tabular_export`` does.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from .insights_export_labels import (APPROVAL_COLUMNS, KIND_LABELS, LIST_HEADER_ROW,
                                     LIST_TOTAL_ROW, REMINDER_COLUMNS, STATE_LABELS, STATUS_HOW,
                                     STATUS_LABELS, TICKET_COLUMNS, ZERO_ROWS_NOTE, Col,
                                     filename, list_span, list_title_how)
from .insights_tickets import Period, Snapshot
from .report_delivery import tabular_export as tabular
from .report_delivery.cell_safety import safe_text

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: Ceiling per one-list file; over it ⇒ 422 with the row count (choose a shorter period).
MAX_ROWS = 20_000
OVERVIEW_SHEET, TICKET_SHEET, REMINDER_SHEET, APPROVAL_SHEET = (
    "Tổng quan", "Ticket", "Nhắc ticket", "Phiếu duyệt")
_TIME_KEYS = frozenset({"at"})
#: The sheet + columns of a one-list export, per ``metric``.
LIST_SHEETS: dict[str, tuple[str, tuple[Col, ...]]] = {
    "status": (TICKET_SHEET, TICKET_COLUMNS), "project": (TICKET_SHEET, TICKET_COLUMNS),
    "request_type": (TICKET_SHEET, TICKET_COLUMNS),
    "reminder": (REMINDER_SHEET, REMINDER_COLUMNS),
    "approval": (APPROVAL_SHEET, APPROVAL_COLUMNS)}


class ExportTooLarge(ValueError):
    """A list would hold more than :data:`MAX_ROWS` rows."""

    def __init__(self, sheet: str, rows: int) -> None:
        super().__init__(f"sheet {sheet!r} has {rows} rows (max {MAX_ROWS})")
        self.sheet, self.rows = sheet, rows


def cell(row: dict, key: str) -> Any:
    """Numbers stay numbers, a timestamp is a real datetime in business-local time (naive, as
    openpyxl needs), other text is guarded; none ⇒ empty."""
    value = row.get(key)
    if value is None:
        return None
    if key in _TIME_KEYS:
        local = tabular.local_time(value)
        return local.replace(tzinfo=None) if local else None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return safe_text(str(value))


def _labelled(rows: Iterable[dict]) -> list[dict]:
    return [{**r, "state_label": STATE_LABELS.get(str(r.get("state")), r.get("state")),
             "kind_label": KIND_LABELS.get(str(r.get("kind")), None)} for r in rows]


def _check(sheet: str, rows: list[dict]) -> dict[str, int]:
    if len(rows) > MAX_ROWS:
        raise ExportTooLarge(sheet, len(rows))
    return {sheet: len(rows)}


def list_workbook(metric: str, value: str, period: str, rows: list[dict], *, department: str,
                  span: Period, now: datetime) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows per sheet)`` of ONE list (every row, not one page). ``department``
    is the department NAME, ``span`` the period of ``period`` (``periods(...)``); the header
    block states the period, so the table has no "Kỳ" column. ``value`` is already validated."""
    from . import insights_export_style as sx

    name, columns = LIST_SHEETS[metric]
    labelled = _labelled(rows)
    counts = _check(name, labelled)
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
        ("Cách tính", how, "ix_meta_text"),
        ("Tổng số dòng", len(labelled), "ix_meta_int"),
        ("Xuất lúc", sx.naive_local(now), "ix_meta_dt")], edge)
    if after + 1 != LIST_HEADER_ROW:
        raise RuntimeError(f"the header block ends at row {after - 1}, "
                           f"the heading is expected at row {LIST_HEADER_ROW}")
    if not labelled:   # in the header block: the table keeps only counted rows under its heading
        sx.put_merged(ws, LIST_TOTAL_ROW, 3, edge, ZERO_ROWS_NOTE, "ix_meta_note")
    top = LIST_HEADER_ROW
    last = sx.write_table(ws, top, columns, labelled, cell)
    edge_letter = ws.cell(row=top, column=len(columns)).column_letter
    sx.finish(ws, freeze=f"A{top + 1}", print_titles=f"{top}:{top}",
              filter_ref=f"A{top}:{edge_letter}{last}")
    return tabular.workbook_bytes(workbook), counts


def screen_workbook(snap: Snapshot, summary: dict[str, Any]) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows of the sheet)`` of the whole screen: the one sheet "Tổng quan"."""
    from . import insights_export_overview as ov
    from . import insights_export_style as sx

    workbook = tabular.new_workbook()
    sx.register(workbook)
    ws = workbook.active
    ws.title = OVERVIEW_SHEET
    rows = ov.write_overview(ws, snap, summary)
    return tabular.workbook_bytes(workbook), {OVERVIEW_SHEET: rows}


__all__ = [
    "APPROVAL_SHEET", "ExportTooLarge", "LIST_HEADER_ROW", "LIST_SHEETS", "MAX_ROWS",
    "MEDIA_TYPE", "OVERVIEW_SHEET", "REMINDER_SHEET", "STATUS_HOW", "STATUS_LABELS",
    "TICKET_SHEET", "cell", "filename", "list_span", "list_workbook", "screen_workbook",
]
