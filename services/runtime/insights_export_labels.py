"""Wording, columns and file names of the ticket dashboard's Excel files (spec
insights-ticket-dashboard §Design 5) — pure data, no openpyxl.

The titles and the "how it is counted" sentences of a one-list file mirror
``services/ui-v2/src/components/insights/drawerMeta.ts`` (what the drawer said is what the file
says); the status wording mirrors ``OverviewPanel.messages.ts``. The two files share the
period / date format so a person reads the same range in both.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import insights_tickets_enrich as en
from .insights_tickets import FAILED_SUFFIX, UNCLASSIFIED, Period
from .insights_tickets_timing import UNKNOWN

#: Row of the column headings of a one-list file: the header block (title, department, period,
#: how, total, export time) sits above it, then one blank row.
LIST_HEADER_ROW = 8
#: Row of "Tổng số dòng" in that header block (the "Không có dòng nào" note goes beside it).
LIST_TOTAL_ROW = 5
ZERO_ROWS_NOTE = "Không có dòng nào"

PERIOD_LABELS = {"current": "Kỳ này", "previous": "Kỳ trước"}
#: Added after the dates of a period that is still running (the "today" window).
NOT_FINISHED = " (ngày chưa hết)"
STATUS_LABELS = {
    "auto_done": "Trọn luồng", "rerun_done": "Chạy lại thành công", "manual_done": "Xử lý tay",
    "system_error": "Lỗi hệ thống", "needs_review": "AI chưa chắc",
    "running": "Đang chạy / chờ người", "unconcluded": "Chưa có kết luận"}
STATE_LABELS = {"succeeded": "Đã ghi nhắc", "failed": "Ghi nhắc lỗi", "approved": "Đã duyệt",
                "rejected": "Đã từ chối", **STATUS_LABELS}
KIND_LABELS = {"auto": "Tự duyệt", "human": "Người duyệt"}
#: The colour of a status cell: ok / warn / error / neutral (anything not listed is neutral).
TONES = {"auto_done": "ok", "rerun_done": "ok", "succeeded": "ok", "approved": "ok",
         "manual_done": "warn", "needs_review": "warn", "rejected": "warn",
         "system_error": "error", "failed": "error"}

HOW_ALL = ("Mỗi ticket tính một lần, vào kỳ có ngày tạo trên Jira; không đọc được ngày tạo "
           "thì vào kỳ có lần đầu hệ thống thấy nó.")
#: How each status group is counted (drawerMeta ``how-*``).
STATUS_HOW = {
    "auto_done": "Quy trình đã kết luận thành công và ticket chưa từng có dòng lỗi.",
    "rerun_done": "Dòng lỗi mới nhất đã được chạy lại và quy trình đã kết luận thành công.",
    "manual_done": "Dòng lỗi mới nhất đã được người xử lý tay.",
    "system_error": "Ticket đang có dòng lỗi mở do hệ thống hoặc công cụ.",
    "needs_review": "Ticket đang có dòng mở vì AI chưa chắc kết quả.",
    "running": "Ticket còn lượt chạy chưa kết thúc hoặc đang chờ người.",
    "unconcluded": "Không còn lượt chạy nào nhưng quy trình chưa có kết luận."}
HOW_AUTO = "Phiếu được duyệt mà người quyết là hệ thống, theo thời điểm quyết."
HOW_HUMAN = ("Phiếu do người duyệt hoặc từ chối, theo thời điểm quyết. "
             "Không tính phiếu đã huỷ.")
HOW_APPROVAL_ALL = ("Mọi phiếu đã duyệt hoặc từ chối, theo thời điểm quyết. "
                    "Không tính phiếu đã huỷ.")

# ── Jira status, Monitor, reason, worker time (spec §Design 9; R-16, R-17, R-19, R-20, R-21) ──
JIRA_UNREAD = "Không đọc được"
NO_MONITOR_LABEL = "Chưa gắn"
NO_WORKER_MOVE = "Chưa có Nhân viên số chuyển"
NO_CREATED = "Không rõ ngày tạo"
UNKNOWN_STATUS = "Không rõ trạng thái"
#: Said at the top of a list of tickets: what the "Kết quả" column is.
RESULT_NOTE = "Kết quả = kết quả xử lý của Nhân viên số."
#: A duration cell is a real number of days shown as hours:minutes (hours can pass 24).
DURATION_FORMAT = "[h]:mm"
REASON_LABELS = {
    "asking_requester": "Đang hỏi lại người yêu cầu",
    "no_handoff": "Chưa có quy trình cho loại yêu cầu",
    "no_conclusion_run": "Đã xử lý, chưa tới bước kết luận", "other": "Khác"}
REASON_HOW = {
    "asking_requester": "Lượt gần nhất của quy trình kết luận chỉ hỏi lại người yêu cầu và giữ "
                        "nguyên trạng thái.",
    "no_handoff": "Ticket không có lượt bàn giao sang quy trình xử lý nào.",
    "no_conclusion_run": "Quy trình xử lý đã chạy nhưng chưa có lượt nào của quy trình kết luận.",
    "other": "Các ticket chưa có kết luận còn lại."}
HOW_MONITOR = "Monitor ghi ở lần đọc ticket mới nhất của hệ thống."
HOW_JIRA = "Trạng thái Jira của ticket, đọc từ Jira lúc mở danh sách."
HOW_JIRA_UNREAD = "Ticket mà Jira không trả được trạng thái lúc đọc; không lấy trạng thái cũ."
HOW_TIMING_TOTAL = ("Ticket có ít nhất một lệnh chuyển trạng thái của Nhân viên số; thời gian tính từ "
                    "lần đầu hệ thống thấy ticket đến lần chuyển cuối.")
HOW_TIMING = ("Ticket Nhân viên số đã chuyển tới trạng thái này; thời gian tính từ lần đầu hệ thống "
              "thấy ticket đến lần Nhân viên số chuyển tới trạng thái đó lần đầu.")

# the extra blocks of the whole-screen file
SECTION_MONITOR = "Ticket theo Monitor"
NOTE_MONITOR = (f"{HOW_MONITOR} Mỗi Monitor một nhóm dòng: tổng ticket rồi số theo từng kết quả "
                "(kết quả không có ticket thì bỏ dòng). Ticket chưa có Monitor ghi \"Chưa gắn\".")
SECTION_JIRA = "Trạng thái Jira"
SECTION_TIMING = "Thời gian xử lý tự động"
NOTE_TIMING = ("Trung bình, từ lần đầu hệ thống thấy ticket đến lần Nhân viên số chuyển trạng thái, "
               "tính trên các ticket Nhân viên số đã chuyển; ticket người tự chuyển không tính. "
               "Thời gian ghi giờ:phút.")
SECTION_REASONS = "Lý do chưa có kết luận"
NOTE_REASONS = "Các lý do cộng lại bằng số ticket của nhóm \"Chưa có kết luận\"."
NO_WORKER_TICKETS = "Chưa có ticket nào do Nhân viên số chuyển trạng thái."


def status_name(status: Any) -> str:
    """A Jira status for a person (``unknown`` = no list named the target of that move)."""
    return UNKNOWN_STATUS if status == UNKNOWN else str(status)


@dataclass(frozen=True)
class Col:
    """One column of a list table: heading, row key, width (characters) and kind
    (``text`` | ``wrap`` | ``dt`` | ``dur`` | ``status``); ``link`` = the row key holding its URL."""

    header: str
    key: str
    width: int
    kind: str = "text"
    link: str | None = None


#: Widths (characters): the title is the long text of a row so it is wide; the run id is only a
#: reference, so it wraps in a narrow column.
TITLE_WIDTH, RUN_WIDTH = 64, 24

TICKET_COLUMNS = (
    Col("Mã ticket", "ticket_key", 16, link="ticket_url"),
    Col("Tiêu đề", "title", TITLE_WIDTH, "wrap"),
    Col("Dự án", "project", 10), Col("Loại yêu cầu", "request_type", 16),
    Col("Trạng thái Jira", "jira_label", 18), Col("Monitor", "monitor_label", 22, "wrap"),
    Col("Ngày tạo", "created_at", 18, "dt"),
    Col("Kết quả", "state_label", 24, "status"), Col("Lý do", "reason_label", 26, "wrap"),
    Col("Lần đầu thấy", "at", 18, "dt"),
    Col("Nguyên nhân lỗi", "reason_code", 24, "wrap"), Col("Bước lỗi", "step", 22, "wrap"),
    Col("Quy trình", "workflow_name", 30, "wrap"), Col("Ca làm", "run_id", RUN_WIDTH, "wrap"))
#: Added right after "Lần đầu thấy" when the department declares ``transitions`` (R-21); a column
#: "Tới <status>" per status found in the data follows them (:func:`to_column`).
TIMING_COLUMNS = (
    Col("Thời gian xử lý tự động (tổng)", "worker_total", 18, "dur"),
    Col("Trạng thái Nhân viên số chuyển tới", "worker_last", 24, "wrap"),
    Col("Trong đó chờ duyệt", "worker_wait", 18, "dur"))
#: Row key of the column "Tới <status>": this prefix + the status.
TO_PREFIX = "to:"
#: No "Ngày / giờ" column: the header block ("Mốc nhắc") and "Giờ nhắc" already say it.
REMINDER_COLUMNS = (
    Col("Giờ nhắc", "at", 18, "dt"),
    Col("Mã ticket", "ticket_key", 16, link="ticket_url"),
    Col("Tiêu đề", "title", TITLE_WIDTH, "wrap"),
    Col("Kết quả", "state_label", 18, "status"), Col("Mã lỗi", "reason_code", 24, "wrap"),
    Col("Ca làm", "run_id", RUN_WIDTH, "wrap"))
APPROVAL_COLUMNS = (
    Col("Mã phiếu", "approval_id", 38), Col("Quy trình", "workflow_name", 30, "wrap"),
    Col("Bước", "step", 22, "wrap"), Col("Kết quả", "state_label", 16, "status"),
    Col("Tự duyệt / người duyệt", "kind_label", 22), Col("Người quyết", "decided_by", 22),
    Col("Thời điểm", "at", 18, "dt"),
    Col("Mã ticket", "ticket_key", 16, link="ticket_url"),
    Col("Tiêu đề ticket", "title", TITLE_WIDTH, "wrap"),
    Col("Ca làm", "run_id", RUN_WIDTH, "wrap"))


def tone_of(state: Any) -> str:
    return TONES.get(str(state), "neutral")


def to_column(status: str) -> Col:
    """The column of the first time the digital worker moved a ticket to ``status`` (hours:minutes)."""
    return Col(f"Tới {status_name(status)}", f"{TO_PREFIX}{status}", 18, "dur")


# ── dates ────────────────────────────────────────────────────────────────────

def fmt_date(day: date) -> str:
    return f"{day:%d/%m/%Y}"


def date_range(first: date, last: date) -> str:
    """``16/12/2026 – 17/12/2026``; a one-day period reads as that one day."""
    return fmt_date(first) if first == last else f"{fmt_date(first)} – {fmt_date(last)}"


def bucket_text(bucket: str) -> str:
    """A reminder point (``2026-12-16`` or ``2026-12-16T12:00``) as ``16/12/2026`` / with hour."""
    text = fmt_date(date.fromisoformat(bucket[:10]))
    return f"{text} {bucket[11:16]}" if len(bucket) > 10 else text


def bucket_short(bucket: str) -> str:
    """The same point as a SHORT axis label: ``16/12`` for a day, ``12:00`` for an hour."""
    if len(bucket) > 10:
        return bucket[11:16]
    return f"{date.fromisoformat(bucket[:10]):%d/%m}"


def type_label(code: Any, name: Any) -> str:
    """A request type for a person: the name alone when it already holds the code (any case),
    ``code - name`` otherwise, the code alone when it has no name."""
    code, name = str(code or ""), str(name or "").strip()
    if not name:
        return code
    return name if code.casefold() in name.casefold() else f"{code} - {name}"


@dataclass(frozen=True)
class Span:
    """The period a one-list file covers: the label cell ("Kỳ này" / "Kỳ trước" / "Mốc nhắc"),
    first / last day, the dates for the value cell of the header."""

    label: str
    first: date
    last: date
    text: str
    point: str = ""


def list_span(metric: str, value: str, period: str, p: Period) -> Span:
    """The span of a list: the period (``p``), or for a reminder list the day (or day + hour)
    of its point; ``value`` is already validated by ``insights_tickets.check_value``."""
    if metric == "reminder":
        bucket = value.removesuffix(FAILED_SUFFIX)
        day = date.fromisoformat(bucket[:10])
        text = fmt_date(day)   # a daily point is ONE date, not "d – d"
        if len(bucket) > 10:
            text = f"{fmt_date(day)} {bucket[11:16]} – {fmt_date(day)} {bucket[11:13]}:59"
        return Span("Mốc nhắc", day, day, text, bucket_text(bucket))
    text = date_range(p.first, p.last)
    if p.hourly and period == "current":
        text += NOT_FINISHED
    return Span(PERIOD_LABELS[period], p.first, p.last, text)


def _extra_title_how(metric: str, value: str) -> tuple[str, str]:
    """``(list name, how)`` of the lists of §Design 9: Monitor, Jira status, worker time, reason."""
    if metric == "monitor":
        name, state = en.split_monitor(value)
        who = "chưa gắn Monitor" if name is None else f"Monitor {name}"
        if state is None:
            return f"Ticket {who}", HOW_MONITOR
        return f"Ticket {who}: {STATUS_LABELS[state]}", f"{HOW_MONITOR} {STATUS_HOW[state]}"
    if metric == "jira_status":
        if value == en.UNREAD:
            return "Ticket chưa đọc được trạng thái Jira", HOW_JIRA_UNREAD
        return f"Ticket ở trạng thái Jira {value}", HOW_JIRA
    if metric == "timing":
        if value == en.TIMING_TOTAL:
            return "Ticket Nhân viên số đã chuyển trạng thái", HOW_TIMING_TOTAL
        return f"Ticket Nhân viên số đã chuyển tới {status_name(value)}", HOW_TIMING
    return f"Chưa có kết luận: {REASON_LABELS[value]}", REASON_HOW[value]


def list_title_how(metric: str, value: str, point: str) -> tuple[str, str]:
    """``(list name, how it is counted)`` of one list — the drawer's title and sentence."""
    if metric in en.METRICS:
        return _extra_title_how(metric, value)
    if metric == "status":
        if value in STATUS_LABELS:
            return f"Ticket: {STATUS_LABELS[value]}", STATUS_HOW[value]
        return "Ticket tiếp nhận", HOW_ALL
    if metric == "project":
        return (f"Ticket dự án {value}",
                f"Ticket có mã bắt đầu bằng {value}-, tính vào kỳ có ngày tạo trên Jira.")
    if metric == "request_type":
        if value == UNCLASSIFIED:
            return ("Ticket chưa phân loại",
                    "Lượt tiếp nhận mới nhất của ticket không có mã loại.")
        return (f"Ticket loại {value}", f"Ticket có mã loại {value} ở lượt tiếp nhận mới nhất.")
    if metric == "reminder":
        if value.endswith(FAILED_SUFFIX):
            return f"Lần ghi nhắc lỗi {point}", "Các lần ghi nhắc bị lỗi ở mốc này."
        return (f"Ticket được nhắc {point}",
                "Mỗi ticket khác nhau đã được ghi nhắc thành công ở mốc này, tính một lần.")
    by_value = {"auto": ("Phiếu tự duyệt", HOW_AUTO), "human": ("Phiếu người duyệt", HOW_HUMAN)}
    return by_value.get(value, ("Phiếu đã quyết", HOW_APPROVAL_ALL))


# ── file names ───────────────────────────────────────────────────────────────

def kebab(text: str) -> str:
    """``text`` as kebab-case ASCII (accents dropped, ``đ`` → ``d``); never empty."""
    plain = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    ascii_only = plain.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-") or "x"


def filename(kind: str, department: str, first: date, last: date) -> str:
    """``<department>-<overview|status|project|request-type|reminder|approval>-
    <YYYYMMDD>-<YYYYMMDD>.xlsx`` — the two days are the first and last of what the file covers."""
    return f"{kebab(department)}-{kebab(kind)}-{first:%Y%m%d}-{last:%Y%m%d}.xlsx"


__all__ = [
    "APPROVAL_COLUMNS", "Col", "DURATION_FORMAT", "HOW_APPROVAL_ALL", "HOW_ALL", "HOW_AUTO",
    "HOW_HUMAN", "HOW_JIRA", "HOW_MONITOR", "HOW_TIMING", "JIRA_UNREAD", "KIND_LABELS",
    "LIST_HEADER_ROW", "LIST_TOTAL_ROW", "NOT_FINISHED", "NOTE_MONITOR", "NOTE_REASONS",
    "NOTE_TIMING", "NO_WORKER_MOVE", "NO_WORKER_TICKETS", "NO_CREATED", "NO_MONITOR_LABEL",
    "PERIOD_LABELS", "REASON_HOW", "REASON_LABELS", "REMINDER_COLUMNS", "RESULT_NOTE",
    "RUN_WIDTH", "SECTION_JIRA", "SECTION_MONITOR", "SECTION_REASONS", "SECTION_TIMING",
    "STATE_LABELS", "STATUS_HOW", "STATUS_LABELS", "Span", "TICKET_COLUMNS", "TIMING_COLUMNS",
    "TITLE_WIDTH", "TO_PREFIX", "TONES", "UNKNOWN_STATUS", "ZERO_ROWS_NOTE", "bucket_short",
    "bucket_text", "date_range", "filename", "fmt_date", "kebab", "list_span", "list_title_how",
    "status_name", "to_column", "tone_of", "type_label",
]
