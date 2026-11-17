"""The AI team's report export — ``xlsx`` (sheets "Báo cáo" + "Tổng hợp") / ``csv``
(spec platform-feedback R-22, R-23, AD-38…AD-40).

Pure rendering over the rows :func:`.listing.export_rows` read: no DB, no HTTP. The
"Tổng hợp" counts are computed from THE SAME rows as the detail sheet (no second
query), so the two sheets always agree.

What a row carries (R-22): code, tenant, created/updated (business-local time),
category, severity, status, the reporter's domains, the reporter, the route from the
redacted context, the redacted description, the count of stored files, ``jira_key``
and the portal path ``/feedback/{feedback_id}``. Never a file, object key or download
URL. Every text cell goes through the ONE spreadsheet guard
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


def _value(row: dict, key: str) -> Any:
    if key == "link":
        return f"/feedback/{row['feedback_id']}"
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


def xlsx_bytes(rows: list[dict]) -> bytes:
    """Sheet "Báo cáo" (one line per report) + sheet "Tổng hợp" (R-23)."""
    from openpyxl import Workbook

    workbook = Workbook()
    detail = workbook.active
    detail.title = DETAIL_SHEET
    detail.append([header for header, _ in COLUMNS])
    for row in rows:
        detail.append([cell(row, key) for _, key in COLUMNS])
    totals = workbook.create_sheet(SUMMARY_SHEET)
    for title, counts in summary(rows):
        totals.append([title])
        for key, n in counts:
            totals.append([safe_text(str(key)), n])
        totals.append([])
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def render(rows: list[dict], fmt: str) -> bytes:
    return xlsx_bytes(rows) if fmt == "xlsx" else csv_bytes(rows)


__all__ = ["BUSINESS_TZ", "COLUMNS", "DETAIL_SHEET", "FORMATS", "MAX_ROWS", "MEDIA_TYPES",
           "NO_DOMAIN", "SUMMARY_SHEET", "cell", "csv_bytes", "iso_week", "render",
           "summary", "xlsx_bytes"]
