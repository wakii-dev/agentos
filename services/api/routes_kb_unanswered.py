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
==============================  ==========  =====================================

**Department scope (v2 R-37, OQ-15).** Cấp 1 / Cấp 2 see their departments' categories
plus "chưa phân loại" (no category / no owner, ``department_slug: null``); admin sees all.
In SQL (``knowledge.read_scope``) for the list, its ``total`` and the export alike.

**Why the SELECT lives in the API layer.** ``kb_answer_store`` is the single DOOR
for ``kb_unanswered`` *writes* (``log_unanswered``) and keeps its own unfiltered
``list_unanswered`` for the runtime/cascade tests — that module is owned by
another slice this stage, so the filtered read + the export projection are here,
beside the other API-layer KB readers (``_kb_docs_db``, ``_kb_categories_db``,
``_kb_faq_db``). There is still exactly ONE writer and ONE filtered reader; the
two read dialects are a documented debt (handoff §Ledger) to fold back behind the
runtime door in a later batch, not a second write path.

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
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response

from . import _kb_db as kbdb
from . import _kb_read_scope as read_scope_http
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_unanswered")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: Business timezone for the date filter and the rendered timestamps. The rows are
#: ``TIMESTAMPTZ`` (UTC); an admin picking "ngày 16/10" means the Vietnamese
#: business day, so the comparison folds to that calendar — not the server's.
#: Module-level like every other consumer of this constant in the repo
#: (``runtime/store.py``, ``runtime/metrics/rollup.py``), not an env var: it is the
#: company's operating calendar, not deployment configuration.
_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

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

#: Row shape of the list + the export source. ``category_label`` is resolved here
#: so neither the screen nor the spreadsheet has to join the catalog itself.
#: v2: ``department_slug`` (``None`` = "chưa phân loại", OQ-15) and the FAQ created
#: from the question (R-52 "Đã tạo VB-…-Fnnn · trạng thái"; newest when several).
_COLUMNS = (
    "u.id, u.question_redacted, u.reason, u.stopped_at_tier, u.top_score, "
    "u.created_at, u.resolved_at, u.category_id, cat.label AS category_label, "
    "nullif(cat.owner_department_slug, '') AS department_slug, "
    "nf.id AS created_faq_id, nf.status AS created_faq_status, "
    "nf.display_seq AS created_faq_seq, nf.document_code AS created_faq_document_code"
)
_FROM = "FROM kb_unanswered u LEFT JOIN kb_category cat ON cat.id = u.category_id"
_CREATED_FAQ = (
    " LEFT JOIN LATERAL (SELECT f.id, f.status, f.display_seq, "
    "d.display_code AS document_code FROM kb_faq f "
    "LEFT JOIN kb_document d ON d.id = f.source_document_id "
    "WHERE f.tenant_id = u.tenant_id AND f.source_unanswered_id = u.id "
    "ORDER BY f.id DESC LIMIT 1) nf ON TRUE")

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


def _filters(
    tenant_id: str, *, include_resolved: bool, date_from: date | None,
    date_to: date | None, reason: str | None, category_id: int | None,
    departments: frozenset[str] | None,
) -> tuple[str, dict[str, Any]]:
    """``(WHERE …, params)`` shared by the page read, its ``total`` and the export.

    ONE builder on purpose: an export whose predicate drifted from the list's
    would hand the BU a file that does not match the screen it was exported from
    — the silent-wrong a boundary must refuse (rules.md §0).

    Every filter is optional and ANDs. ``category_id`` is NOT validated against
    the catalog: an ARCHIVED category is a legitimate thing to filter by (old rows
    stay filed under it), and an id that does not exist simply matches nothing.
    """
    from services.runtime.knowledge import read_scope

    clauses = [
        "u.tenant_id = %(tenant)s",
        # v2 R-37 / OQ-15: own departments + "chưa phân loại" (no category / no owner).
        read_scope.predicate("cat.owner_department_slug"),
        "(%(reason)s::text IS NULL OR u.reason = %(reason)s::text)",
        "(%(category)s::bigint IS NULL OR u.category_id = %(category)s::bigint)",
        # Both bounds INCLUSIVE, compared on the business calendar day.
        "(%(date_from)s::date IS NULL "
        "OR (u.created_at AT TIME ZONE %(tz)s)::date >= %(date_from)s::date)",
        "(%(date_to)s::date IS NULL "
        "OR (u.created_at AT TIME ZONE %(tz)s)::date <= %(date_to)s::date)",
    ]
    if not include_resolved:
        clauses.append("u.resolved_at IS NULL")
    needle = (reason or "").strip() or None
    params: dict[str, Any] = {
        "tenant": tenant_id, "reason": needle,
        "category": int(category_id) if category_id else None,
        "date_from": date_from, "date_to": date_to, "tz": str(_TZ),
        "depts": read_scope.bind(departments),
    }
    return " AND ".join(clauses), params


def _rows(conn: Any, where: str, params: dict[str, Any], *, limit: int) -> list[dict]:
    """One bounded page of the backlog, newest first.

    ``id`` is the tie-break so the order is TOTAL: rows written inside one
    transaction share ``created_at``, and without it Postgres may re-order equal
    keys between the list query and the export query.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLUMNS} {_FROM}{_CREATED_FAQ} WHERE {where} "
            "ORDER BY u.created_at DESC, u.id DESC LIMIT %(limit)s",
            {**params, "limit": limit},
        )
        return [_with_faq_code(dict(r)) for r in cur.fetchall()]


def _with_faq_code(row: dict[str, Any]) -> dict[str, Any]:
    """``created_faq_code`` = ``VB-…-Fnnn`` (``None`` until numbered / no FAQ)."""
    from services.runtime.knowledge.faq_review_state import faq_display_code

    row["created_faq_code"] = faq_display_code(row.pop("created_faq_document_code", None),
                                               row.pop("created_faq_seq", None))
    return row


def _total(conn: Any, where: str, params: dict[str, Any]) -> int:
    """How many rows match the SAME filters (what the export would contain)."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) AS total {_FROM} WHERE {where}", params)
        row = cur.fetchone()
    return int(row["total"]) if row else 0


def _reasons(conn: Any, tenant_id: str) -> list[str]:
    """Reason codes this tenant actually has — the screen's filter vocabulary.

    Deliberately NOT narrowed by the active filters: a dropdown offering only the
    values that survive the current filter would strand the admin on whatever they
    picked first, with no way back to the other reasons.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT reason FROM kb_unanswered WHERE tenant_id = %s "
            "ORDER BY reason",
            (tenant_id,),
        )
        return [str(r["reason"]) for r in cur.fetchall() if r["reason"]]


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


# ── GET /kb/unanswered ───────────────────────────────────────────────────────


@router.get("/kb/unanswered")
async def list_unanswered(
    limit: int = kbdb.LIST_LIMIT, include_resolved: bool = False,
    date_from: str | None = None, date_to: str | None = None,
    reason: str | None = None, category_id: int | None = None,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Backlog of refused questions — the "add a document" worklist (R-07, R-26a).

    Moved here from ``routes_kb_admin`` unchanged: same path, same permission, same
    ``unanswered`` key, same 7 row fields, same default/ceiling on ``limit``, same
    newest-first order. R-26a ADDS the ``date_from``/``date_to``/``reason``/
    ``category_id`` filters, ``category_id``+``category_label`` on each row, and the
    ``total``/``reasons`` the screen needs to drive its filters and to warn before
    an over-large export.
    """
    tenant_id = tenant_of(p)
    start, end = _window(date_from, date_to)
    page = kbdb.clamp_limit(limit)
    with kbdb.kb_connection() as conn:
        where, params = _filters(
            tenant_id, include_resolved=include_resolved, date_from=start, date_to=end,
            reason=_checked_reason(reason), category_id=category_id,
            departments=read_scope_http.scope(conn, p))
        rows = _rows(conn, where, params, limit=page)
        return {"unanswered": rows, "count": len(rows),
                "total": _total(conn, where, params), "limit": page,
                "reasons": _reasons(conn, tenant_id)}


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
    reason: str | None = None, category_id: int | None = None,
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
        where, params = _filters(
            tenant_id, include_resolved=include_resolved, date_from=start, date_to=end,
            reason=_checked_reason(reason), category_id=category_id,
            departments=read_scope_http.scope(conn, p))
        total = _total(conn, where, params)
        if total > EXPORT_MAX_ROWS:
            raise HTTPException(422, {
                "error": "BACKLOG_EXPORT_TOO_LARGE",
                "detail": f"{total} dòng vượt giới hạn {EXPORT_MAX_ROWS} dòng/lần xuất",
                "message_vi": (f"Có {total} câu khớp bộ lọc, vượt giới hạn "
                               f"{EXPORT_MAX_ROWS} câu mỗi lần xuất. Hãy thu hẹp "
                               "khoảng ngày (date_from / date_to) rồi xuất lại."),
                "total": total, "max_rows": EXPORT_MAX_ROWS,
            })
        rows = _rows(conn, where, params, limit=EXPORT_MAX_ROWS)
    body = _xlsx_bytes(rows) if format == "xlsx" else _csv_bytes(rows)
    filename = f"kb-unanswered-{datetime.now(_TZ):%Y%m%d}.{format}"
    logger.info("kb unanswered export tenant=%s actor=%s format=%s rows=%d",
                tenant_id, p.username, format, len(rows))
    return Response(
        content=body, media_type=_MEDIA_TYPES[format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Cache-Control": "no-store"},
    )


__all__ = ["EXPORT_FORMATS", "EXPORT_MAX_ROWS", "REASON_MAX_CHARS", "router"]
