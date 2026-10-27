"""R-17 — create a KB document from a QMS LINK: ``POST /kb/documents/link``.

HR's policies live on QMS and the complaint (#1) is having to download them and
upload them again. So a link becomes a first-class way to add a document, with two
HONEST branches and nothing in between:

=========================================  ==========  ==========================
``POST /kb/documents/link``                kb.admin    (a) content fetched ⇒ ingest
                                                       (b) not fetchable ⇒ link_only
=========================================  ==========  ==========================

* **(a) the content is reachable** — the bytes are fetched through the shared HTTP
  gateway and then take the IDENTICAL path as a multipart upload (``_kb_upload``
  validation → object store → ``KbIngestWorkflow``), so a linked document is
  chunked, answerable and citable like any other, with the link kept as its source.
* **(b) the content is NOT reachable** (SSO, 403, a redirect to a login page, too
  big, a format KB cannot read) — only metadata + the link are stored,
  ``status='link_only'``. That status is not ``ready``, so the existing retrieval
  predicate keeps it out of every answer: it can never become an invented citation,
  while HR still finds and manages it on the admin screen with the reason shown.

An address the SSRF guard refuses is NEITHER branch — it is a 422. The caller asked
the server to fetch an internal address; turning that block into a stored "document"
would hide it. ``mode='link_only'`` is the explicit way to keep a link without
fetching anything (OQ-1's safe default while QMS auth is unanswered).

Thin by design: every rule lives in a shared door — the fetch + reasons in
``_kb_upload`` (side A of the gateway contract), the row in
``_kb_docs_db.create_link_only_document`` (imported from its owning module: the
``_kb_db`` facade re-exports the document READS, and a write is not a read), audience/scope normalisation in
``doc_ingest``. Registered WITHOUT the ``/api`` prefix (ingress rewrite, §5.6); the
route carries ``require_permission('kb.admin')`` like every other document write.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_docs_db as kbdocs
from . import _kb_upload as kbup
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_doc_link")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


class DocumentLinkBody(BaseModel):
    """Same metadata as the multipart upload, with a URL instead of a file."""

    url: str = Field(..., min_length=8, max_length=2000)
    #: ``auto`` (default) tries to fetch and falls back to link-only with a reason;
    #: ``link_only`` never fetches.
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
    """Create a document from a link (R-17). Returns which branch was taken.

    ``{mode: "ingest", document_id: null, job_id, status: "processing"}`` — branch
    (a): poll ``GET /kb/jobs/{job_id}`` for the document id and terminal status, the
    same contract as an upload (the ``kb_document`` row is created inside the ingest
    activity).

    ``{mode: "link_only", document_id, job_id: null, status: "link_only", reason,
    reason_text, document}`` — branch (b): the row exists NOW, carries the link, and
    ``reason_text`` is the Vietnamese sentence to show beside it.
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
    """The two-branch decision, separate from the HTTP shell so it is testable.

    Order matters and is the whole safety story: validate the URL (one rule, shared
    with the metadata surface) → in ``auto`` mode TRY the gateway fetch → an SSRF
    refusal re-raises as 422 → any other failure degrades to branch (b) with a
    machine reason → bytes that are not an ingestible format also degrade. Only a
    body that survived all of that reaches the ingest path.
    """
    from services.runtime.activities.api_fetch import ApiFetchError

    if mode not in kbup.LINK_MODES:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"mode": f"chỉ nhận {list(kbup.LINK_MODES)}"}})
    link = kbup.validate_link_url(url)
    resolved_title = (title or "").strip()[:500] or kbup.link_title(link)
    body: bytes | None = None
    content_type: str | None = None
    filename = ""
    reason = kbup.LINK_REASON_CHOSEN
    if mode == "auto":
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
    return _link_only_row(
        tenant_id=tenant_id, link=link, title=resolved_title,
        collection_name=collection_name, doc_code=doc_code, audience=audience,
        scope_ids=scope_ids, effective_from=effective_from,
        effective_to=effective_to, owner_contact=owner_contact,
        category_id=category_id, reason=reason, actor=actor)


def _targeting(audience: Any, scope_ids: Any) -> dict[str, Any]:
    """``{audience, scope_ids}`` through the SAME normalisers the upload route uses.

    Default audience ``[{"kind": "all"}]`` for the same reason as the upload route:
    zero audience rows means nobody can retrieve it (fail-closed), which would
    silently hide a document the admin just added.
    """
    from services.runtime.knowledge.doc_ingest import normalize_audience, normalize_scope_ids

    try:
        return {"audience": normalize_audience(audience or [{"kind": "all"}]),
                "scope_ids": normalize_scope_ids(scope_ids or [])}
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


def _link_only_row(
    *, tenant_id: str, link: str, title: str, collection_name: str,
    doc_code: str | None, audience: Any, scope_ids: Any, effective_from: Any,
    effective_to: Any, owner_contact: str | None, category_id: int | None,
    reason: str, actor: str,
) -> dict[str, Any]:
    """Branch (b) — metadata + link only, with the reason stored, never answerable."""
    wanted = _targeting(audience, scope_ids)
    try:
        with kbdb.kb_connection() as conn:
            kbdb.assert_scopes_visible(conn, tenant_id, wanted["scope_ids"])
            document = kbdocs.create_link_only_document(
                conn, tenant_id, external_url=link, title=title,
                collection_name=collection_name, doc_code=doc_code,
                audience=wanted["audience"], scope_ids=wanted["scope_ids"],
                effective_from=effective_from, effective_to=effective_to,
                owner_contact=owner_contact, category_id=category_id,
                error_code=reason, created_by=actor)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    return {"mode": "link_only", "document_id": document.get("id"), "job_id": None,
            "status": "link_only", "external_url": link, "reason": reason,
            "reason_text": kbup.LINK_REASON_TEXT.get(reason, reason),
            "document": document}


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
    wanted = _targeting(audience, scope_ids)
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
        supersedes_id=None, job_id=job_id)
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


__all__ = ["DocumentLinkBody", "create_from_link", "router"]
