"""The ticket dashboard as ``xlsx`` — the whole screen or one list (spec insights-ticket-dashboard
§Design 5, R-7, R-8).

Pure rendering over the rows ``insights_tickets`` built for the screen (no DB, no HTTP): the
sheet "Ticket" holds the SAME rows as the status / project / request-type cells, "Nhắc ticket"
the rows of the reminder points, "Phiếu duyệt" the rows of the approval cells, and "Tổng quan"
the numbers of ``summary_of`` over that same snapshot — so every total of the file is the
number on the screen. Over :data:`MAX_ROWS` rows in one sheet the export fails loud
(:class:`ExportTooLarge`, never a cut file). Every text cell goes through the ONE spreadsheet
guard ``cell_safety.safe_text``; the sheet builders are the shared ``tabular_export``.
"""
from __future__ import annotations

from typing import Any, Iterable

from .insights_tickets import Snapshot
from .report_delivery import tabular_export as tabular
from .report_delivery.cell_safety import safe_text

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: Ceiling per sheet; over it ⇒ 422 with the row count (choose a shorter period).
MAX_ROWS = 20_000
OVERVIEW_SHEET, TICKET_SHEET, REMINDER_SHEET, APPROVAL_SHEET = (
    "Tổng quan", "Ticket", "Nhắc ticket", "Phiếu duyệt")
PERIOD_LABELS = {"current": "Kỳ này", "previous": "Kỳ trước"}
STATUS_LABELS = {
    "auto_done": "Trọn luồng", "rerun_done": "Chạy lại thành công", "manual_done": "Xử lý tay",
    "system_error": "Lỗi hệ thống", "needs_review": "AI chưa chắc",
    "running": "Đang xử lý (đang chạy / chờ người)",
    "unconcluded": "Đang xử lý (chưa có kết luận)"}
STATE_LABELS = {"succeeded": "Thành công", "failed": "Lỗi", "approved": "Duyệt",
                "rejected": "Từ chối", **STATUS_LABELS}
KIND_LABELS = {"auto": "Tự duyệt", "human": "Người duyệt"}
_TIME_KEYS = frozenset({"at"})

TICKET_COLUMNS = (
    ("Kỳ", "period_label"), ("Mã ticket", "ticket_key"), ("Tiêu đề", "title"),
    ("Dự án", "project"), ("Loại yêu cầu", "request_type"), ("Trạng thái", "state_label"),
    ("Lần đầu thấy", "at"), ("Nguyên nhân lỗi", "reason_code"), ("Bước lỗi", "step"),
    ("Quy trình", "workflow_name"), ("Ca làm", "run_id"))
REMINDER_COLUMNS = (
    ("Ngày / giờ", "bucket"), ("Giờ nhắc", "at"), ("Mã ticket", "ticket_key"),
    ("Tiêu đề", "title"), ("Kết quả", "state_label"), ("Mã lỗi", "reason_code"),
    ("Ca làm", "run_id"))
APPROVAL_COLUMNS = (
    ("Kỳ", "period_label"), ("Mã phiếu", "approval_id"), ("Quy trình", "workflow_name"),
    ("Bước", "step"), ("Kết quả", "state_label"), ("Tự duyệt / người duyệt", "kind_label"),
    ("Người quyết", "decided_by"), ("Thời điểm", "at"), ("Mã ticket", "ticket_key"),
    ("Tiêu đề ticket", "title"), ("Ca làm", "run_id"))
#: The sheet + columns of a one-list export, per ``metric``.
LIST_SHEETS = {"status": (TICKET_SHEET, TICKET_COLUMNS), "project": (TICKET_SHEET, TICKET_COLUMNS),
               "request_type": (TICKET_SHEET, TICKET_COLUMNS),
               "reminder": (REMINDER_SHEET, REMINDER_COLUMNS),
               "approval": (APPROVAL_SHEET, APPROVAL_COLUMNS)}


class ExportTooLarge(ValueError):
    """A sheet would hold more than :data:`MAX_ROWS` rows."""

    def __init__(self, sheet: str, rows: int) -> None:
        super().__init__(f"sheet {sheet!r} has {rows} rows (max {MAX_ROWS})")
        self.sheet, self.rows = sheet, rows


def cell(row: dict, key: str) -> Any:
    """Numbers stay numbers, the timestamp becomes business-local time, text is guarded."""
    value = row.get(key)
    if value is None:
        return ""
    if key in _TIME_KEYS:
        local = tabular.local_time(value)
        return local.strftime("%Y-%m-%d %H:%M") if local else ""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return safe_text(str(value))


def _labelled(rows: Iterable[dict], period: str | None) -> list[dict]:
    return [{**r, "period_label": PERIOD_LABELS.get(period or "", ""),
             "state_label": STATE_LABELS.get(str(r.get("state")), r.get("state")),
             "kind_label": KIND_LABELS.get(str(r.get("kind")), None)} for r in rows]


def _sheet(workbook: Any, title: str, columns, rows: list[dict], *, first: bool = False) -> None:
    ws = tabular.append_sheet(workbook, title, columns, rows, cell, first=first)
    keys = [k for _, k in columns]
    if "ticket_key" in keys:  # the code opens Jira (http(s) only, tabular.hyperlink)
        tabular.hyperlink(ws, keys.index("ticket_key") + 1, "ticket_url", rows)


def _check(sheets: dict[str, list[dict]]) -> dict[str, int]:
    counts = {name: len(rows) for name, rows in sheets.items()}
    for name, n in counts.items():
        if n > MAX_ROWS:
            raise ExportTooLarge(name, n)
    return counts


# ── "Tổng quan" ──────────────────────────────────────────────────────────────

_RULES = {
    "auto_done": "Quy trình kết luận đã thành công, chưa từng có dòng lỗi",
    "rerun_done": "Dòng lỗi mới nhất là chạy lại thành công và quy trình kết luận đã thành công",
    "manual_done": "Dòng lỗi mới nhất là đã xử lý tay",
    "system_error": "Có dòng lỗi đang mở, loại lỗi hệ thống",
    "needs_review": "Có dòng lỗi đang mở, loại AI chưa chắc",
    "running": "Cây ca làm còn lượt chưa kết thúc",
    "unconcluded": "Còn lại: chưa có kết luận"}


def _overview_rows(summary: dict[str, Any]) -> list[list[Any]]:
    """``[chỉ số, kỳ này, kỳ trước, cách tính]`` for every number of the screen."""
    per, prev = summary["period"], summary["previous"]
    out: list[list[Any]] = [
        ["Chỉ số", "Kỳ này", "Kỳ trước", "Cách tính"],
        ["Kỳ", f"{per['from']} → {per['to']}", f"{prev['from']} → {prev['to']}",
         "Ngày lịch giờ Việt Nam, gồm hôm nay; kỳ trước dài bằng kỳ này, liền trước nó"],
        ["Thời điểm xuất", summary["as_of"], "", ""]]
    status = summary.get("status")
    if status is not None:
        out.append(["Ticket tiếp nhận", status["total"], "",
                    "Theo lần đầu hệ thống thấy ticket trong kỳ"])
        out += [[STATUS_LABELS[g["id"]], g["count"], "", _RULES[g["id"]]]
                for g in status["groups"]]
    for p in summary.get("projects") or []:
        out.append([f"Dự án {p['key']}", p["count"], p["previous"],
                    "Phần chữ trước dấu - của mã ticket"])
    types = summary.get("request_types")
    if types is not None:
        for t in types["top"]:
            out.append([f"Loại {t['code']}" + (f" ({t['name']})" if t["name"] else ""),
                        t["count"], t["previous"], "Mã loại ở lượt tiếp nhận mới nhất"])
        out.append(["Đã phân loại", types["classified"], "", ""])
        out.append(["Chưa phân loại", types["unclassified"], "", "Không có mã loại"])
    reminders = summary.get("reminders")
    for point in (reminders or {}).get("points", []):
        tickets = "Không có lượt quét" if point["tickets"] is None else point["tickets"]
        out.append([f"Nhắc {point['at']}", tickets, "",
                    "Số ticket khác nhau đã ghi nhắc thành công"])
        out.append([f"Ghi nhắc lỗi {point['at']}", point["failed"], "", ""])
    appr = summary["approvals"]
    out.append(["Phiếu tự duyệt", appr["auto"], appr["previous"]["auto"],
                "Đã duyệt bởi luật tự duyệt; kỳ theo thời điểm quyết"])
    out.append(["Phiếu người duyệt", appr["human"], appr["previous"]["human"],
                "Các phiếu đã duyệt / từ chối còn lại; không tính phiếu huỷ"])
    return out


# ── the two files ────────────────────────────────────────────────────────────

def screen_sheets(snap: Snapshot) -> dict[str, list[dict]]:
    """The three list sheets of the whole-screen file (current + previous with "Kỳ")."""
    tickets = snap.tickets or {}
    return {
        TICKET_SHEET: [*_labelled(tickets.get("current", []), "current"),
                       *_labelled(tickets.get("previous", []), "previous")],
        REMINDER_SHEET: _labelled(snap.reminders.rows if snap.reminders else [], None),
        APPROVAL_SHEET: [*_labelled(snap.approvals["current"], "current"),
                         *_labelled(snap.approvals["previous"], "previous")]}


def screen_workbook(snap: Snapshot, summary: dict[str, Any]) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows per sheet)`` of the whole screen; raises :class:`ExportTooLarge`."""
    sheets = screen_sheets(snap)
    counts = _check(sheets)
    workbook = tabular.new_workbook()
    overview = workbook.active
    overview.title = OVERVIEW_SHEET
    for line in _overview_rows(summary):
        overview.append([safe_text(v) if isinstance(v, str) else v for v in line])
    columns = {TICKET_SHEET: TICKET_COLUMNS, REMINDER_SHEET: REMINDER_COLUMNS,
               APPROVAL_SHEET: APPROVAL_COLUMNS}
    for name, rows in sheets.items():
        _sheet(workbook, name, columns[name], rows)
    return tabular.workbook_bytes(workbook), counts


def list_workbook(metric: str, period: str, rows: list[dict]) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, rows per sheet)`` of ONE list (every row, not one page)."""
    name, columns = LIST_SHEETS[metric]
    labelled = _labelled(rows, period)
    counts = _check({name: labelled})
    workbook = tabular.new_workbook()
    _sheet(workbook, name, columns, labelled, first=True)
    return tabular.workbook_bytes(workbook), counts


__all__ = ["APPROVAL_SHEET", "ExportTooLarge", "LIST_SHEETS", "MAX_ROWS", "MEDIA_TYPE",
           "OVERVIEW_SHEET", "REMINDER_SHEET", "TICKET_SHEET", "cell", "list_workbook",
           "screen_sheets", "screen_workbook"]
