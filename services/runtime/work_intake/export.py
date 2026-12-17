"""The team's export of the register — ``xlsx`` / ``csv`` / ``json`` (spec work-intake R-13,
T-11; mirrors ``feedback/export.py``).

:func:`collect` reads the rows the manage filter matched (``listing.export_rows``, capped:
over :data:`MAX_ROWS` ⇒ :class:`ExportTooLarge` with the total — never a silent cut) and
their active files; the rest is pure rendering:

* xlsx — "Phiếu" (one line per ticket: code, tenant, mode, title, status, lane,
  submitter, PIC, teacher, hours/month, go-live, the 15 Phiếu 6 RÕ fields, duplicate
  level, ``duplicate_of``, portal link), "Các bước" (one line per step; the step's link
  as stored — REDACTED at write time by ``links``, D20/D27 — rebuilt by ``links.export``,
  in full, as text, never a hyperlink), "Tệp" (one line per active file; "Link đầu vào" =
  the stored, redacted source link through ``links.export``, as text; "Link tải" = the
  authenticated BFF download route, never presigned, never the object key) and
  "Tổng hợp" (counts from THE SAME rows);
* csv — sheet "Phiếu", UTF-8 with BOM;
* json — ``WorkIntakeDetail`` per ticket without ``events``.

Every text cell goes through the ONE spreadsheet guard ``cell_safety.safe_text`` (a value
starting with ``= + - @``, TAB or CR gets ``'``); hyperlinks are http(s) only
(``tabular_export.hyperlink``).
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Iterable

from services.runtime.report_delivery import tabular_export as tabular
from services.runtime.report_delivery.cell_safety import safe_text

from . import WorkIntakeValidationError, six_ro
from . import links as _links
from . import story as _story
from .listing import as_json, attachments_of, count_rows, export_rows
from .store import _askback, assemble

FORMATS = ("xlsx", "csv", "json")
MAX_ROWS = 5_000
TICKET_SHEET, STEP_SHEET, FILE_SHEET, SUMMARY_SHEET = "Phiếu", "Các bước", "Tệp", "Tổng hợp"
MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8", "json": "application/json",
}

#: Header → row key of sheet "Phiếu"; the 15 fields follow in form order.
COLUMNS: tuple[tuple[str, str], ...] = (
    ("Mã", "code"), ("Tenant", "tenant"), ("Nơi làm", "mode"), ("Tiêu đề", "title"),
    ("Trạng thái", "status"), ("Làn", "lane"), ("Người gửi", "submitter_sub"),
    ("PIC", "pic"), ("Người dạy", "teacher"), ("Giờ/tháng", "hours"),
    ("Ngày chạy mong muốn", "go_live"), ("Gửi lúc", "submitted_at"),
    *((six_ro.LABELS[f], f"ro:{f}") for f in six_ro.FIELD_IDS),
    ("Mức trùng", "duplicate"), ("Trùng với", "duplicate_of"), ("Liên kết", "link"),
)
STEP_COLUMNS: tuple[tuple[str, str], ...] = (
    ("Mã", "code"), ("Bước", "index"), ("Làm ở đâu", "where"), ("Hệ thống", "system_name"),
    ("Link", "access_link"), ("Thao tác", "actions"), ("Xong bước có gì", "have_after"),
)
FILE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("Mã", "code"), ("Bước", "step_key"), ("Vai trò", "role"), ("Tên tệp", "file_name"),
    ("Định dạng", "content_type"), ("Dung lượng (byte)", "size_bytes"),
    ("Tải lên lúc", "created_at"), ("Link đầu vào", "source_link"), ("Link tải", "url"),
)


class ExportTooLarge(WorkIntakeValidationError):
    """More rows than :data:`MAX_ROWS` (422 with ``detail = {total, max_rows}``)."""


def ticket_url(base: str, intake_id: str) -> str:
    return f"{base}/work-intake/manage/{intake_id}"


def file_url(base: str, intake_id: str, attachment_id: str) -> str:
    """The portal's own authenticated download path (session / Bearer + the read rule)."""
    return f"{base}/bff/api/work-intake/{intake_id}/attachments/{attachment_id}"


def collect(store, *, base_url: str = "", **filter_args: Any) -> tuple[list[dict], list[dict]]:
    """``(rows, files)`` of the filtered tickets; over the cap ⇒ :class:`ExportTooLarge`."""
    rows = export_rows(store, max_rows=MAX_ROWS, **filter_args)
    if len(rows) > MAX_ROWS:
        total = count_rows(store, **filter_args)
        raise ExportTooLarge(f"{total} phiếu vượt trần {MAX_ROWS} — hãy lọc hẹp hơn",
                             detail={"total": total, "max_rows": MAX_ROWS})
    base = (base_url or "").rstrip("/")
    files = attachments_of(store, [r["intake_id"] for r in rows])
    for f in files:
        f["url"] = file_url(base, f["intake_id"], f["attachment_id"])
    for r in rows:
        r["link"] = ticket_url(base, r["intake_id"])
    return rows, files


def _files_of(files: list[dict], intake_id: str) -> list[dict]:
    return [f for f in files if f["intake_id"] == intake_id]


def ticket_line(row: dict, files: list[dict]) -> dict:
    """One "Phiếu" line (values not yet guarded)."""
    story = as_json(row["story"], {})
    own = _files_of(files, row["intake_id"])
    form = six_ro.project(title=row["title"], mode=row["workplace_mode"], story=story,
                          askback=_askback(row), files=own,
                          overrides=as_json(row.get("six_ro_overrides"), {}))
    check = as_json(row.get("duplicate_check"), None) or {}
    hours = _story.hours_per_month(story)
    line = {
        "code": row.get("code"), "tenant": row.get("tenant_name") or row["tenant_id"],
        "mode": _story.workplace_label(row["workplace_mode"], row.get("workplace_chain_name"),
                                       _story.chain_of(row) != row["tenant_id"]),
        "title": row["title"], "status": row["status"], "lane": row.get("lane"),
        "submitter_sub": row["submitter_sub"],
        "pic": " / ".join(p for p in (story.get("pic_name"), row.get("pic_sub")) if p),
        "teacher": " / ".join(p for p in (story.get("teacher_name"), row.get("teacher_sub"))
                              if p),
        "hours": round(hours, 2) if hours is not None else None,
        "go_live": (story.get("go_live") or {}).get("date"),
        "submitted_at": row.get("submitted_at"),
        "duplicate": "unavailable" if check.get("status") == "unavailable" else check.get("level"),
        "duplicate_of": row.get("duplicate_of"), "link": row.get("link"),
    }
    line.update({f"ro:{f['field_id']}": f["value"] for f in form["fields"]})
    return line


def step_lines(row: dict) -> list[dict]:
    story = as_json(row["story"], {})
    return [{"code": row.get("code"), "index": i, "where": _story.where_label(s),
             "system_name": s.get("system_name"),
             "access_link": _links.export(s.get("access_link")),
             "actions": "\n".join(_story.actions(s)), "have_after": s.get("have_after")}
            for i, s in enumerate(story.get("steps") or [], 1)]


def cell(row: dict, key: str) -> Any:
    """Numbers stay numbers, timestamps become business-local text, the rest guarded."""
    value = row.get(key)
    if value is None:
        return ""
    if key in ("submitted_at", "created_at"):
        local = tabular.local_time(value)
        return local.strftime("%Y-%m-%d %H:%M") if local else ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return safe_text(str(value))


def summary(lines: Iterable[dict]) -> list[tuple[str, list[tuple[str, int]]]]:
    lines = list(lines)
    out = [("Tổng số phiếu", [("", len(lines))])]
    for title, key in (("Theo trạng thái", "status"), ("Theo làn", "lane"),
                       ("Theo tenant", "tenant"), ("Theo nơi làm", "mode"),
                       ("Theo mức trùng", "duplicate")):
        counts = Counter(str(x.get(key) or "") for x in lines)
        out.append((title, sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))))
    return out


def render(rows: list[dict], files: list[dict], fmt: str) -> bytes:
    if fmt not in FORMATS:
        raise WorkIntakeValidationError(f"format phải là một trong {FORMATS}")
    if fmt == "json":
        details = [assemble(r, _files_of(files, r["intake_id"]), events=None,
                            expired=int(r.get("expired_attachments") or 0)) for r in rows]
        return json.dumps(details, ensure_ascii=False, default=str).encode("utf-8")
    lines = [ticket_line(r, files) for r in rows]
    if fmt == "csv":
        return tabular.csv_bytes(COLUMNS, lines, cell)
    codes = {r["intake_id"]: r.get("code") for r in rows}
    book = tabular.new_workbook()
    tabular.append_sheet(book, TICKET_SHEET, COLUMNS, lines, cell, links=("link",), first=True)
    tabular.append_sheet(book, STEP_SHEET, STEP_COLUMNS,
                         [s for r in rows for s in step_lines(r)], cell)
    tabular.append_sheet(book, FILE_SHEET, FILE_COLUMNS,
                         [{**f, "code": codes.get(f["intake_id"]),
                           "source_link": _links.export(f.get("source_link"))} for f in files],
                         cell,
                         links=("url",))
    totals = book.create_sheet(SUMMARY_SHEET)
    for title, counts in summary(lines):
        totals.append([title])
        for key, n in counts:
            totals.append([safe_text(key), n])
        totals.append([])
    return tabular.workbook_bytes(book)


__all__ = ["COLUMNS", "ExportTooLarge", "FILE_COLUMNS", "FORMATS", "MAX_ROWS", "MEDIA_TYPES",
           "STEP_COLUMNS", "cell", "collect", "file_url", "render", "step_lines", "summary",
           "ticket_line", "ticket_url"]
