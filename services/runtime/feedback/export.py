"""The AI team's report export — ``xlsx`` (sheets "Báo cáo" + "Tổng hợp") / ``csv``
(spec platform-feedback R-22, R-23, AD-38…AD-40).

Pure rendering over the rows :func:`.listing.export_rows` read: no DB, no HTTP. The
"Tổng hợp" counts are computed from THE SAME rows as the detail sheet (no second
query), so the two sheets always agree.

What a row carries (R-22): code, tenant, created/updated (business-local time),
category, severity, status, the reporter's domains, the reporter, the route from the
redacted context, the redacted description, the count of stored files, ``jira_key``,
the portal link ``<portal>/feedback/{feedback_id}`` and (R-26) one link per active file
``<portal>/bff/api/feedback/{feedback_id}/attachments/{attachment_id}`` — the same
authenticated download route the portal uses (login / Bearer + the read rule), never a
presigned URL or object key; xlsx adds sheet "Tệp đính kèm" (one line per file).
``<portal>`` = ``AGENTOS_PORTAL_PUBLIC_URL``; unset ⇒ links stay site-relative. Every text cell goes through the ONE spreadsheet guard
(``report_delivery.cell_safety.safe_text``): a formula trigger gets ``'``.
"""
from __future__ import annotations

import csv
import io
from collections import Counter
from datetime import datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from services.runtime.report_delivery.cell_safety import safe_text

#: ``?format=`` vocabulary.
FORMATS = ("xlsx", "csv")
#: Hard ceiling on one export: over it the request fails loud with the matched count
#: (never a silent truncation — the team would work a list it believes complete).
MAX_ROWS = 5_000
#: Timestamps are rendered in the business time zone (openpyxl cannot write tz-aware).
BUSINESS_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DETAIL_SHEET = "Báo cáo"
SUMMARY_SHEET = "Tổng hợp"
FILES_SHEET = "Tệp đính kèm"
#: Header → attachment key of sheet "Tệp đính kèm" (R-26).
FILE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("Mã báo cáo", "code"), ("Tên tệp", "file_name"), ("Loại tệp", "kind"),
    ("Định dạng", "content_type"), ("Dung lượng (byte)", "size_bytes"),
    ("Tải lên lúc", "created_at"), ("Link tải", "url"),
)
NO_DOMAIN = "(không có mảng)"

#: Header → row key (Vietnamese: the file is read by people).
COLUMNS: tuple[tuple[str, str], ...] = (
    ("Mã", "code"),
    ("Tenant", "tenant_id"),
    ("Tạo lúc", "created_at"),
    ("Cập nhật lúc", "updated_at"),
    ("Loại", "category"),
    ("Mức độ", "severity"),
    ("Trạng thái", "status"),
    ("Mảng người báo", "reporter_domains"),
    ("Người báo", "reporter_sub"),
    ("Màn hình", "route"),
    ("Mô tả (đã che thông tin cá nhân)", "description"),
    ("Số tệp", "attachment_count"),
    ("Jira", "jira_key"),
    ("Liên kết", "link"),
    ("Link tệp", "attachment_links"),
)

MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def _local(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone(BUSINESS_TZ) if value.tzinfo else value
    if isinstance(value, str) and value:
        return _local(datetime.fromisoformat(value))
    return None


def report_url(base_url: str, feedback_id: str) -> str:
    return f"{base_url}/feedback/{feedback_id}"


def attachment_url(base_url: str, feedback_id: str, attachment_id: str) -> str:
    """The portal's own authenticated download path (BFF → ``GET /feedback/{id}/
    attachments/{att}``): still needs a session / Bearer and passes the read rule."""
    return f"{base_url}/bff/api/feedback/{feedback_id}/attachments/{attachment_id}"


def with_links(rows: list[dict], attachments: list[dict], base_url: str
               ) -> tuple[list[dict], list[dict]]:
    """Rows + files enriched with absolute links (R-26). ``base_url`` = the portal's
    public origin; empty ⇒ site-relative links (still resolvable on the portal)."""
    base = (base_url or "").rstrip("/")
    codes = {r["feedback_id"]: r.get("code") for r in rows}
    files = [{**a, "code": codes.get(a["feedback_id"], ""),
              "url": attachment_url(base, a["feedback_id"], a["attachment_id"])}
             for a in attachments if a["feedback_id"] in codes]
    by_report: dict[str, list[str]] = {}
    for f in files:
        by_report.setdefault(f["feedback_id"], []).append(f["url"])
    # "Số tệp" counts the SAME files the links list (one read, the two never disagree).
    out = [{**r, "link": report_url(base, r["feedback_id"]),
            "attachment_count": len(by_report.get(r["feedback_id"], [])),
            "attachment_links": "\n".join(by_report.get(r["feedback_id"], []))}
           for r in rows]
    return out, files


def _value(row: dict, key: str) -> Any:
    if key == "link":
        return row.get("link") or report_url("", row["feedback_id"])
    if key == "reporter_domains":
        return ", ".join(row.get("reporter_domains") or [])
    return row.get(key)


def cell(row: dict, key: str) -> Any:
    """One row field → its export cell: numbers stay numbers, timestamps become
    business-local text, every other value is guarded text."""
    value = _value(row, key)
    if value is None:
        return ""
    if key in ("created_at", "updated_at"):
        local = _local(value)
        return local.strftime("%Y-%m-%d %H:%M") if local else ""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return safe_text(str(value))


def iso_week(value: Any) -> str:
    """``YYYY-Www`` of the business-local creation date (ISO 8601 week)."""
    local = _local(value)
    if local is None:
        return ""
    year, week, _ = local.isocalendar()
    return f"{year}-W{week:02d}"


def summary(rows: Iterable[dict]) -> list[tuple[str, list[tuple[str, int]]]]:
    """Counts by status, category, severity, domain, tenant and ISO week — from the
    exported rows only. A report in two domains counts once in each; a report with no
    domain counts under :data:`NO_DOMAIN`."""
    rows = list(rows)
    by: dict[str, Counter] = {k: Counter() for k in
                              ("status", "category", "severity", "domain", "tenant", "week")}
    for row in rows:
        by["status"][row.get("status") or ""] += 1
        by["category"][row.get("category") or ""] += 1
        by["severity"][row.get("severity") or ""] += 1
        by["tenant"][row.get("tenant_id") or ""] += 1
        by["week"][iso_week(row.get("created_at"))] += 1
        for domain in (row.get("reporter_domains") or [NO_DOMAIN]):
            by["domain"][domain] += 1
    titles = (("Theo trạng thái", "status"), ("Theo loại", "category"),
              ("Theo mức độ", "severity"), ("Theo mảng người báo", "domain"),
              ("Theo tenant", "tenant"), ("Theo tuần tạo (ISO)", "week"))
    out = [("Tổng số báo cáo", [("", len(rows))])]
    for title, key in titles:
        ordered = sorted(by[key].items()) if key == "week" else \
            sorted(by[key].items(), key=lambda kv: (-kv[1], kv[0]))
        out.append((title, ordered))
    return out


def csv_bytes(rows: list[dict]) -> bytes:
    """Detail rows only; UTF-8 with BOM (Excel on Windows reads Vietnamese right)."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow([header for header, _ in COLUMNS])
    for row in rows:
        writer.writerow([cell(row, key) for _, key in COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def _hyperlink(ws, column: int, url_key: str, rows: list[dict]) -> None:
    """Make column ``column`` clickable (row 2.. = ``rows``); text stays the URL."""
    for i, row in enumerate(rows, start=2):
        url = row.get(url_key)
        if url and url.startswith(("https://", "http://")):
            ws.cell(row=i, column=column).hyperlink = url


def xlsx_bytes(rows: list[dict], files: list[dict] | None = None) -> bytes:
    """Sheets "Báo cáo" (one line per report), "Tệp đính kèm" (one line per active
    file, clickable link — R-26) and "Tổng hợp" (R-23)."""
    from openpyxl import Workbook

    workbook = Workbook()
    detail = workbook.active
    detail.title = DETAIL_SHEET
    detail.append([header for header, _ in COLUMNS])
    for row in rows:
        detail.append([cell(row, key) for _, key in COLUMNS])
    _hyperlink(detail, [k for _, k in COLUMNS].index("link") + 1, "link", rows)
    sheet = workbook.create_sheet(FILES_SHEET)
    sheet.append([header for header, _ in FILE_COLUMNS])
    for f in files or []:
        sheet.append([cell(f, key) for _, key in FILE_COLUMNS])
    _hyperlink(sheet, len(FILE_COLUMNS), "url", files or [])
    totals = workbook.create_sheet(SUMMARY_SHEET)
    for title, counts in summary(rows):
        totals.append([title])
        for key, n in counts:
            totals.append([safe_text(str(key)), n])
        totals.append([])
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def render(rows: list[dict], fmt: str, files: list[dict] | None = None) -> bytes:
    return xlsx_bytes(rows, files) if fmt == "xlsx" else csv_bytes(rows)


__all__ = ["BUSINESS_TZ", "COLUMNS", "DETAIL_SHEET", "FILES_SHEET", "FILE_COLUMNS", "FORMATS",
           "MAX_ROWS", "MEDIA_TYPES", "NO_DOMAIN", "SUMMARY_SHEET", "attachment_url", "cell",
           "csv_bytes", "iso_week", "render", "report_url", "summary", "with_links",
           "xlsx_bytes"]
