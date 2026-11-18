"""Read side of ``platform_feedback`` lists — reporter, domain lead, triage, export
(spec platform-feedback R-9, R-19, R-22; AD-35, AD-40).

Split from :mod:`.store` (500-LOC budget). ``store`` re-exports every public name
here, so ``store.list_mine`` / ``store.SUMMARY_COLUMNS`` keep working.

ONE filter rule (:func:`filters`) for the triage queue, the domain-lead list and the
export, so the file the AI team downloads always matches the queue it filtered. Every
value is a bound parameter; the vocabulary is checked first (a bad value is a 422
naming the field, never a Postgres 500).
"""
from __future__ import annotations

import base64
from typing import Any, Iterable

from . import CATEGORIES, STATUSES, FeedbackValidationError

MAX_LIMIT = 200
DEFAULT_LIMIT = 50

#: ``platform_feedback`` columns of a list row — contract ``FeedbackSummary`` =
#: ``Feedback`` without ``context`` (up to 64 KiB each; review pass 1 finding 9).
SUMMARY_COLUMNS = ("feedback_id", "code", "tenant_id", "reporter_sub", "category",
                   "severity", "status", "description", "ai_category", "ai_summary",
                   "jira_key", "created_at", "updated_at")


def iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def require_enum(field: str, value: str | None, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise FeedbackValidationError(f"{field} không hợp lệ: {value!r} (cho phép: {allowed})")
    return value


def serialize_summary(row: Any) -> dict:
    """A ``platform_feedback`` row → contract ``FeedbackSummary`` (exact key set)."""
    data = dict(row)
    return {col: (iso(data[col]) if col in ("created_at", "updated_at") else data.get(col))
            for col in SUMMARY_COLUMNS}


def encode_cursor(row: dict) -> str:
    """Opaque keyset cursor over ``(created_at, feedback_id)``."""
    raw = f"{iso(row['created_at'])}|{row['feedback_id']}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Inverse of :func:`encode_cursor`; any malformed value is ONE 422."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        created_at, feedback_id = raw.rsplit("|", 1)
    except Exception as exc:  # noqa: BLE001 — every malformed cursor is the same 422
        raise FeedbackValidationError("cursor không hợp lệ") from exc
    return created_at, feedback_id


def filters(*, status: str | None = None, category: str | None = None,
            tenant_id: str | None = None) -> tuple[str, list]:
    """THE list filter (triage queue, domain list, export): ``(where, params)``."""
    where, params = "TRUE", []
    if status is not None:
        where += " AND status = %s"
        params.append(require_enum("status", status, STATUSES))
    if category is not None:
        where += " AND category = %s"
        params.append(require_enum("category", category, CATEGORIES))
    if tenant_id:
        where += " AND tenant_id = %s"
        params.append(tenant_id)
    return where, params


def _page(store, where: str, params: list, cursor: str | None, limit: int
          ) -> tuple[list[dict], str | None, bool]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    if cursor:
        created_at, last_id = decode_cursor(cursor)
        where += " AND (created_at, feedback_id) < (%s::timestamptz, %s)"
        params = [*params, created_at, last_id]
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT {', '.join(SUMMARY_COLUMNS)} FROM platform_feedback WHERE {where} "
               "ORDER BY created_at DESC, feedback_id DESC LIMIT %s",
            tuple([*params, limit + 1]))
    page = [dict(r) for r in rows]
    has_more = len(page) > limit
    page = page[:limit]
    next_cursor = encode_cursor(page[-1]) if has_more and page else None
    return [serialize_summary(r) for r in page], next_cursor, has_more


def list_mine(store, tenant_id: str, reporter_sub: str, *, cursor: str | None = None,
              limit: int = DEFAULT_LIMIT) -> tuple[list[dict], str | None, bool]:
    """The caller's own reports, newest first (contract ``FeedbackPage`` of
    ``FeedbackSummary`` — no ``context``)."""
    return _page(store, "tenant_id = %s AND reporter_sub = %s", [tenant_id, reporter_sub],
                 cursor, limit)


def list_triage(store, *, status: str | None = None, category: str | None = None,
                tenant_id: str | None = None, cursor: str | None = None,
                limit: int = DEFAULT_LIMIT) -> tuple[list[dict], str | None, bool]:
    """Every tenant's reports for the AI team, optionally filtered (summaries)."""
    where, params = filters(status=status, category=category, tenant_id=tenant_id)
    return _page(store, where, params, cursor, limit)


def list_domain(store, tenant_id: str, domains: Iterable[str], *,
                status: str | None = None, category: str | None = None,
                cursor: str | None = None, limit: int = DEFAULT_LIMIT
                ) -> tuple[list[dict], str | None, bool]:
    """A lead's view (R-19): reports of THIS tenant whose reporter was in one of
    ``domains`` at submit. No domain ⇒ an empty page — never a wider query."""
    wanted = sorted({d for d in domains if d})
    if not tenant_id or not wanted:
        filters(status=status, category=category)  # still a 422 on a bad filter value
        return [], None, False
    where, params = filters(status=status, category=category, tenant_id=tenant_id)
    where += " AND reporter_domains && %s::text[]"
    return _page(store, where, [*params, wanted], cursor, limit)


#: Columns of one export row (R-22): no ``context`` body, no object key / URL.
EXPORT_COLUMNS = ("feedback_id", "code", "tenant_id", "created_at", "updated_at",
                  "category", "severity", "status", "reporter_domains", "reporter_sub",
                  "description", "jira_key")


def export_rows(store, *, status: str | None = None, category: str | None = None,
                tenant_id: str | None = None, max_rows: int) -> list[dict]:
    """Up to ``max_rows + 1`` filtered rows, newest first, with ``route`` (from the
    redacted context) and the active ``attachment_count`` — the caller tells "over the
    cap" from the extra row (AD-40), never by a second query."""
    where, params = filters(status=status, category=category, tenant_id=tenant_id)
    cols = ", ".join(f"f.{c}" for c in EXPORT_COLUMNS)
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT {cols}, f.context->>'route' AS route, "
               "(SELECT count(*) FROM platform_feedback_attachments a "
               " WHERE a.feedback_id = f.feedback_id AND a.status = 'active') "
               "AS attachment_count "
               f"FROM platform_feedback f WHERE {where} "
               "ORDER BY f.created_at DESC, f.feedback_id DESC LIMIT %s",
            tuple([*params, int(max_rows) + 1]))
    return [dict(r) for r in rows]


#: Columns of one attachment line of the export (R-26): never the object key.
ATTACHMENT_EXPORT_COLUMNS = ("attachment_id", "feedback_id", "kind", "file_name",
                             "content_type", "size_bytes", "created_at")


def export_attachments(store, feedback_ids: list[str]) -> list[dict]:
    """The ACTIVE attachments of the exported reports (one query, oldest first per
    report) — the export turns each into an authenticated download link (R-26)."""
    if not feedback_ids:
        return []
    cols = ", ".join(ATTACHMENT_EXPORT_COLUMNS)
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT {cols} FROM platform_feedback_attachments "
               "WHERE feedback_id = ANY(%s) AND status = 'active' "
               "ORDER BY feedback_id, created_at, attachment_id", (list(feedback_ids),))
    return [dict(r) for r in rows]


def count_rows(store, *, status: str | None = None, category: str | None = None,
               tenant_id: str | None = None) -> int:
    """How many reports match :func:`filters` — only read to NAME the total when an
    export is over its cap (the 422 tells the AI team how far to narrow)."""
    where, params = filters(status=status, category=category, tenant_id=tenant_id)
    with store._conn() as c:
        row = store._fetchone(c, f"SELECT count(*) AS n FROM platform_feedback WHERE {where}",
                              tuple(params))
    return int(dict(row)["n"]) if row else 0


__all__ = [
    "ATTACHMENT_EXPORT_COLUMNS", "DEFAULT_LIMIT", "EXPORT_COLUMNS", "MAX_LIMIT", "SUMMARY_COLUMNS", "count_rows",
    "decode_cursor",
    "encode_cursor", "export_attachments", "export_rows", "filters", "iso", "list_domain", "list_mine",
    "list_triage", "require_enum", "serialize_summary",
]
