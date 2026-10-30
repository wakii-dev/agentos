"""Backlog READ SQL for ``routes_kb_unanswered`` (R-26a + kb-learning-loop R-1/R-2).

Split out of the routes module when it reached its 400-LOC budget (same precedent as
``_kb_docs_db``): ONE predicate builder (:func:`filters`) serves the list, its
``total``, the export, the group counts and the per-row diagnosis read, so none of
them can drift from the screen they back (rules §0 invariant 4). ``kb_answer_store``
stays the single WRITER of ``kb_unanswered`` (``log_unanswered``, then
``kb_unanswered_diagnosis.record``); this module only reads.

Every query is parameterized and tenant-scoped by the verified ``chain`` claim, and
department-scoped through ``knowledge.read_scope`` (v2 R-37, OQ-15).
"""
from __future__ import annotations

from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

#: Business timezone for the date filter and the rendered timestamps. The rows are
#: ``TIMESTAMPTZ`` (UTC); an admin picking "ngày 16/10" means the Vietnamese
#: business day, so the comparison folds to that calendar — not the server's.
#: Module-level like every other consumer of this constant in the repo
#: (``runtime/store.py``, ``runtime/metrics/rollup.py``), not an env var: it is the
#: company's operating calendar, not deployment configuration.
TZ = ZoneInfo("Asia/Ho_Chi_Minh")

#: Row shape of the list + the export source. ``category_label`` is resolved here
#: so neither the screen nor the spreadsheet has to join the catalog itself.
#: v2: ``department_slug`` (``None`` = "chưa phân loại", OQ-15) and the FAQ created
#: from the question (R-52 "Đã tạo VB-…-Fnnn · trạng thái"; newest when several).
#: kb-learning-loop R-2: ``diagnosis_group`` / ``diagnosis_version`` (the full
#: ``diagnosis`` JSON is read per row, :func:`diagnosis_row` — a 500-row page of
#: traces would be megabytes nobody looks at).
COLUMNS = (
    "u.id, u.question_redacted, u.reason, u.stopped_at_tier, u.top_score, "
    "u.created_at, u.resolved_at, u.category_id, cat.label AS category_label, "
    "nullif(cat.owner_department_slug, '') AS department_slug, "
    "nf.id AS created_faq_id, nf.status AS created_faq_status, "
    "nf.display_seq AS created_faq_seq, nf.document_code AS created_faq_document_code, "
    "u.diagnosis_group, u.diagnosis_version"
)
FROM = "FROM kb_unanswered u LEFT JOIN kb_category cat ON cat.id = u.category_id"
_CREATED_FAQ = (
    " LEFT JOIN LATERAL (SELECT f.id, f.status, f.display_seq, "
    "d.display_code AS document_code FROM kb_faq f "
    "LEFT JOIN kb_document d ON d.id = f.source_document_id "
    "WHERE f.tenant_id = u.tenant_id AND f.source_unanswered_id = u.id "
    "ORDER BY f.id DESC LIMIT 1) nf ON TRUE")


def filters(
    tenant_id: str, *, include_resolved: bool, date_from: date | None,
    date_to: date | None, reason: str | None, category_id: int | None,
    departments: frozenset[str] | None, group: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """``(WHERE …, params)`` shared by every backlog read.

    ONE builder on purpose: an export whose predicate drifted from the list's
    would hand the BU a file that does not match the screen it was exported from
    — the silent-wrong a boundary must refuse (rules.md §0).

    Every filter is optional and ANDs. ``category_id`` is NOT validated against
    the catalog: an ARCHIVED category is a legitimate thing to filter by (old rows
    stay filed under it), and an id that does not exist simply matches nothing.
    ``group`` is the R-2 cause group (validated by the route against the rules
    vocabulary).
    """
    from services.runtime.knowledge import read_scope

    clauses = [
        "u.tenant_id = %(tenant)s",
        # v2 R-37 / OQ-15: own departments + "chưa phân loại" (no category / no owner).
        read_scope.predicate("cat.owner_department_slug"),
        "(%(reason)s::text IS NULL OR u.reason = %(reason)s::text)",
        "(%(category)s::bigint IS NULL OR u.category_id = %(category)s::bigint)",
        "(%(group)s::text IS NULL OR u.diagnosis_group = %(group)s::text)",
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
        "group": (group or "").strip() or None,
        "date_from": date_from, "date_to": date_to, "tz": str(TZ),
        "depts": read_scope.bind(departments),
    }
    return " AND ".join(clauses), params


def rows(conn: Any, where: str, params: dict[str, Any], *, limit: int) -> list[dict]:
    """One bounded page of the backlog, newest first.

    ``id`` is the tie-break so the order is TOTAL: rows written inside one
    transaction share ``created_at``, and without it Postgres may re-order equal
    keys between the list query and the export query.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {COLUMNS} {FROM}{_CREATED_FAQ} WHERE {where} "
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


def total(conn: Any, where: str, params: dict[str, Any]) -> int:
    """How many rows match the SAME filters (what the export would contain)."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) AS total {FROM} WHERE {where}", params)
        row = cur.fetchone()
    return int(row["total"]) if row else 0


def reasons(conn: Any, tenant_id: str) -> list[str]:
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


def group_counts(conn: Any, where: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """``[{day, group, count}]`` — rows per business day × cause group, oldest day
    first. ``group`` is ``None`` for rows written before the diagnosis existed (or
    whose diagnosis write failed) — reported, never silently folded into a group."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (u.created_at AT TIME ZONE %(tz)s)::date AS day, "
            "u.diagnosis_group AS grp, count(*) AS n "
            f"{FROM} WHERE {where} GROUP BY 1, 2 ORDER BY 1, 2 NULLS LAST", params)
        return [{"day": r["day"].isoformat(), "group": r["grp"], "count": int(r["n"])}
                for r in cur.fetchall()]


def diagnosis_row(conn: Any, row_id: int, where: str,
                  params: dict[str, Any]) -> dict[str, Any] | None:
    """One row's stored diagnosis, under the SAME scope as the list (else ``None``)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT u.id, u.reason, u.stopped_at_tier, u.created_at, u.diagnosis, "
            f"u.diagnosis_group, u.diagnosis_version {FROM} "
            f"WHERE {where} AND u.id = %(row_id)s", {**params, "row_id": int(row_id)})
        row = cur.fetchone()
    return dict(row) if row else None


__all__ = ["COLUMNS", "FROM", "TZ", "diagnosis_row", "filters", "group_counts",
           "reasons", "rows", "total"]
