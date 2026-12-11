"""KB admin endpoints — documents, collections, scopes, backlog (spec T-6, D-10).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every
route carries ``require_permission``.

=========================================  ==========  ==========================
``GET/POST /kb/collections``               kb.admin    collection catalog
``POST     /kb/documents``                 kb.admin    multipart upload → ingest
``GET      /kb/documents``                 kb.admin    list + search + filters
``GET      /kb/documents/{id}``            kb.admin    detail + processing detail
``PATCH    /kb/documents/{id}``            kb.admin    metadata/audience/archive
``GET      /kb/jobs/{id}``                 kb.admin    ingest job status
``GET      /kb/scopes``                   kb.admin    applicability catalog
``POST /kb/scopes`` · ``PATCH``            kb.config   writes: configuration only (R-26)
=========================================  ==========  ==========================

Source/connector routes (``/kb/sources…``, spec T-15/T-16) live in
``routes_kb_sources``, the OCR review gate (``POST /kb/documents/{id}/ocr-review``,
spec ``kb-ocr-scanned-pdf`` R-8) in ``routes_kb_ocr``, the chat-shorthand
dictionary (``/kb/shorthand…``, D-4) in ``routes_kb_shorthand``, the per-document
reads (``/source``, ``/content``, ``/dependents`` — spec ``kb-feedback-wave``
R-1/R-5/R-10) in ``routes_kb_doc_detail``, the business-category catalog
(``/kb/categories``, R-12) in ``routes_kb_categories`` and the QMS-link document
(``POST /kb/documents/link`` — spec ``kb-quality-wave-2`` R-17) in
``routes_kb_doc_link``; all six are mounted here as SUB-ROUTERS: one ``kb.admin``
surface, one registration in ``app.py``. (R-18/R-27's ``/kb/shorthand/import`` and
``/kb/shorthand/synonyms/mine`` live with the rest of the dictionary in
``routes_kb_shorthand``.)

The unanswered backlog (``GET /kb/unanswered`` + exports, R-26a) lives in
``routes_kb_unanswered``, registered DIRECTLY by ``app.py`` — do not re-mount it here
(two registrations of one path = two OpenAPI entries, first one silently wins).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import _kb_audience_directory as kbaud
from . import _kb_db as kbdb
from . import _kb_docs_db as kbdocs
from . import _kb_upload as kbup
from . import (
    routes_kb_categories, routes_kb_doc_detail, routes_kb_doc_link, routes_kb_ocr,
    routes_kb_shorthand, routes_kb_sources, routes_kb_worklist,
)
from ._kb_response import KbJSONResponse
from ._upload_read import read_bounded
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_admin")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)
router.include_router(routes_kb_sources.router)
router.include_router(routes_kb_ocr.router)
router.include_router(routes_kb_shorthand.router)
router.include_router(routes_kb_doc_detail.router)
router.include_router(routes_kb_categories.router)
router.include_router(routes_kb_doc_link.router)
router.include_router(routes_kb_worklist.router)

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
    """Editable document metadata.

    The ``clear_*`` booleans exist because JSON cannot distinguish "field absent"
    from "set this to null" through an optional field: without them, emptying the
    effective window, the category or the external link would be impossible
    (``None`` means "not supplied" everywhere else in this body).
    """

    title: str | None = Field(default=None, max_length=500)
    effective_from: str | None = None
    effective_to: str | None = None
    clear_effective_to: bool = False
    status: str | None = None
    audience: list[dict] | None = None
    scope_ids: list[int] | None = None
    allow_download: bool | None = None
    category_id: int | None = None
    clear_category: bool = False
    external_url: str | None = Field(default=None, max_length=2000)
    clear_external_url: bool = False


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
        row = kbdb.create_collection(
            conn, tenant_of(p), body.name.strip(), source_type=body.source_type)
    kbdocs.audit_admin_write(tenant_of(p), p.username, "kb.collection.create", dict(row))
    return row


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
    category_id: str = Form(""),
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Upload an original + metadata, then dispatch the ingest job (R-01, R-17).

    ``scope_ids`` is REQUIRED: content with no applicability must never become
    ``ready`` (ADR-0054 §1), and failing here is far better than failing deep
    inside the activity after a multi-megabyte upload.

    Returns ``{document_id: null, job_id, status: "processing", category_id}`` — the
    ``kb_document`` row is created INSIDE the activity, so poll ``GET
    /kb/jobs/{job_id}`` for the id and the terminal status.

    ``category_id`` (R-12) is VALIDATED here — a category belonging to another
    tenant, or archived, is rejected with 422 before the file is processed — recorded
    on the ingest job and applied to the row the activity creates
    (``doc_lifecycle.classify_after_ingest``), then echoed back. It cannot be applied
    afterwards (D-17). Uploading = acting as Cấp 1 of that category's department: no
    level there ⇒ 403 FORBIDDEN_DEPARTMENT / ADMIN_READ_ONLY, none chosen ⇒ DEPARTMENT_REQUIRED.
    """
    from services.runtime.knowledge.doc_ingest import normalize_scope_ids

    tenant_id = tenant_of(p)
    # sanitized: validate_filename → object_keys.safe_filename (PurePosixPath.name,
    # no traversal/separators/dot-prefix) + extension allowlist, else 422.
    filename = kbup.validate_filename(file.filename)
    data = await read_bounded(file, kbup.FALLBACK_MAX_BYTES)
    kbup.validate_size(data, filename, file.content_type)

    parsed_scopes = kbdb.parse_json_field(scope_ids, "scope_ids", default=None)
    if isinstance(parsed_scopes, (int, str)):
        parsed_scopes = [parsed_scopes]
    try:
        wanted_scopes = normalize_scope_ids(parsed_scopes)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    wanted_audience = await kbaud.assert_audience_known(   # R-4/R-5; `all` skips the directory
        kbdb.parse_json_field(audience, "audience", default=None) or DEFAULT_AUDIENCE, tenant_id)
    wanted_category = int(category_id) if (category_id or "").strip().isdigit() else None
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
        try:
            kbdb.assert_category_assignable(conn, tenant_id, wanted_category)
        except ValueError as exc:
            raise HTTPException(422, {
                "error": "VALIDATION_ERROR", "fields": {"category_id": str(exc)}})
        kbup.assert_upload_department(conn, tenant_id, wanted_category, p)   # R-4/D-15 403
        await kbup.store_object(object_key, data)
        kbdb.create_ingest_job(
            conn, tenant_id, job_id, object_key=object_key, filename=filename,
            title=resolved_title, collection_name=collection_name,
            created_by=p.username, uploader=p)
    payload = kbup.ingest_payload(
        tenant_id=tenant_id, object_key=object_key, filename=filename,
        title=resolved_title, collection_name=collection_name,
        doc_code=(doc_code or "").strip() or None,
        effective_from=eff_from, effective_to=eff_to,
        audience=[{"kind": k, "value": v} for k, v in wanted_audience],
        scope_ids=wanted_scopes, owner_contact=(owner_contact or "").strip() or None,
        supersedes_id=int(supersedes_id) if (supersedes_id or "").strip().isdigit() else None,
        job_id=job_id, category_id=wanted_category, file_sha256=kbup.file_sha256(data))
    client = await _get_temporal_client()
    await kbup.start_ingest_workflow(client, job_id, payload)
    logger.info("kb upload accepted tenant=%s job=%s key=%s", tenant_id, job_id, object_key)
    return {"document_id": None, "job_id": job_id, "status": "processing",
            "category_id": wanted_category}


@router.get("/kb/documents")
async def list_documents(
    status: str | None = None, q: str | None = None, scope_id: int | None = None,
    category_id: int | None = None, effective: str | None = None,
    lifecycle_status: str | None = None, serving: bool | None = None,
    department: str | None = None, needs_my_review: bool | None = None,
    empty_faq_warning: bool | None = None, my_departments: bool | None = None,
    limit: int = kbdb.LIST_LIMIT, offset: int = 0,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """The document store: search + filters + bounded pages (R-7, R-10, #6/#13).

    ``q`` matches an exact ID (digits), the ``doc_code`` or the title,
    diacritic-insensitively through ``kb_unaccent`` — the same folding the retrieval
    lexical leg uses. ``effective`` is ``current|expired|future`` against the
    BR-08 business date (``business_date.BUSINESS_DATE_SQL``). Lifecycle filters (spec kb-doc-faq-lifecycle R-20):
    ``lifecycle_status`` (comma list), ``serving``, ``department`` (owner department
    slug), ``needs_my_review`` (an FAQ this caller may approve now),
    ``empty_faq_warning`` (BR-06), ``my_departments`` (the caller's read scope). Each row
    carries ``allowed_actions`` + ``faq_counts``
    (``_kb_doc_list``). ``total`` is the count under the SAME filters.
    """
    from ._kb_doc_list import list_documents_response, parse_lifecycle_filters

    filters = {"status": status, "q": q, "scope_id": scope_id,
               "category_id": category_id, "effective": effective}
    try:
        lifecycle = parse_lifecycle_filters(
            lifecycle_status=lifecycle_status, serving=serving, department=department,
            needs_my_review=needs_my_review, empty_faq_warning=empty_faq_warning,
            my_departments=my_departments)
        return list_documents_response(p, filters=filters, lifecycle=lifecycle,
                                       limit=limit, offset=offset)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


@router.get("/kb/documents/{document_id}")
async def get_document(
    document_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Document detail + what ingest produced for it (R-10, #6).

    ``processing`` carries the raw counts (chunks, sections, provenance, FAQ
    generated/approved) with NO verdict attached; the screen decides what to call
    "một phần". Like a list row it carries ``allowed_actions`` + ``faq_counts``.
    """
    from ._kb_doc_list import document_detail_response

    row = document_detail_response(p, document_id)
    if row is None:
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    return row


@router.patch("/kb/documents/{document_id}")
async def patch_document(
    document_id: int, body: DocumentPatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Metadata / window / audience / applicability / archive / download flag / category /
    external link (R-02, R-5, R-12, AD-2). Archiving or closing the window RETRACTS the
    derived FAQ/facts in the same transaction (``retracted_faq_ids``). Lifecycle-managed
    rows: department scope + ``row_version`` bump (R-4, D-12)."""
    from services.runtime.knowledge.doc_lifecycle_actions import guard_metadata_patch

    tenant_id = tenant_of(p)
    audience = await kbaud.known_entries(body.audience, tenant_id)  # R-4; None = untouched
    try:
        with kbdb.kb_connection() as conn:
            guard_metadata_patch(conn, tenant_id, document_id, actor=p.username,
                                 roles=p.kb_claims, category_id=body.category_id,
                                 clear_category=bool(body.clear_category))
            result = kbdb.update_document(
                conn, tenant_id, document_id,
                title=body.title,
                effective_from=kbdb.as_date(body.effective_from, "effective_from"),
                effective_to=kbdb.as_date(body.effective_to, "effective_to"),
                clear_effective_to=body.clear_effective_to,
                status=body.status, audience=audience, scope_ids=body.scope_ids,
                allow_download=body.allow_download, category_id=body.category_id,
                clear_category=body.clear_category, external_url=body.external_url,
                clear_external_url=body.clear_external_url, actor=p.username,
            )
            if result is None:
                raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
            row = kbdb.get_document(conn, tenant_id, document_id) or {}
        kbdocs.audit_admin_write(tenant_id, p.username, "kb.document.patch", {
            "document_id": document_id, "fields": sorted(body.model_fields_set), **result})
        return {**row, **result}
    except PermissionError as exc:   # DocumentForbidden · DepartmentDenied (403 envelope)
        from ._kb_faq_http import chain_forbidden
        raise chain_forbidden(exc)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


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
    body: ScopeBody, p: Principal = Depends(require_permission("kb.config")),
) -> dict:
    with kbdb.kb_connection() as conn:
        row = kbdb.create_scope(
            conn, tenant_of(p), label=body.label.strip(),
            business_unit=(body.business_unit or "").strip() or None,
            aliases=body.aliases, source_department_codes=body.source_department_codes)
    kbdocs.audit_admin_write(tenant_of(p), p.username, "kb.scope.write", dict(row))
    return row


@router.patch("/kb/scopes/{scope_id}")
async def patch_scope(
    scope_id: int, body: ScopePatch,
    p: Principal = Depends(require_permission("kb.config")),
) -> dict:
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        ok = kbdb.update_scope(
            conn, tenant_id, scope_id, label=body.label, aliases=body.aliases,
            source_department_codes=body.source_department_codes, status=body.status)
        if not ok:
            raise HTTPException(404, {"error": "SCOPE_NOT_FOUND"})
        row = kbdb.get_scope(conn, tenant_id, scope_id) or {}
    kbdocs.audit_admin_write(tenant_id, p.username, "kb.scope.write", dict(row))
    return row


__all__ = ["DEFAULT_AUDIENCE", "router"]
