"""KB data access for the API layer (spec T-6).

Keeps the KB route files inside the 400-LOC budget and keeps the connection
handling in ONE place. Every query is parameterized and tenant-scoped; the tenant
comes from ``auth.tenant_of`` (the verified ``chain`` claim), never from a body
or query parameter.

Conversation / message / unanswered SQL is deliberately NOT duplicated here — it
is imported from ``services.runtime.ai.kb_answer_store``, the same module the
answer cascade writes through, so the two cannot drift into different dialects of
the same tables.
"""
from __future__ import annotations

import json
import logging
import re
from contextlib import contextmanager
from datetime import date
from typing import Any, Iterator, Sequence

from fastapi import HTTPException

logger = logging.getLogger("agentos.api.kb")

#: Collection used when an upload does not name one (matches the ingest activity).
DEFAULT_COLLECTION = "policy"
LIST_LIMIT = 100
#: Hard ceiling for any ``?limit=`` on a KB admin list (ADR-0007 bounded admin
#: pagination): a query parameter must not be able to ask for the whole table.
MAX_LIST_LIMIT = 500


def clamp_limit(limit: Any, *, maximum: int = MAX_LIST_LIMIT) -> int:
    """``limit`` coerced into ``1..maximum`` (bad input → the default page size)."""
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, maximum))


@contextmanager
def kb_connection() -> Iterator[Any]:
    """A pooled, ``dict_row`` DB connection for a KB request.

    Reuses ``Store._conn`` — the repo's single pooled door (commit on clean exit,
    rollback on error, connection always returned). Opening a bare
    ``psycopg.connect`` per request (as some older helpers do) leaks a connection
    on every call and bypasses the pool.
    """
    from .app import get_store

    with get_store()._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        yield conn


def as_date(value: Any, field: str) -> date | None:
    """Parse an ISO ``YYYY-MM-DD`` form field; empty → ``None``; bad → 422."""
    if value in (None, "", "null"):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {field: "phải theo định dạng YYYY-MM-DD"},
        })


def parse_json_field(raw: Any, field: str, *, default: Any = None) -> Any:
    """Parse a JSON-encoded multipart field; bad JSON → 422 (never a silent {})."""
    if raw in (None, ""):
        return default
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {field: "không phải JSON hợp lệ"},
        })


# ── collections ──────────────────────────────────────────────────────────────


def list_collections(conn: Any, tenant_id: str) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id, c.name, c.source_type, c.created_at, "
            "       (SELECT count(*) FROM kb_document d "
            "          WHERE d.collection_id = c.id AND d.status = 'ready') AS ready_count "
            "FROM kb_collection c WHERE c.tenant_id = %s ORDER BY c.name",
            (tenant_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def create_collection(
    conn: Any, tenant_id: str, name: str, *, source_type: str = "manual",
) -> dict[str, Any]:
    """Idempotent create (``UNIQUE(tenant_id, name)``) — returns the row."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_collection (tenant_id, name, source_type) VALUES (%s, %s, %s) "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
            "RETURNING id, name, source_type, created_at",
            (tenant_id, name, source_type),
        )
        row = dict(cur.fetchone())
    conn.commit()
    return row


# ── documents ────────────────────────────────────────────────────────────────

# Document READ SQL (projection, search/filters, extracted content, dependents) lives
# in ``_kb_docs_db`` — this module hit its 500-LOC budget — and is re-exported here so
# every caller keeps using one door, ``kbdb.*``. Not a second access path: the writer
# below calls the same ``get_document``.
from ._kb_docs_db import (  # noqa: E402 — re-export, kept beside the section it replaces
    CONTENT_LIMIT,
    EFFECTIVE_FILTERS,
    assert_category_assignable,
    count_documents,
    document_audience_allows,
    document_dependents,
    document_sections,
    get_document,
    list_documents,
    processing_detail,
    visible_document,
)

# ``kb_category`` SQL (R-12) lives in ``_kb_categories_db``, re-exported for the same
# reason: one door. ``validate_slug`` is re-exported too — the route answers 422 from
# the SAME check the writer applies, so the two cannot disagree about a valid slug.
from ._kb_categories_db import (  # noqa: E402 — re-export
    CATEGORY_LIST_LIMIT,
    create_category,
    get_category,
    list_categories,
    update_category,
    validate_slug,
)


def document_by_object_key(
    conn: Any, tenant_id: str, object_key: str,
) -> dict[str, Any] | None:
    """Resolve the document an upload produced (GET /kb/jobs/{id})."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.status, d.error_code FROM kb_document d "
            "JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE d.object_key = %s AND col.tenant_id = %s ORDER BY d.id DESC LIMIT 1",
            (object_key, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


#: Statuses an admin may set directly. ``processing``/``ready``/``failed`` are
#: owned by the ingest pipeline; ``superseded`` is set by the supersede rule.
PATCHABLE_STATUSES = ("archived", "ready")

#: ``kb_document_external_url_chk`` restated for the API (AD-2/AD-7): only
#: ``http``/``https``, so the clickable-link renderer (R-14) can never be handed a
#: ``javascript:``/``data:`` URL. The DB CHECK stays the backstop — this exists so a
#: bad value is a 422 an admin can act on instead of a 500 from the constraint.
_EXTERNAL_URL_RE = re.compile(r"https?://\S", re.IGNORECASE)


def _lifecycle_touched(*, status: str | None, effective_to: date | None,
                       clear_effective_to: bool) -> bool:
    """Did THIS patch touch a field that decides whether the document is in service?

    Replaces the older ``_left_service`` predicate, which tried to answer the harder
    question "did this patch take it OUT of service" and therefore had to compare
    against the previous row and against ``CURRENT_DATE`` itself. The reconcile
    (:func:`~services.runtime.knowledge.faq_lifecycle.sync_for_document`) reads the
    document's state and decides live/not-live with the gate's own predicate, so all
    this has to do is notice that a lifecycle field was in the patch at all — and
    that makes the RETURN direction work too (spec kb-golden-90 R-1): restoring a
    document to ``ready`` now re-publishes what archiving retracted, which the old
    one-way predicate could not express.

    Idempotence is kept by the reconcile, not here: re-saving ``archived`` on an
    already-archived document retracts nothing a second time (only ``published`` rows
    are touched), so a double-click still leaves the journal honest.
    """
    return status is not None or effective_to is not None or clear_effective_to


def update_document(
    conn: Any,
    tenant_id: str,
    document_id: int,
    *,
    title: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    status: str | None = None,
    clear_effective_to: bool = False,
    audience: Sequence[dict[str, Any]] | None = None,
    scope_ids: Sequence[int] | None = None,
    allow_download: bool | None = None,
    category_id: int | None = None,
    clear_category: bool = False,
    external_url: str | None = None,
    clear_external_url: bool = False,
    actor: str = "system",
) -> dict[str, Any] | None:
    """Patch metadata / audience / applicability / download flag / category.

    Returns ``None`` when the document does not belong to this tenant, else
    ``{"retracted_faq_ids": [...], "retract_reason": str | None}`` — what the patch
    took out of service, so the route can tell the admin ("đã rút N câu hỏi đáp")
    instead of letting them discover it later on the FAQ screen.

    Audience and applicability are REPLACED wholesale when supplied (a partial
    merge would make "remove a group" impossible), and both are validated through
    the ingest normalisers so the API cannot write a shape ingest would reject.

    A ``status`` change on a document awaiting OCR review is REFUSED (409): only
    ``POST /kb/documents/{id}/ocr-review`` journals that decision (R-8).

    **The lifecycle of the document IS the lifecycle of what it derived** (R-2, #14;
    spec kb-golden-90 R-1): touching ``status`` or the effective window runs the ONE
    shared rule (:func:`~services.runtime.knowledge.faq_lifecycle.sync_for_document`)
    in the SAME transaction as the status write, so an FAQ can never keep reading
    ``published`` with a dead source document. In the writer, not the call site, for
    the reason the explicit-supersede path also moved into its writer (TD-0376).

    It now runs BOTH ways. Restoring a document to ``ready`` re-publishes the FAQ
    that the lifecycle itself retracted — re-verifying each answer against the
    current section text first, so this is the publish gate running, not a metadata
    side effect (the distinction the previous one-way comment here was protecting).
    A human retraction, a feedback retraction and a conflict retraction are never
    undone. Response keeps ``retracted_faq_ids`` only (FE ``kbDocTypes.ts`` pins it);
    archive/restore/recategorize land in ``kb_gate_log`` (``journal_admin_patch``). A
    lifecycle-managed document's dates / status: 409 ``USE_LIFECYCLE_ROUTE``.
    """
    from services.runtime.knowledge.doc_ingest import (
        OCR_REVIEW_STATUS, normalize_audience, normalize_scope_ids,
    )
    from services.runtime.knowledge.doc_lifecycle_journal import journal_admin_patch
    from services.runtime.knowledge.faq_lifecycle import sync_for_document
    from services.runtime.knowledge.supersede_cascade import RETRACT_REASON_NOT_LIVE

    current = get_document(conn, tenant_id, document_id)
    if current is None:
        return None
    if current.get("lifecycle_status") is not None and (
            status is not None or effective_from is not None or effective_to is not None
            or clear_effective_to):  # R-13 / BR-07 / BR-13: the lifecycle doors own these
        raise HTTPException(409, {"error": "USE_LIFECYCLE_ROUTE", "message_vi": (
            "Văn bản theo vòng đời: sửa ngày qua PATCH /kb/documents/{id}/dates, gỡ qua "
            "POST /kb/documents/{id}/remove.")})
    sets: list[str] = []
    params: list[Any] = []
    if title is not None:
        sets.append("title = %s")
        params.append(title)
    if effective_from is not None:
        sets.append("effective_from = %s")
        params.append(effective_from)
    if clear_effective_to:
        sets.append("effective_to = NULL")
    elif effective_to is not None:
        sets.append("effective_to = %s")
        params.append(effective_to)
    if allow_download is not None:
        sets.append("allow_download = %s")
        params.append(bool(allow_download))
    if clear_category:
        sets.append("category_id = NULL")
    elif category_id is not None:
        assert_category_assignable(conn, tenant_id, category_id)
        sets.append("category_id = %s")
        params.append(int(category_id))
    if clear_external_url:
        sets.append("external_url = NULL")
    elif external_url is not None:
        value = external_url.strip()
        if not _EXTERNAL_URL_RE.match(value):
            raise ValueError("external_url phải bắt đầu bằng http:// hoặc https://")
        sets.append("external_url = %s")
        params.append(value)
    if status is not None:
        if status not in PATCHABLE_STATUSES:
            raise HTTPException(422, {
                "error": "VALIDATION_ERROR",
                "fields": {"status": f"chỉ nhận {list(PATCHABLE_STATUSES)}"},
            })
        if str(current.get("status") or "") == OCR_REVIEW_STATUS:
            # R-8: the ONLY door out of `ocr_review` is POST …/ocr-review (the decision is
            # journalled in `kb_gate_log`; finding F-1). Fail loud, never ignore the field.
            raise HTTPException(409, {
                "error": "DOCUMENT_IN_OCR_REVIEW",
                "status": OCR_REVIEW_STATUS,
                "detail": (
                    f"Văn bản {document_id} đang chờ duyệt OCR — không đổi được trạng "
                    f"thái qua PATCH. Hãy dùng POST /kb/documents/{document_id}/"
                    "ocr-review để duyệt hoặc bỏ (quyết định phải được ghi nhật ký)."
                ),
            })
        sets.append("status = %s")
        params.append(status)
    with conn.cursor() as cur:
        if sets:
            cur.execute(
                f"UPDATE kb_document SET {', '.join(sets)}, updated_at = NOW() WHERE id = %s",
                (*params, int(document_id)),
            )
        if audience is not None:
            pairs = normalize_audience(audience)
            cur.execute("DELETE FROM kb_document_audience WHERE document_id = %s",
                        (int(document_id),))
            for kind, value in pairs:
                cur.execute(
                    "INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
                    "VALUES (%s, %s, %s, %s)", (int(document_id), tenant_id, kind, value),
                )
        if scope_ids is not None:
            ids = normalize_scope_ids(scope_ids)
            assert_scopes_visible(conn, tenant_id, ids)
            cur.execute(
                "DELETE FROM kb_applicability WHERE subject_kind = 'document' "
                "AND subject_id = %s", (int(document_id),),
            )
            for scope_id in ids:
                cur.execute(
                    "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, tenant_id) "
                    "VALUES ('document', %s, %s, %s)", (int(document_id), scope_id, tenant_id),
                )
    journal_admin_patch(conn, tenant_id, document_id, before=current, status=status,
                        category_id=category_id, clear_category=clear_category, actor=actor)
    retracted: list[int] = []
    reason: str | None = None
    if _lifecycle_touched(status=status, effective_to=effective_to,
                          clear_effective_to=clear_effective_to):
        reason = RETRACT_REASON_NOT_LIVE
        synced = sync_for_document(conn, int(document_id), tenant_id=tenant_id,
                                   reason=reason, actor=actor)
        retracted = synced["retracted"]
        logger.info("kb document lifecycle synced tenant=%s doc=%s actor=%s live=%s "
                    "faq_retracted=%s faq_restored=%s", tenant_id, document_id, actor,
                    synced["live"], retracted, synced["restored"])
    conn.commit()
    return {"retracted_faq_ids": retracted, "retract_reason": reason if retracted else None}


# ── scopes ───────────────────────────────────────────────────────────────────


def assert_scopes_visible(conn: Any, tenant_id: str, scope_ids: Sequence[int]) -> None:
    """Fail-closed: every scope must belong to this tenant (or be FRT-wide)."""
    ids = sorted({int(s) for s in scope_ids or ()})
    if not ids:
        return
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_scope WHERE id = ANY(%s::bigint[]) "
            "AND (tenant_id IS NULL OR tenant_id = %s)",
            (ids, tenant_id),
        )
        found = {int(r["id"]) for r in cur.fetchall()}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"scope_ids": f"phạm vi không hợp lệ: {missing}"},
        })


def list_scopes(conn: Any, tenant_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
    clause = "" if include_archived else " AND status = 'active'"
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id, business_unit, label, aliases, source_department_codes, "
            "       status, created_at, updated_at FROM kb_scope "
            f"WHERE (tenant_id IS NULL OR tenant_id = %s){clause} ORDER BY id",
            (tenant_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def create_scope(
    conn: Any,
    tenant_id: str,
    *,
    label: str,
    business_unit: str | None = None,
    aliases: Sequence[str] | None = None,
    source_department_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Create a scope in THIS tenant. FRT-wide rows (``tenant_id IS NULL``) are
    deliberately not creatable through the API — they are cross-tenant data."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label, aliases = EXCLUDED.aliases, "
            "    source_department_codes = EXCLUDED.source_department_codes, "
            "    updated_at = NOW() "
            "RETURNING id, tenant_id, business_unit, label, aliases, "
            "          source_department_codes, status",
            (tenant_id, business_unit or None, label,
             [str(a) for a in aliases or []],
             [str(c) for c in source_department_codes or []]),
        )
        row = dict(cur.fetchone())
    conn.commit()
    return row


def update_scope(
    conn: Any,
    tenant_id: str,
    scope_id: int,
    *,
    label: str | None = None,
    aliases: Sequence[str] | None = None,
    source_department_codes: Sequence[str] | None = None,
    status: str | None = None,
) -> bool:
    """Patch a scope owned by THIS tenant. FRT-wide rows are read-only here."""
    sets: list[str] = []
    params: list[Any] = []
    if label is not None:
        sets.append("label = %s")
        params.append(label)
    if aliases is not None:
        sets.append("aliases = %s")
        params.append([str(a) for a in aliases])
    if source_department_codes is not None:
        sets.append("source_department_codes = %s")
        params.append([str(c) for c in source_department_codes])
    if status is not None:
        if status not in ("active", "archived"):
            raise HTTPException(422, {
                "error": "VALIDATION_ERROR",
                "fields": {"status": "chỉ nhận 'active' hoặc 'archived'"},
            })
        sets.append("status = %s")
        params.append(status)
    if not sets:
        return get_scope(conn, tenant_id, scope_id) is not None
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_scope SET {', '.join(sets)}, updated_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (*params, int(scope_id), tenant_id),
        )
        updated = cur.rowcount
    conn.commit()
    return bool(updated)


def get_scope(conn: Any, tenant_id: str, scope_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id, business_unit, label, aliases, "
            "       source_department_codes, status FROM kb_scope "
            "WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
            (int(scope_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


# ── ingest jobs ──────────────────────────────────────────────────────────────

# The ``kb_ingest_job`` SQL lives in ``_kb_jobs_db`` (this module hit its 500-LOC
# budget) and is re-exported here so every caller keeps using one door, ``kbdb.*``.
from ._kb_jobs_db import (  # noqa: E402 — re-export, kept beside the section it replaces
    create_ingest_job,
    get_ingest_job,
    sync_ingest_job,
)

__all__ = [
    "CATEGORY_LIST_LIMIT", "CONTENT_LIMIT", "DEFAULT_COLLECTION",
    "EFFECTIVE_FILTERS", "LIST_LIMIT", "MAX_LIST_LIMIT", "PATCHABLE_STATUSES",
    "clamp_limit",
    "as_date", "assert_category_assignable", "assert_scopes_visible",
    "count_documents", "create_category", "create_collection",
    "create_ingest_job", "create_scope", "document_audience_allows",
    "document_by_object_key", "document_dependents", "document_sections",
    "get_category", "get_document", "get_ingest_job", "get_scope",
    "kb_connection", "list_categories", "list_collections", "list_documents",
    "list_scopes", "parse_json_field", "processing_detail", "sync_ingest_job",
    "update_category", "update_document", "update_scope", "validate_slug",
    "visible_document",
]
