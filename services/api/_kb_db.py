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
from contextlib import contextmanager
from datetime import date
from typing import Any, Iterator, Sequence

from fastapi import HTTPException

logger = logging.getLogger("agentops.api.kb")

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

_DOC_COLS = (
    "d.id, d.doc_code, d.title, d.status, d.effective_from, d.effective_to, "
    "d.object_key, d.mime_type, d.error_code, d.owner_contact, d.supersedes_id, "
    "d.version, d.created_at, d.updated_at, col.name AS collection_name"
)

_DOC_EXTRAS = """
    (SELECT coalesce(json_agg(json_build_object('kind', a.kind, 'value', a.value)
                              ORDER BY a.kind, a.value), '[]'::json)
       FROM kb_document_audience a WHERE a.document_id = d.id) AS audience,
    (SELECT coalesce(json_agg(json_build_object('id', s.id, 'label', s.label)
                              ORDER BY s.id), '[]'::json)
       FROM kb_applicability ap JOIN kb_scope s ON s.id = ap.scope_id
      WHERE ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scopes,
    (SELECT count(*) FROM kb_chunk ch WHERE ch.document_id = d.id) AS chunk_count
"""


def list_documents(
    conn: Any, tenant_id: str, *, status: str | None = None, limit: int = LIST_LIMIT,
) -> list[dict[str, Any]]:
    """Admin listing: status, scope labels, effective window (R-02 history view)."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_DOC_COLS}, {_DOC_EXTRAS} "
            "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE col.tenant_id = %s AND (%s::text IS NULL OR d.status = %s::text) "
            "ORDER BY d.updated_at DESC, d.id DESC LIMIT %s",
            (tenant_id, status, status, clamp_limit(limit)),
        )
        return [dict(r) for r in cur.fetchall()]


def get_document(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_DOC_COLS}, {_DOC_EXTRAS} "
            "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
            "WHERE d.id = %s AND col.tenant_id = %s",
            (int(document_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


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
) -> bool:
    """Patch metadata / audience / applicability. Returns False when not found.

    Audience and applicability are REPLACED wholesale when supplied (a partial
    merge would make "remove a group" impossible), and both are validated through
    the ingest normalisers so the API cannot write a shape the ingest path would
    reject.
    """
    from services.runtime.knowledge.doc_ingest import normalize_audience, normalize_scope_ids

    if get_document(conn, tenant_id, document_id) is None:
        return False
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
    if status is not None:
        if status not in PATCHABLE_STATUSES:
            raise HTTPException(422, {
                "error": "VALIDATION_ERROR",
                "fields": {"status": f"chỉ nhận {list(PATCHABLE_STATUSES)}"},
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
    conn.commit()
    return True


def document_audience_allows(
    document: dict[str, Any], groups: Sequence[str], roles: Sequence[str],
) -> bool:
    """Audience check for the ``kb.read`` source-download path (R-03, fail-closed).

    The retrieval SQL enforces this for chat; the download endpoint is a SECOND
    door onto the same content, so it re-checks here rather than trusting that the
    caller got the id from a citation they were allowed to see.
    """
    group_set, role_set = set(groups or ()), set(roles or ())
    for entry in document.get("audience") or ():
        kind, value = entry.get("kind"), entry.get("value") or ""
        if kind == "all":
            return True
        if kind == "group" and value in group_set:
            return True
        if kind == "role" and value in role_set:
            return True
    return False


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


def create_ingest_job(
    conn: Any,
    tenant_id: str,
    job_id: str,
    *,
    object_key: str,
    filename: str,
    title: str,
    collection_name: str,
    created_by: str,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, title, "
            "collection_name, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (job_id, tenant_id, object_key, filename, title, collection_name, created_by),
        )
    conn.commit()


def get_ingest_job(conn: Any, tenant_id: str, job_id: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id, object_key, filename, title, collection_name, "
            "       status, error_code, document_id, created_at, updated_at FROM kb_ingest_job "
            "WHERE id = %s AND tenant_id = %s",
            (job_id, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def sync_ingest_job(
    conn: Any, tenant_id: str, job: dict[str, Any],
) -> dict[str, Any]:
    """Reconcile the job row against the authoritative ``kb_document`` status.

    The ingest activity owns the document lifecycle (``processing`` → ``ready`` /
    ``failed``), so the job row is a pointer, not a second source of truth: this
    reads the document the job's object key produced and mirrors its state. While
    no document row exists yet the job stays ``processing`` — the upload was
    accepted and the workflow is durable, so there is nothing else to report.
    """
    if job.get("status") in ("ready", "failed", "duplicate"):
        # Terminal outcome written by the ingest activity itself (authoritative).
        return {
            "job_id": job["id"], "document_id": job.get("document_id"),
            "status": job["status"], "error_code": job.get("error_code"),
            "filename": job.get("filename"), "title": job.get("title"),
            "created_at": job.get("created_at"),
        }
    document = document_by_object_key(conn, tenant_id, job["object_key"])
    status, error_code, document_id = "processing", None, None
    if document is not None:
        document_id = int(document["id"])
        doc_status = str(document.get("status") or "")
        error_code = document.get("error_code")
        status = "failed" if doc_status == "failed" else (
            "processing" if doc_status == "processing" else "ready")
    if status != job.get("status") or error_code != job.get("error_code"):
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_ingest_job SET status = %s, error_code = %s, updated_at = NOW() "
                "WHERE id = %s AND tenant_id = %s",
                (status, error_code, job["id"], tenant_id),
            )
        conn.commit()
    return {
        "job_id": job["id"], "document_id": document_id, "status": status,
        "error_code": error_code, "filename": job.get("filename"),
        "title": job.get("title"), "created_at": job.get("created_at"),
    }


__all__ = [
    "DEFAULT_COLLECTION", "LIST_LIMIT", "MAX_LIST_LIMIT", "PATCHABLE_STATUSES",
    "clamp_limit",
    "as_date", "assert_scopes_visible", "create_collection", "create_ingest_job",
    "create_scope", "document_audience_allows", "document_by_object_key",
    "get_document", "get_ingest_job", "get_scope", "kb_connection",
    "list_collections", "list_documents", "list_scopes", "parse_json_field",
    "sync_ingest_job", "update_document", "update_scope",
]
