"""Per-document READ surface — original, extracted text, dependents.

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (same pattern as ``routes_kb_ocr``):
one ``kb.admin`` surface, one registration in ``app.py``. Registered WITHOUT the
``/api`` prefix (ingress rewrite, rules.md §5.6).

============================================  ========  =============================
``GET /kb/documents/{id}/source``             kb.read   presigned view (+download)
``GET /kb/documents/{id}/content``            kb.admin  text ingest extracted, by section
``GET /kb/documents/{id}/dependents``         kb.admin  what a retire would retract
============================================  ========  =============================

It lives apart from ``routes_kb_admin`` (the document LIFECYCLE surface: upload,
list, patch, archive) because these three are a different job: they answer "let me
SEE this document — the original, the words the assistant can quote, and what
depends on it", and two of them are the evidence an admin needs *before* acting
rather than the action itself. Keeping them here also keeps the lifecycle module
inside its 400-LOC route budget (rules.md §6.2).

``/source`` is the one ``kb.read`` route here: it backs the citation link an
employee clicks, so it re-checks the document AUDIENCE in the handler (R-03
fail-closed) — the retrieval SQL guards chat, but this is a second door onto the
same bytes and must not trust that the caller legitimately obtained the id.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from . import _kb_db as kbdb
from . import _kb_upload as kbup
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_doc_detail")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: Permission that lifts the per-document download flag (R-5 / AD-1). An admin
#: curating the store needs the file itself; an employee reads it in the browser
#: unless the document is explicitly marked downloadable.
DOWNLOAD_PERMISSION = "kb.admin"


@router.get("/kb/documents/{document_id}/source")
async def document_source(
    document_id: int, p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """Short-lived presigned URL(s) for the original (citation link, R-1/R-4/R-5).

    Three decisions happen here, in this order:

    1. **Which documents are readable** — the VISIBLE set
       (``tenant_scope.visible_tenants``), not just the caller's own tenant. A
       holding-company (``frt``) document is retrieved and cited for an FPTShop
       employee (ADR-0067 R-1), so the endpoint behind that citation must resolve it
       too. It did not: it read the document with the caller's tenant and validated
       the object key against the caller's tenant, so EVERY ``frt`` citation link
       answered 404 for a subsidiary employee (BUG-FRT-SRC). The object key is now
       validated against the tenant that OWNS the document — the key is
       ``kb/frt/…`` — which is still a proof of ownership, just of the right tenant.
       Widening stops at reading: the admin routes keep a single tenant, so a
       subsidiary can view an ``frt`` original and never edit or archive it (R-3/R-4).
    2. **Audience** — re-checked here, fail-closed. Outside the audience ⇒ 404, not
       403, so the endpoint cannot be used to probe which documents exist.
    3. **View vs download** (R-5, AD-1) — ``view_url`` renders the document in a tab
       (``Content-Disposition: inline``); ``download_url`` is present ONLY for a
       ``kb.admin`` or a document flagged ``allow_download``, and is ``null``
       otherwise. Both are presigned response-header overrides signed INTO the URL,
       so a view link cannot be edited into a download link — changing the override
       invalidates the signature. ``url`` is kept as an alias of ``view_url``: it was
       the download link, and the citation UI already reads it.
    """
    from services.runtime.knowledge import media_type
    from services.runtime.knowledge.object_keys import ObjectKeyError, validate_kb_object_key

    from .authz_evaluator import authorize

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = kbdb.visible_document(conn, tenant_id, document_id)
    if row is None or not row.get("object_key"):
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    if not kbdb.document_audience_allows(row, p.groups, p.roles):
        logger.info("kb source denied by audience: doc=%s user=%s", document_id, p.username)
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    owner_tenant = str(row.get("tenant_id") or "")
    try:
        key = validate_kb_object_key(row["object_key"], owner_tenant)
    except ObjectKeyError as exc:
        logger.error("kb document %s has a non-tenant object key: %s", document_id, exc)
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
    # #2777: the type the links are served as (from the key, same detector as the
    # upload), so a PDF stored as octet-stream still embeds in the "Bản gốc" frame.
    mime_type, _inline = media_type.serving(key, row.get("mime_type"))
    title = row.get("title")
    # Download name = the object key's basename, NOT the title: the basename is the
    # uploader's own file name, already sanitised at upload, and it still carries the
    # extension. A title-derived name ("Nghỉ phép") would arrive extensionless and
    # the OS would not know what opens it.
    name = key.rsplit("/", 1)[-1]
    may_download = bool(row.get("allow_download")) or authorize(p, DOWNLOAD_PERMISSION).allow
    view_url = kbup.presign_source_url(
        key, disposition="inline", content_type=mime_type, filename=name)
    download_url = kbup.presign_source_url(
        key, disposition="attachment", content_type=mime_type, filename=name,
    ) if may_download else None
    return {
        "document_id": document_id, "url": view_url, "view_url": view_url,
        "download_url": download_url, "expires_in": kbup.SOURCE_URL_TTL_SECONDS,
        "mime_type": mime_type, "title": title, "doc_code": row.get("doc_code"),
        "external_url": row.get("external_url"),
    }


@router.get("/kb/documents/{document_id}/content")
async def document_content(
    document_id: int, limit: int | None = None, offset: int = 0,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """The text ingest EXTRACTED, by section (R-10, #6 "xem nội dung đã trích").

    Answers "what does the assistant actually have?" — the chunk text, which is
    post-parse and post-redaction, so it is exactly what can be quoted. 404 when the
    document is not this tenant's, before any content read.
    """
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if kbdb.get_document(conn, tenant_id, document_id) is None:
            raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
        page = kbdb.document_sections(conn, tenant_id, document_id,
                                      limit=limit, offset=offset)
    return {"document_id": document_id, **page}


@router.get("/kb/documents/{document_id}/dependents")
async def document_dependents(
    document_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """What a retire WOULD retract — the confirmation-box read (R-2, #14).

    Counts exactly what ``supersede_cascade.retract_derived_for`` acts on, so "sẽ
    rút N câu hỏi đáp" is a promise the retraction keeps. Read-only: it changes
    nothing, and asking it twice costs nothing.
    """
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if kbdb.get_document(conn, tenant_id, document_id) is None:
            raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND"})
        counts = kbdb.document_dependents(conn, tenant_id, document_id)
    return {"document_id": document_id, **counts}


__all__ = ["DOWNLOAD_PERMISSION", "router"]
