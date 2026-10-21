"""KB admin endpoints — documents, collections, scopes, backlog (spec T-6, D-10).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every
route carries ``require_permission``.

=========================================  ==========  ==========================
``GET/POST /kb/collections``               kb.admin    collection catalog
``POST     /kb/documents``                 kb.admin    multipart upload → ingest
``GET      /kb/documents``                 kb.admin    list + status + scopes
``GET      /kb/documents/{id}``            kb.admin    detail
``PATCH    /kb/documents/{id}``            kb.admin    metadata/audience/archive
``GET      /kb/documents/{id}/source``     kb.read     presigned original (+audience)
``GET      /kb/jobs/{id}``                 kb.admin    ingest job status
``GET/POST /kb/scopes`` · ``PATCH``        kb.admin    applicability catalog
``GET      /kb/unanswered``                kb.admin    backlog (R-07)
=========================================  ==========  ==========================

Source/connector routes (``/kb/sources…``, spec T-15/T-16) live in
``routes_kb_sources`` and are mounted here as a SUB-ROUTER: one ``kb.admin``
surface, one registration in ``app.py``.

``GET /kb/documents/{id}/source`` is the one ``kb.read`` route here: it backs the
citation link an employee clicks, so it re-checks the document AUDIENCE in the
handler (R-03 fail-closed) — the retrieval SQL guards chat, but this is a second
door onto the same bytes and must not trust that the caller legitimately obtained
the id.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_upload as kbup
from . import routes_kb_ocr, routes_kb_sources
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_admin")

router = APIRouter(tags=["kb-admin"])
router.include_router(routes_kb_sources.router)
# POST /kb/documents/{id}/ocr-review (kb-v2-port R-2) — same sub-router pattern.
router.include_router(routes_kb_ocr.router)

#: Default audience when the uploader does not declare one. EXPLICIT on purpose:
#: zero audience rows means "nobody can retrieve it" (fail-closed, R-03), which
#: would silently hide a freshly ingested document. The uploader can narrow it
#: afterwards with PATCH.
DEFAULT_AUDIENCE = [{"kind": "all"}]


async def _get_temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_runs``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


class CollectionBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    source_type: str = Field(default="manual", max_length=40)


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    effective_from: str | None = None
    effective_to: str | None = None
    clear_effective_to: bool = False
    status: str | None = None
    audience: list[dict] | None = None
    scope_ids: list[int] | None = None


class ScopeBody(BaseModel):
    label: str = Field(..., min_length=1, max_length=200)
    business_unit: str | None = Field(default=None, max_length=120)
    aliases: list[str] = Field(default_factory=list)
    source_department_codes: list[str] = Field(default_factory=list)


class ScopePatch(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    aliases: list[str] | None = None
    source_department_codes: list[str] | None = None
    status: str | None = None


# ── collections ──────────────────────────────────────────────────────────────


@router.get("/kb/collections")
async def list_collections(p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    with kbdb.kb_connection() as conn:
        return {"collections": kbdb.list_collections(conn, tenant_of(p))}


@router.post("/kb/collections")
async def create_collection(
    body: CollectionBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    with kbdb.kb_connection() as conn:
        return kbdb.create_collection(
            conn, tenant_of(p), body.name.strip(), source_type=body.source_type)


# ── documents ────────────────────────────────────────────────────────────────


@router.post("/kb/documents")
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    doc_code: str = Form(""),
    collection_name: str = Form(kbdb.DEFAULT_COLLECTION),
    effective_from: str = Form(""),
    effective_to: str = Form(""),
    scope_ids: str = Form(...),
    audience: str = Form(""),
    owner_contact: str = Form(""),
    supersedes_id: str = Form(""),
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Upload an original + metadata, then dispatch the ingest job (R-01, R-17).

    ``scope_ids`` is REQUIRED: content with no applicability must never become
    ``ready`` (ADR-0054 §1), and failing here is far better than failing deep
    inside the activity after a multi-megabyte upload.

    Returns ``{document_id: null, job_id, status: "processing"}`` — the
    ``kb_document`` row is created INSIDE the activity, so poll ``GET
    /kb/jobs/{job_id}`` for the id and the terminal status.
    """
    from services.runtime.knowledge.doc_ingest import normalize_audience, normalize_scope_ids

    tenant_id = tenant_of(p)
    # sanitized: validate_filename → object_keys.safe_filename (PurePosixPath.name,
    # no traversal/separators/dot-prefix) + extension allowlist, else 422.
    filename = kbup.validate_filename(file.filename)
    data = await file.read()
    kbup.validate_size(data, filename, file.content_type)

    parsed_scopes = kbdb.parse_json_field(scope_ids, "scope_ids", default=None)
    if isinstance(parsed_scopes, (int, str)):
        parsed_scopes = [parsed_scopes]
    try:
        wanted_scopes = normalize_scope_ids(parsed_scopes)
        wanted_audience = normalize_audience(
            kbdb.parse_json_field(audience, "audience", default=None) or DEFAULT_AUDIENCE)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    eff_from = kbdb.as_date(effective_from, "effective_from")
    eff_to = kbdb.as_date(effective_to, "effective_to")
    if eff_from and eff_to and eff_to < eff_from:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"effective_to": "phải lớn hơn hoặc bằng effective_from"},
        })

    object_key, _uid = kbup.build_object_key(tenant_id, filename)
    job_id = kbup.new_job_id()
    # Default title = the ORIGINAL file name without extension (human wording,
    # diacritics kept) — the sanitised ``filename`` is only for the object key.
    original = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    resolved_title = ((title or "").strip()
                      or original.rsplit(".", 1)[0].strip()[:500] or filename)
    with kbdb.kb_connection() as conn:
        kbdb.assert_scopes_visible(conn, tenant_id, wanted_scopes)
        await kbup.store_object(object_key, data)
        kbdb.create_ingest_job(
            conn, tenant_id, job_id, object_key=object_key, filename=filename,
            title=resolved_title, collection_name=collection_name,
            created_by=p.username,
        )
    payload = kbup.ingest_payload(
        tenant_id=tenant_id, object_key=object_key, filename=filename,
        title=resolved_title, collection_name=collection_name,
        doc_code=(doc_code or "").strip() or None, content_type=file.content_type,
        effective_from=eff_from, effective_to=eff_to,
        audience=[{"kind": k, "value": v} for k, v in wanted_audience],
        scope_ids=wanted_scopes, owner_contact=(owner_contact or "").strip() or None,
        supersedes_id=int(supersedes_id) if (supersedes_id or "").strip().isdigit() else None,
        job_id=job_id,
    )
    client = await _get_temporal_client()
    await kbup.start_ingest_workflow(client, job_id, payload)
    logger.info("kb upload accepted tenant=%s job=%s key=%s", tenant_id, job_id, object_key)
    return {"document_id": None, "job_id": job_id, "status": "processing"}


@router.get("/kb/documents")
async def list_documents(
    status: str | None = None, limit: int = kbdb.LIST_LIMIT,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    with kbdb.kb_connection() as conn:
        return {"documents": kbdb.list_documents(
            conn, tenant_of(p), status=status, limit=limit)}


@router.get("/kb/documents/{document_id}")
async def get_document(
    document_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    with kbdb.kb_connection() as conn:
        row = kbdb.get_document(conn, tenant_of(p), document_id)
    if row is None:
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    return row


@router.patch("/kb/documents/{document_id}")
async def patch_document(
    document_id: int, body: DocumentPatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Metadata / effective window / audience / applicability / archive (R-02)."""
    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            ok = kbdb.update_document(
                conn, tenant_id, document_id,
                title=body.title,
                effective_from=kbdb.as_date(body.effective_from, "effective_from"),
                effective_to=kbdb.as_date(body.effective_to, "effective_to"),
                clear_effective_to=body.clear_effective_to,
                status=body.status, audience=body.audience, scope_ids=body.scope_ids,
            )
            if not ok:
                raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
            return kbdb.get_document(conn, tenant_id, document_id) or {}
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


@router.get("/kb/documents/{document_id}/source")
async def document_source(
    document_id: int, p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """Short-lived presigned URL for the original (citation link).

    Audience is re-checked here (R-03): a presigned URL is a bearer capability,
    so issuing one IS the authorisation decision. A caller outside the audience
    gets 404 — not 403 — so the endpoint cannot be used to probe which documents
    exist.
    """
    from services.runtime.knowledge.object_keys import ObjectKeyError, validate_kb_object_key

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = kbdb.get_document(conn, tenant_id, document_id)
    if row is None or not row.get("object_key"):
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    if not kbdb.document_audience_allows(row, p.groups, p.roles):
        logger.info("kb source denied by audience: doc=%s user=%s", document_id, p.username)
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    try:
        key = validate_kb_object_key(row["object_key"], tenant_id)
    except ObjectKeyError as exc:
        logger.error("kb document %s has a non-tenant object key: %s", document_id, exc)
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    return {
        "document_id": document_id, "url": kbup.presign_source_url(key),
        "expires_in": kbup.SOURCE_URL_TTL_SECONDS,
        "mime_type": row.get("mime_type"), "title": row.get("title"),
    }


@router.get("/kb/jobs/{job_id}")
async def get_job(
    job_id: str, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Ingest job status.

    The job row binds job id → object key; the authoritative lifecycle lives on
    ``kb_document`` (written by the activity), so this reconciles the two rather
    than keeping a second source of truth. While the activity has not created the
    document row yet the job reads ``processing`` — the upload was accepted and
    the workflow is durable.
    """
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        job = kbdb.get_ingest_job(conn, tenant_id, job_id)
        if job is None:
            raise HTTPException(404, {"error": "JOB_NOT_FOUND"})
        return kbdb.sync_ingest_job(conn, tenant_id, job)


# ── scopes + backlog ─────────────────────────────────────────────────────────


@router.get("/kb/scopes")
async def list_scopes(
    include_archived: bool = False,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    with kbdb.kb_connection() as conn:
        return {"scopes": kbdb.list_scopes(
            conn, tenant_of(p), include_archived=include_archived)}


@router.post("/kb/scopes")
async def create_scope(
    body: ScopeBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    with kbdb.kb_connection() as conn:
        return kbdb.create_scope(
            conn, tenant_of(p), label=body.label.strip(),
            business_unit=(body.business_unit or "").strip() or None,
            aliases=body.aliases, source_department_codes=body.source_department_codes)


@router.patch("/kb/scopes/{scope_id}")
async def patch_scope(
    scope_id: int, body: ScopePatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        ok = kbdb.update_scope(
            conn, tenant_id, scope_id, label=body.label, aliases=body.aliases,
            source_department_codes=body.source_department_codes, status=body.status)
        if not ok:
            raise HTTPException(404, {"error": "SCOPE_NOT_FOUND"})
        return kbdb.get_scope(conn, tenant_id, scope_id) or {}


@router.get("/kb/unanswered")
async def list_unanswered(
    limit: int = kbdb.LIST_LIMIT, include_resolved: bool = False,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Backlog of refused questions — the "add a document" worklist (R-07)."""
    from services.runtime.ai import kb_answer_store as store

    with kbdb.kb_connection() as conn:
        return {"unanswered": store.list_unanswered(
            conn, tenant_of(p), limit=limit, include_resolved=include_resolved)}


__all__ = ["DEFAULT_AUDIENCE", "router"]
