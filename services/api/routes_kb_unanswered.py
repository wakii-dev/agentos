"""Unanswered-question backlog — list + export (spec ``kb-quality-wave-2`` R-26a).

Registered DIRECTLY in ``app.py`` (``app.include_router(routes_kb_unanswered.router)``)
and WITHOUT the ``/api`` prefix — the ingress rewrites ``/api(/|$)(.*)`` → ``/$2``
(rules.md §5.6). It is deliberately NOT also a sub-router of
:mod:`services.api.routes_kb_admin`, where ``GET /kb/unanswered`` used to live:
registering one path twice puts two entries in the OpenAPI schema and lets a
later divergence be resolved silently by whichever was registered first.

==============================  ==========  =====================================
``GET /kb/unanswered``          kb.admin    backlog list + filters (was in
                                            ``routes_kb_admin``, behaviour kept)
``GET /kb/unanswered/export``   kb.admin    the SAME filtered rows as ``xlsx``/``csv``
``GET /kb/unanswered/groups``   kb.admin    R-2: rows per day × cause group
``GET /kb/unanswered/{id}/      kb.admin    R-1: that row's stored diagnosis (trace)
diagnosis``
==============================  ==========  =====================================

**Department scope (v2 R-37, OQ-15).** Cấp 1 / Cấp 2 see their departments' categories
plus "chưa phân loại" (no category / no owner, ``department_slug: null``); admin sees all.
In SQL (``knowledge.read_scope``) for the list, its ``total`` and the export alike.

**Why the SELECT lives in the API layer.** ``kb_answer_store`` is the single DOOR
for ``kb_unanswered`` *writes* (``log_unanswered``) and keeps its own unfiltered
``list_unanswered`` for the runtime/cascade tests; the filtered read lives in
``_kb_unanswered_db`` (split at this file's 400-LOC budget), beside the other
API-layer KB readers (``_kb_docs_db``, ``_kb_categories_db``, ``_kb_faq_db``). There
is still exactly ONE writer and ONE filtered reader; the two read dialects are a
documented debt (handoff §Ledger) to fold back behind the runtime door later.

**Export safety (rules.md §6.5 / §8.6 "output artifact").** Every STRING cell
whose first character is a spreadsheet formula trigger (``= + - @`` or a leading
tab/CR) is prefixed with ``'`` so Excel/Sheets/LibreOffice render it as literal
text instead of executing it (OWASP CSV Injection / DDE). The backlog carries
``question_redacted`` — text an EMPLOYEE typed into chat — so it is untrusted by
construction. Same trigger set and same ``'`` prefix as the report exporter
(``services/runtime/report_delivery/renderers.py``), and ``xlsx`` needs it just as
much as ``csv``: openpyxl types a bare ``"=1+1"`` string as a FORMULA (verified,
``data_type == 'f'``), while ``"'=1+1"`` stays text (``'s'``).
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response

from . import _kb_db as kbdb
from . import _kb_read_scope as read_scope_http
from . import _kb_unanswered_db as backlog_db
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_unanswered")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

_TZ = backlog_db.TZ

#: ``?format=`` vocabulary. Shipped in the 422 body so the screen never has to
#: re-spell it.
EXPORT_FORMATS = ("xlsx", "csv")

#: Hard ceiling on ONE export. A download that streams the whole table is an
#: availability risk (and an un-openable file); a SILENT truncation is worse — the
#: BU would work a list it believes is complete. Over the cap the request FAILS
#: LOUD with the matched count and the remedy (narrow the date range), which is
#: resolvable by the admin on the spot (rules.md §0 invariant 4).
EXPORT_MAX_ROWS = 5_000

#: Longest ``?reason=`` accepted. The codes are produced by the cascade
#: (``no_retrieval_hits``, ``router_out_of_scope``, …) and the column has NO DB
#: CHECK, so the filter deliberately does not validate against a hardcoded
#: vocabulary — a second copy of that list in the API would drift the day a tier
#: adds a reason. The list endpoint returns the reasons PRESENT instead
#: (``reasons``), so the screen builds its dropdown from data (rules.md §3: the
#: vocabulary is data, not code).
REASON_MAX_CHARS = 120

#: ``GET /kb/unanswered/groups?days=`` bounds: the default is the two weeks the tab
#: charts; the ceiling keeps the scan on the (tenant, group, created_at) index cheap.
GROUP_DAYS_DEFAULT, GROUP_DAYS_MAX = 14, 90

#: Export header → row key. Vietnamese because the file is sent to a HUMAN (the
#: document owner), ordered the way the tab reads.
_EXPORT_COLUMNS = (
    ("ID", "id"),
    ("Câu hỏi (đã ẩn thông tin cá nhân)", "question_redacted"),
    ("Lý do không trả lời được", "reason"),
    ("Dừng ở tầng", "stopped_at_tier"),
    ("Điểm căn cứ cao nhất", "top_score"),
    ("Danh mục", "category_label"),
    ("Thời điểm hỏi", "created_at"),
    ("Đã xử lý lúc", "resolved_at"),
)

#: OWASP CSV-injection / DDE triggers — a spreadsheet executes any cell whose text
#: starts with one of these. Leading tab/CR are included because some parsers treat
#: them as a formula lead-in.
_FORMULA_TRIGGERS = frozenset("=+-@\t\r")

#: C0 control characters openpyxl refuses to write (``IllegalCharacterError``),
#: i.e. everything below 0x20 except tab / LF / CR. Stripped rather than raised on:
#: one odd byte pasted into chat must not 500 the whole export.
_ILLEGAL = {c: None for c in range(0x20) if c not in (0x09, 0x0A, 0x0D)}


def _window(date_from: str | None, date_to: str | None) -> tuple[date | None, date | None]:
    """Parse + sanity-check the ``?date_from=``/``?date_to=`` window (422 on bad input).

    An inverted window is rejected rather than silently swapped: it is always a
    client/user mistake, and quietly "fixing" it would show a list nobody asked for.
    """
    start = kbdb.as_date(date_from, "date_from")
    end = kbdb.as_date(date_to, "date_to")
    if start and end and end < start:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"date_to": "phải lớn hơn hoặc bằng date_from"},
        })
    return start, end


def _checked_reason(reason: str | None) -> str | None:
    if reason is not None and len(reason) > REASON_MAX_CHARS:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"reason": f"tối đa {REASON_MAX_CHARS} ký tự"},
        })
    return reason


def _checked_group(group: str | None) -> str | None:
    """``?group=`` must be a code of the R-2 rules vocabulary (422 otherwise): unlike
    ``reason`` the vocabulary IS data the API can read (``kb_unanswered_groups``)."""
    from services.runtime.ai import kb_unanswered_groups

    if group is not None and group not in kb_unanswered_groups.group_codes():
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"group": f"chỉ nhận {list(kb_unanswered_groups.group_codes())}"},
        })
    return group


# ── GET /kb/unanswered ───────────────────────────────────────────────────────


@router.get("/kb/unanswered")
async def list_unanswered(
    limit: int = kbdb.LIST_LIMIT, include_resolved: bool = False,
    date_from: str | None = None, date_to: str | None = None,
    reason: str | None = None, category_id: int | None = None, group: str | None = None,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Backlog of refused questions — the "add a document" worklist (R-07, R-26a).

    Moved here from ``routes_kb_admin`` unchanged: same path, same permission, same
    ``unanswered`` key, same 7 row fields, same default/ceiling on ``limit``, same
    newest-first order. R-26a ADDS the ``date_from``/``date_to``/``reason``/
    ``category_id`` filters, ``category_id``+``category_label`` on each row, and the
    ``total``/``reasons`` the screen needs to drive its filters and to warn before
    an over-large export. kb-learning-loop R-2 adds ``?group=`` and
    ``diagnosis_group``/``diagnosis_version`` on each row.
    """
    tenant_id = tenant_of(p)
    start, end = _window(date_from, date_to)
    page = kbdb.clamp_limit(limit)
    with kbdb.kb_connection() as conn:
        where, params = backlog_db.filters(
            tenant_id, include_resolved=include_resolved, date_from=start, date_to=end,
            reason=_checked_reason(reason), category_id=category_id,
            departments=read_scope_http.scope(conn, p), group=_checked_group(group))
        rows = backlog_db.rows(conn, where, params, limit=page)
        return {"unanswered": rows, "count": len(rows),
                "total": backlog_db.total(conn, where, params), "limit": page,
                "reasons": backlog_db.reasons(conn, tenant_id)}


# ── GET /kb/unanswered/groups + /kb/unanswered/{id}/diagnosis (R-1/R-2) ──────


@router.get("/kb/unanswered/groups")
async def unanswered_groups(
    days: int = GROUP_DAYS_DEFAULT, include_resolved: bool = True,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Backlog rows per business day × cause group over the last ``days`` days
    (today included, Asia/Ho_Chi_Minh), under the SAME department scope as the list.

    Resolved rows count by default: the chart answers "what failed, when", which a
    later fix does not undo. ``groups`` is the rules vocabulary (code + label, display
    order) and ``version`` the rules version, so the screen renders labels from data.
    """
    from services.runtime.ai import kb_unanswered_groups

    if not 1 <= days <= GROUP_DAYS_MAX:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"days": f"từ 1 đến {GROUP_DAYS_MAX}"}})
    today = datetime.now(_TZ).date()
    since = today - timedelta(days=days - 1)
    with kbdb.kb_connection() as conn:
        where, params = backlog_db.filters(
            tenant_of(p), include_resolved=include_resolved, date_from=since,
            date_to=today, reason=None, category_id=None,
            departments=read_scope_http.scope(conn, p))
        counts = backlog_db.group_counts(conn, where, params)
    totals: dict[str, int] = {}
    for c in counts:
        key = c["group"] or "undiagnosed"
        totals[key] = totals.get(key, 0) + c["count"]
    return {"days": days, "since": since.isoformat(), "until": today.isoformat(),
            "version": kb_unanswered_groups.version(),
            "groups": kb_unanswered_groups.group_vocabulary(),
            "counts": counts, "totals": totals}


@router.get("/kb/unanswered/{row_id}/diagnosis")
async def unanswered_diagnosis(
    row_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """One backlog row's stored diagnosis (the turn's trace: ids, scores, enums —
    never question or passage text). 404 when the row is not visible to the caller
    (other tenant / other department) — same scope as the list."""
    with kbdb.kb_connection() as conn:
        where, params = backlog_db.filters(
            tenant_of(p), include_resolved=True, date_from=None, date_to=None,
            reason=None, category_id=None, departments=read_scope_http.scope(conn, p))
        row = backlog_db.diagnosis_row(conn, row_id, where, params)
    if row is None:
        raise HTTPException(404, {"error": "NOT_FOUND", "id": row_id})
    return row


# ── GET /kb/unanswered/export ────────────────────────────────────────────────


def _safe_text(value: str) -> str:
    """One untrusted string → a cell a spreadsheet will never execute."""
    text = value.translate(_ILLEGAL)
    return f"'{text}" if text[:1] in _FORMULA_TRIGGERS else text


def _cell(row: dict[str, Any], key: str) -> Any:
    """Project one row field onto its export cell.

    Numbers pass through as numbers (not an injection vector, and the BU sorts on
    them); timestamps become business-local text — openpyxl CANNOT write a
    tz-aware ``datetime`` at all, so this is a correctness requirement, not
    formatting; everything else is text run through :func:`_safe_text`.
    """
    value = row.get(key)
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(_TZ).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return _safe_text(str(value))


def _csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    """UTF-8 **with BOM** — Excel on Windows otherwise reads Vietnamese as mojibake."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow([header for header, _ in _EXPORT_COLUMNS])
    for row in rows:
        writer.writerow([_cell(row, key) for _, key in _EXPORT_COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def _xlsx_bytes(rows: list[dict[str, Any]]) -> bytes:
    """One sheet, header row + the matched rows.

    A plain (not ``write_only``) workbook: the export is capped at
    :data:`EXPORT_MAX_ROWS`, which a normal workbook holds comfortably, and it
    keeps the writer free of the optional ``lxml`` fast path.
    """
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Cau chua tra loi"  # ASCII: a sheet name is a machine label
    sheet.append([header for header, _ in _EXPORT_COLUMNS])
    for row in rows:
        sheet.append([_cell(row, key) for _, key in _EXPORT_COLUMNS])
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


_MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


@router.get("/kb/unanswered/export")
async def export_unanswered(
    format: str = "xlsx", include_resolved: bool = False,
    date_from: str | None = None, date_to: str | None = None,
    reason: str | None = None, category_id: int | None = None, group: str | None = None,
    p: Principal = Depends(require_permission("kb.admin")),
) -> Response:
    """The filtered backlog as a spreadsheet the BU can be sent (R-26a, triage #20).

    Same filters as :func:`list_unanswered`, same rows, same order — ONE predicate
    builder, so the file always matches the screen it was exported from.

    ``limit`` is deliberately NOT a parameter here: this is the whole matched set
    (up to :data:`EXPORT_MAX_ROWS`), not the screen's page. Forwarding the page
    size would silently hand the BU a worklist cut to 50 rows; the honest bound is
    the cap, which fails loud when exceeded.

    ``kb.admin`` only, like the list: the rows are other employees' questions, so
    the file is a KB-curation artifact and not something an ordinary reader may
    pull. The filename is generated ASCII (no caller input reaches the header, so
    ``Content-Disposition`` cannot be injected) and dated, so two exports do not
    overwrite each other in the recipient's downloads.
    """
    if format not in EXPORT_FORMATS:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"format": f"chỉ nhận {list(EXPORT_FORMATS)}"},
        })
    tenant_id = tenant_of(p)
    start, end = _window(date_from, date_to)
    with kbdb.kb_connection() as conn:
        where, params = backlog_db.filters(
            tenant_id, include_resolved=include_resolved, date_from=start, date_to=end,
            reason=_checked_reason(reason), category_id=category_id,
            departments=read_scope_http.scope(conn, p), group=_checked_group(group))
        total = backlog_db.total(conn, where, params)
        if total > EXPORT_MAX_ROWS:
            raise HTTPException(422, {
                "error": "BACKLOG_EXPORT_TOO_LARGE",
                "detail": f"{total} dòng vượt giới hạn {EXPORT_MAX_ROWS} dòng/lần xuất",
                "message_vi": (f"Có {total} câu khớp bộ lọc, vượt giới hạn "
                               f"{EXPORT_MAX_ROWS} câu mỗi lần xuất. Hãy thu hẹp "
                               "khoảng ngày (date_from / date_to) rồi xuất lại."),
                "total": total, "max_rows": EXPORT_MAX_ROWS,
            })
        rows = backlog_db.rows(conn, where, params, limit=EXPORT_MAX_ROWS)
    body = _xlsx_bytes(rows) if format == "xlsx" else _csv_bytes(rows)
    filename = f"kb-unanswered-{datetime.now(_TZ):%Y%m%d}.{format}"
    logger.info("kb unanswered export tenant=%s actor=%s format=%s rows=%d",
                tenant_id, p.username, format, len(rows))
    return Response(
        content=body, media_type=_MEDIA_TYPES[format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control": "no-store"},
    )


__all__ = ["EXPORT_FORMATS", "EXPORT_MAX_ROWS", "GROUP_DAYS_DEFAULT", "GROUP_DAYS_MAX",
           "REASON_MAX_CHARS", "router"]
