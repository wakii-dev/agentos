"""R-17 — create a KB document from a QMS LINK: ``POST /kb/documents/link``.

HR's policies live on QMS and the complaint (#1) is having to download them and
upload them again. So a link is a first-class way to add a document — read ONCE, at
upload time (spec kb-doc-faq-lifecycle v2 R-33, B OQ-12):

=========================================  ==========  ==========================
``POST /kb/documents/link``                kb.admin    content fetched ⇒ ingest
                                                       not readable ⇒ 422
=========================================  ==========  ==========================

* **The content is reachable** — the bytes are fetched through the shared HTTP gateway
  and then take the IDENTICAL path as a multipart upload (``_kb_upload`` validation →
  object store → ``KbIngestWorkflow``), so a linked document is chunked, answerable
  and citable like any other, with the link kept as its source. The system does NOT
  re-sync it later.
* **The content is NOT readable** (SSO, 403, a redirect to a login page, timeout, too
  big, a format KB cannot read) — **422 ``QMS_UNREADABLE``** with the machine
  ``reason``, the Vietnamese ``reason_text`` and the remedy (download the file and
  upload it). No ``kb_document`` row is created: there are no ``link_only`` documents
  in this flow any more, and ``mode='link_only'`` is refused (422 ``VALIDATION_ERROR``).

An address the SSRF guard refuses is a 422 ``LINK_ADDRESS_BLOCKED``. The effective
date and the document code are required before anything is fetched (R-28, 422
``EFFECTIVE_FROM_REQUIRED`` / ``DOC_CODE_REQUIRED``).

Thin by design: the fetch + reasons live in ``_kb_upload`` (side A of the gateway
contract), audience/scope normalisation in ``doc_ingest``. Registered WITHOUT the
``/api`` prefix (ingress rewrite, §5.6); ``require_permission('kb.admin')``.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_audience_directory as kbaud
from . import _kb_db as kbdb
from . import _kb_docs_db as kbdocs
from . import _kb_upload as kbup
from . import routes_kb_audience
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_doc_link")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)
router.include_router(routes_kb_audience.router)   # GET /kb/audience-options (R-1)


class DocumentLinkBody(BaseModel):
    """Same metadata as the multipart upload, with a URL instead of a file."""

    url: str = Field(..., min_length=8, max_length=2000)
    #: ``auto`` (the only accepted value, kept for wire compatibility) fetches once.
    mode: str = Field(default="auto", max_length=20)
    title: str = Field(default="", max_length=500)
    collection_name: str = Field(default=kbdb.DEFAULT_COLLECTION, max_length=120)
    doc_code: str | None = Field(default=None, max_length=120)
    audience: list[dict] | None = None
    scope_ids: list[int] | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    owner_contact: str | None = Field(default=None, max_length=200)
    category_id: int | None = None


async def _temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_admin``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


def _window(body: DocumentLinkBody) -> tuple[Any, Any]:
    """``(effective_from, effective_to)`` as dates, with the same 422 as upload."""
    eff_from = kbdb.as_date(body.effective_from, "effective_from")
    eff_to = kbdb.as_date(body.effective_to, "effective_to")
    if eff_from and eff_to and eff_to < eff_from:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"effective_to": "phải lớn hơn hoặc bằng effective_from"}})
    return eff_from, eff_to


@router.post("/kb/documents/link")
async def create_document_from_link(
    body: DocumentLinkBody,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Create a document from a link (R-17 / v2 R-33).

    ``{mode: "ingest", document_id: null, job_id, status: "processing", external_url,
    reason: null, reason_text: null, document: null}`` — poll ``GET /kb/jobs/{job_id}``
    (the same contract as an upload). Unreadable ⇒ 422 ``QMS_UNREADABLE``
    ``{error, reason, reason_text, message_vi}``; nothing is stored.
    """
    tenant_id = tenant_of(p)
    eff_from, eff_to = _window(body)
    result = await create_from_link(
        tenant_id=tenant_id, url=body.url, mode=(body.mode or "auto").strip(),
        title=body.title, collection_name=body.collection_name,
        doc_code=(body.doc_code or "").strip() or None, audience=body.audience,
        scope_ids=body.scope_ids, effective_from=eff_from, effective_to=eff_to,
        owner_contact=(body.owner_contact or "").strip() or None,
        category_id=body.category_id, actor=p.username, uploader=p,
        client_factory=_temporal_client)
    kbdocs.audit_admin_write(tenant_id, p.username, "kb.document.link", {
        k: result.get(k) for k in ("mode", "document_id", "job_id", "status", "reason")})
    return result


async def create_from_link(
    *, tenant_id: str, url: str, mode: str = "auto", title: str = "",
    collection_name: str = "policy", doc_code: str | None = None,
    audience: Any = None, scope_ids: Any = None, effective_from: Any = None,
    effective_to: Any = None, owner_contact: str | None = None,
    category_id: int | None = None, actor: str = "", client_factory: Any = None,
    uploader: Any = None,
) -> dict[str, Any]:
    """The decision, separate from the HTTP shell so it is testable.

    Order matters and is the whole safety story: required fields (R-28) → the caller
    acts as Cấp 1 of the category's department (R-4 / D-15, 403) → validate the
    URL (one rule, shared with the metadata surface) → fetch once through the gateway →
    an SSRF refusal is 422 ``LINK_ADDRESS_BLOCKED`` → any other failure, or bytes that
    are not an ingestible format, is 422 ``QMS_UNREADABLE`` (nothing stored). Only a
    body that survived all of that reaches the ingest path.
    """
    from services.runtime.activities.api_fetch import ApiFetchError
    from services.runtime.knowledge.doc_lifecycle_rules import (
        MissingRequired, require_doc_code, require_effective_from,
    )

    if mode != kbup.LINK_MODE_FETCH:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {
            "mode": f"chỉ nhận {kbup.LINK_MODE_FETCH!r} — không còn văn bản chỉ lưu liên kết"}})
    try:
        require_effective_from(effective_from)
        require_doc_code(doc_code)
    except MissingRequired as exc:
        raise HTTPException(422, {"error": exc.code, "detail": str(exc),
                                  "message_vi": str(exc)})
    with kbdb.kb_connection() as conn:   # R-4 / D-15: who may add here, BEFORE any fetch
        try:
            kbdb.assert_category_assignable(conn, tenant_id, category_id)
        except ValueError as exc:
            raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                      "fields": {"category_id": str(exc)}})
        kbup.assert_upload_department(conn, tenant_id, category_id, uploader)
    link = kbup.validate_link_url(url)
    resolved_title = (title or "").strip()[:500] or kbup.link_title(link)
    body: bytes | None = None
    content_type: str | None = None
    filename = ""
    reason = kbup.LINK_REASON_UNREACHABLE
    try:
        body, content_type = await kbup.fetch_link_document(link)
    except kbup.LinkNotIngestible as exc:
        reason = exc.reason
        logger.info("kb link gave no content (%s): %s", exc.reason, exc)
    except ApiFetchError as exc:
        if str(getattr(exc, "reason", "")) == "ssrf":
            raise HTTPException(422, {
                "error": "LINK_ADDRESS_BLOCKED",
                "detail": "Liên kết trỏ tới địa chỉ nội bộ — bị chặn. Nếu đây là "
                          "hệ thống nội bộ hợp lệ, nhờ vận hành thêm host vào "
                          "danh sách tin cậy.",
            })
        mapped = kbup.fetch_failure(exc)
        reason = mapped.reason
        logger.info("kb link fetch failed (%s): %s", mapped.reason, exc)
    if body is not None:
        try:
            filename = kbup.link_filename(link, content_type=content_type,
                                          prefix=body[:512])
        except kbup.LinkNotIngestible as exc:
            body, reason = None, exc.reason
            logger.info("kb link content not ingestible (%s): %s", exc.reason, exc)
    if body is not None:
        return await _ingest_link_bytes(
            tenant_id=tenant_id, link=link, body=body, filename=filename,
            content_type=content_type, title=resolved_title,
            collection_name=collection_name, doc_code=doc_code, audience=audience,
            scope_ids=scope_ids, effective_from=effective_from,
            effective_to=effective_to, owner_contact=owner_contact,
            category_id=category_id, actor=actor, client_factory=client_factory,
            uploader=uploader)
    raise qms_unreadable(reason)


def qms_unreadable(reason: str) -> HTTPException:
    """422 ``QMS_UNREADABLE`` (R-33): why, and what to do instead. Nothing was stored."""
    text = kbup.LINK_REASON_TEXT.get(reason, reason)
    return HTTPException(422, {
        "error": "QMS_UNREADABLE", "reason": reason, "reason_text": text,
        "message_vi": (f"Không đọc được nội dung từ liên kết ({text}). Hệ thống chỉ đọc "
                       "liên kết một lần lúc tải lên và không tự đồng bộ — anh chị hãy tải "
                       "tệp văn bản về rồi tải lên bằng tệp.")})


async def _targeting(audience: Any, scope_ids: Any, tenant_id: str) -> dict[str, Any]:
    """``{audience, scope_ids}``: scopes through the SAME normaliser the upload route uses,
    the audience through ``assert_audience_known`` (shape + directory check, R-4/R-5).

    Default audience ``[{"kind": "all"}]`` for the same reason as the upload route:
    zero audience rows means nobody can retrieve it (fail-closed), which would
    silently hide a document the admin just added.
    """
    from services.runtime.knowledge.doc_ingest import normalize_scope_ids

    try:
        scopes = normalize_scope_ids(scope_ids or [])
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    return {"audience": await kbaud.assert_audience_known(
        audience or [{"kind": "all"}], tenant_id), "scope_ids": scopes}


async def _ingest_link_bytes(
    *, tenant_id: str, link: str, body: bytes, filename: str,
    content_type: str | None, title: str, collection_name: str,
    doc_code: str | None, audience: Any, scope_ids: Any, effective_from: Any,
    effective_to: Any, owner_contact: str | None, category_id: int | None,
    actor: str, client_factory: Any, uploader: Any = None,
) -> dict[str, Any]:
    """Branch (a) — the fetched bytes go down the ORDINARY ingest path.

    Byte cap, object key, job row, payload and workflow dispatch are the same
    ``_kb_upload`` functions the multipart route calls: a linked document must not
    become a second ingest pipeline with its own limits. The link travels in the
    payload (``external_url``/``source_uri``) so the ingested row records where it
    came from.
    """
    kbup.validate_size(body, filename, content_type)
    wanted = await _targeting(audience, scope_ids, tenant_id)
    object_key, _uid = kbup.build_object_key(tenant_id, filename)
    job_id = kbup.new_job_id()
    with kbdb.kb_connection() as conn:
        kbdb.assert_scopes_visible(conn, tenant_id, wanted["scope_ids"])
        try:
            kbdb.assert_category_assignable(conn, tenant_id, category_id)
        except ValueError as exc:
            raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                      "fields": {"category_id": str(exc)}})
        await kbup.store_object(object_key, body)
        kbdb.create_ingest_job(
            conn, tenant_id, job_id, object_key=object_key, filename=filename,
            title=title, collection_name=collection_name, created_by=actor,
            uploader=uploader)
    payload = kbup.ingest_payload(
        tenant_id=tenant_id, object_key=object_key, filename=filename, title=title,
        collection_name=collection_name, doc_code=doc_code,
        content_type=content_type, effective_from=effective_from,
        effective_to=effective_to,
        audience=[{"kind": k, "value": v} for k, v in wanted["audience"]],
        scope_ids=wanted["scope_ids"], owner_contact=owner_contact,
        supersedes_id=None, job_id=job_id, category_id=category_id,
        file_sha256=kbup.file_sha256(body))
    payload["external_url"] = link
    payload["source_uri"] = link
    client = await client_factory() if client_factory is not None else None
    await kbup.start_ingest_workflow(client, job_id, payload)
    # scheme://host/path only: a QMS deep link's query string can carry a signature.
    logger.info("kb link ingest accepted tenant=%s job=%s url=%s key=%s",
                tenant_id, job_id, link.split("?", 1)[0].split("#", 1)[0], object_key)
    return {"mode": "ingest", "document_id": None, "job_id": job_id,
            "status": "processing", "external_url": link, "reason": None,
            "reason_text": None, "document": None}


__all__ = ["DocumentLinkBody", "create_from_link", "qms_unreadable", "router"]
