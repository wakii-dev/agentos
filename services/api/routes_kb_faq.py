"""KB FAQ edit screen + publish-gate oversight endpoints (spec R-28, T-21; ADR-0055).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every route
carries ``require_permission``.

======================================  =============  ==========================
``GET    /kb/faq``                      kb.admin       list + filters
``GET    /kb/faq/{id}``                 kb.admin       detail + revisions + source
``GET    /kb/faq/{id}/revisions``       kb.admin       version history
``POST   /kb/faq``                      kb.faq.edit    add a manual FAQ
``PATCH  /kb/faq/{id}``                 kb.faq.edit    edit (⇒ origin=manual)
``POST   /kb/faq/{id}/retract``         kb.faq.edit    pull out of T1
``POST   /kb/faq/{id}/restore``         kb.faq.edit    re-admit (re-runs the gate)
``POST   /kb/faq/{id}/acknowledge``     kb.faq.edit    clear "cần xem lại"
``GET    /kb/facts``                    kb.admin       derived structured facts
``GET    /kb/gate-log``                 kb.admin       publish-gate journal
``GET    /kb/conflicts``                kb.admin       open conflicts (R-25, R-27)
``POST   /kb/conflicts/{id}/resolve``   kb.admin       mark handled
======================================  =============  ==========================

Reads are ``kb.admin`` (the KB admin screen already requires it and the role matrix
gives that role sight of rejected/retracted content); MUTATIONS are the separate
``kb.faq.edit`` key, which defaults to the same group but can be widened to a
department contact without also granting document upload/archive (R-28).

Validation failures from the manual-edit contract surface as **422 with a Vietnamese
message** — notably "số/ngày không có trong mục văn bản nguồn", which must block the
save rather than warn (ADR-0055 §6b).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_faq_db as faqdb
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentops.api.routes_kb_faq")

router = APIRouter(tags=["kb-faq"])

READ = "kb.admin"
EDIT = "kb.faq.edit"


class FaqCreateBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    answer: str = Field(..., min_length=1, max_length=20000)
    #: MANDATORY source link (ADR-0055 §6b) — a manual FAQ always cites a document.
    source_document_id: int = Field(..., gt=0)
    section_id: int | None = Field(default=None, gt=0)
    paraphrases: list[str] = Field(default_factory=list, max_length=10)


class FaqPatchBody(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=1000)
    answer: str | None = Field(default=None, min_length=1, max_length=20000)
    paraphrases: list[str] | None = Field(default=None, max_length=10)
    effective_from: str | None = None
    effective_to: str | None = None


class RetractBody(BaseModel):
    reason: str = Field(default="", max_length=500)


def _unwrap(exc: ValueError) -> HTTPException:
    return HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


# ── FAQ reads ────────────────────────────────────────────────────────────────


@router.get("/kb/faq")
async def list_faq(
    status: str | None = None, origin: str | None = None,
    needs_review: bool | None = None, document_id: int | None = None,
    q: str | None = None, limit: int = kbdb.LIST_LIMIT,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """All derived + manual FAQ of the tenant, newest change first.

    Includes ``rejected`` / ``retracted`` rows on purpose: with no approval queue, the
    KB admin's only way to see what the gate refused is to list it (role matrix:
    "Quản trị KB — tất cả, kể cả nội dung rejected/đã gỡ").
    """
    from services.runtime.knowledge import faq_lifecycle, faq_store

    threshold, window = faq_lifecycle.thresholds()
    with kbdb.kb_connection() as conn:
        rows = faq_store.list_faq(
            conn, tenant_of(p), status=status, origin=origin,
            needs_review=needs_review, document_id=document_id, search=q,
            limit=kbdb.clamp_limit(limit))
    return {"faq": rows, "retract_threshold": threshold, "retract_window_days": window}


@router.get("/kb/faq/{faq_id}")
async def get_faq(
    faq_id: int, p: Principal = Depends(require_permission(READ)),
) -> dict:
    with kbdb.kb_connection() as conn:
        row = faqdb.detail(conn, tenant_of(p), faq_id)
    if row is None:
        raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
    return row


@router.get("/kb/faq/{faq_id}/revisions")
async def list_revisions(
    faq_id: int, limit: int = 50, p: Principal = Depends(require_permission(READ)),
) -> dict:
    from services.runtime.knowledge import faq_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if faq_store.get_faq(conn, tenant_id, faq_id) is None:
            raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
        return {"revisions": faq_store.list_revisions(
            conn, tenant_id, faq_id, limit=kbdb.clamp_limit(limit, maximum=200))}


# ── FAQ mutations ────────────────────────────────────────────────────────────


@router.post("/kb/faq")
async def create_faq(
    body: FaqCreateBody, p: Principal = Depends(require_permission(EDIT)),
) -> dict:
    """Add a hand-written FAQ. Numbers/dates must exist in the source section."""
    try:
        with kbdb.kb_connection() as conn:
            return faqdb.create_manual(
                conn, tenant_of(p), question=body.question, answer=body.answer,
                document_id=body.source_document_id, section_id=body.section_id,
                paraphrases=body.paraphrases, actor=p.username)
    except ValueError as exc:
        raise _unwrap(exc)


@router.patch("/kb/faq/{faq_id}")
async def patch_faq(
    faq_id: int, body: FaqPatchBody,
    p: Principal = Depends(require_permission(EDIT)),
) -> dict:
    """Edit an FAQ. The row becomes ``origin='manual'`` and regeneration skips it."""
    changes: dict = {}
    if body.question is not None:
        changes["question"] = body.question
    if body.answer is not None:
        changes["answer"] = body.answer
    if body.paraphrases is not None:
        changes["paraphrases"] = body.paraphrases
    try:
        for key, raw in (("effective_from", body.effective_from),
                         ("effective_to", body.effective_to)):
            if raw is not None:
                changes[key] = kbdb.as_date(raw, key)
        with kbdb.kb_connection() as conn:
            row = faqdb.update_manual(conn, tenant_of(p), faq_id, actor=p.username,
                                      **changes)
    except ValueError as exc:
        raise _unwrap(exc)
    if row is None:
        raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
    return row


@router.post("/kb/faq/{faq_id}/retract")
async def retract_faq(
    faq_id: int, body: RetractBody | None = None,
    p: Principal = Depends(require_permission(EDIT)),
) -> dict:
    """Pull an FAQ out of T1 (soft — T2 still answers from the source document)."""
    with kbdb.kb_connection() as conn:
        row = faqdb.retract(conn, tenant_of(p), faq_id, actor=p.username,
                            reason=(body.reason if body else ""))
    if row is None:
        raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
    return row


@router.post("/kb/faq/{faq_id}/restore")
async def restore_faq(
    faq_id: int, p: Principal = Depends(require_permission(EDIT)),
) -> dict:
    """Re-admit a retracted/rejected FAQ — only if it still passes the gate."""
    try:
        with kbdb.kb_connection() as conn:
            row = faqdb.restore(conn, tenant_of(p), faq_id, actor=p.username)
    except ValueError as exc:
        raise _unwrap(exc)
    if row is None:
        raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
    return row


@router.post("/kb/faq/{faq_id}/acknowledge")
async def acknowledge_faq(
    faq_id: int, p: Principal = Depends(require_permission(EDIT)),
) -> dict:
    """Confirm a manual FAQ after its source changed — clears "cần xem lại"."""
    try:
        with kbdb.kb_connection() as conn:
            row = faqdb.acknowledge(conn, tenant_of(p), faq_id, actor=p.username)
    except ValueError as exc:
        raise _unwrap(exc)
    if row is None:
        raise HTTPException(404, {"error": "FAQ_NOT_FOUND"})
    return row


# ── facts · gate journal · conflicts ────────────────────────────────────────


@router.get("/kb/facts")
async def list_facts(
    status: str | None = None, document_id: int | None = None,
    limit: int = kbdb.LIST_LIMIT, p: Principal = Depends(require_permission(READ)),
) -> dict:
    from services.runtime.knowledge import fact_store

    with kbdb.kb_connection() as conn:
        return {"facts": fact_store.list_facts(
            conn, tenant_of(p), status=status, document_id=document_id,
            limit=kbdb.clamp_limit(limit))}


@router.get("/kb/gate-log")
async def list_gate_log(
    decision: str | None = None, limit: int = kbdb.LIST_LIMIT,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """The publish-gate journal — the oversight surface that replaces an approval queue."""
    from services.runtime.knowledge import faq_store

    with kbdb.kb_connection() as conn:
        return {"entries": faq_store.list_gate_log(
            conn, tenant_of(p), decision=decision, limit=kbdb.clamp_limit(limit))}


@router.get("/kb/conflicts")
async def list_conflicts(
    include_resolved: bool = False, limit: int = kbdb.LIST_LIMIT,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """Open conflicts: contradicting values (R-25) and unorderable versions (R-27)."""
    from services.runtime.knowledge import faq_store

    with kbdb.kb_connection() as conn:
        return {"conflicts": faq_store.list_conflicts(
            conn, tenant_of(p), include_resolved=include_resolved,
            limit=kbdb.clamp_limit(limit))}


@router.post("/kb/conflicts/{conflict_id}/resolve")
async def resolve_conflict(
    conflict_id: int, p: Principal = Depends(require_permission(READ)),
) -> dict:
    """Mark a conflict handled. Does NOT re-publish anything — the next ingest of a
    corrected source re-runs the gate, which is the only path back into T1."""
    from services.runtime.knowledge import faq_store

    with kbdb.kb_connection() as conn:
        if not faq_store.resolve_conflict(conn, tenant_of(p), conflict_id,
                                          actor=p.username):
            raise HTTPException(404, {"error": "CONFLICT_NOT_FOUND"})
    return {"ok": True, "conflict_id": conflict_id, "status": "resolved"}


__all__ = ["EDIT", "READ", "router"]
