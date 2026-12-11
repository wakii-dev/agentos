"""KB FAQ edit screen + publish-gate oversight endpoints (spec R-28, T-21; ADR-0055).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); every route
carries ``require_permission``.

======================================  =============  ==========================
``GET    /kb/faq``                      kb.admin       list + filters
``GET    /kb/faq/{id}``                 kb.admin       detail + revisions + source
``GET    /kb/faq/{id}/revisions``       kb.admin       version history
``POST   /kb/faq``                      kb.faq.edit    add a manual FAQ
``PATCH  /kb/faq/{id}``                 kb.faq.edit    edit (⇒ origin=manual)
``POST   /kb/faq/{id}/request-changes`` kb.faq.edit    send back + note (R-6)
``POST   /kb/faq/{id}/paraphrase-suggestions``  kb.faq.edit  AI ways-of-asking (R-11)
``POST   /kb/faq/{id}/retract``         kb.faq.edit    pull out of T1
``POST   /kb/faq/{id}/restore``         kb.faq.edit    re-admit (re-runs the gate)
``POST   /kb/faq/{id}/acknowledge``     kb.faq.edit    clear "cần xem lại"
``GET    /kb/facts``                    kb.admin       derived structured facts
``GET    /kb/gate-log``                 kb.admin       publish-gate journal
``GET    /kb/conflicts``                kb.admin       open conflicts (R-25, R-27)
``POST   /kb/conflicts/{id}/resolve``   kb.admin       mark handled
======================================  =============  ==========================

:mod:`routes_kb_feedback` (``/kb/feedback*``, R-9) and :mod:`routes_kb_approval`
(``/kb/approval/*``, the R-19 chain) are mounted on this router, so the KB admin
surface stays ONE router tree and ``app.py`` keeps its single ``include_router``.

Reads are ``kb.admin`` (the role matrix gives that role sight of rejected/retracted
content); MUTATIONS are the separate ``kb.faq.edit`` key, which defaults to the same
group but can be widened to a department contact without also granting document
upload/archive (R-28). Error envelope (R-6): one shape for the whole FAQ surface, built
in :mod:`_kb_faq_http`; ``PARAPHRASE_UNAVAILABLE`` (503) is the only code raised here.
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_faq_db as faqdb
from . import routes_kb_approval, routes_kb_faq_lifecycle, routes_kb_feedback
from ._kb_faq_http import (
    EDIT, READ, faq_errors, not_found, override_reason, require_faq_edit,
    require_row_version, unwrap_validation,
)
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_faq")

router = APIRouter(tags=["kb-faq"], default_response_class=KbJSONResponse)
# R-9 lives on its own module but under this router: one KB-admin router tree, and
# `app.py` keeps its single `include_router(routes_kb_faq.router)`.
router.include_router(routes_kb_feedback.router)
# R-19 approval chain: same FAQ surface (shared envelope + permissions), so mounting it
# here keeps `app.py` untouched.
router.include_router(routes_kb_approval.router)
# spec kb-doc-faq-lifecycle R-7 / R-8: Huỷ + Gỡ, same surface and envelope.
router.include_router(routes_kb_faq_lifecycle.router)


class FaqCreateBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    answer: str = Field(..., min_length=1, max_length=20000)
    #: MANDATORY source link (ADR-0055 §6b) — a manual FAQ always cites a document.
    source_document_id: int = Field(..., gt=0)
    section_id: int | None = Field(default=None, gt=0)
    paraphrases: list[str] = Field(default_factory=list, max_length=10)
    #: R-26b: the ``kb_unanswered`` row this FAQ answers. The backlog row is resolved
    #: only when the FAQ clears the FINAL approval stage — not here.
    source_unanswered_id: int | None = Field(default=None, gt=0)
    #: R-10b / D-14: the final stage adds past a refused grounding gate, with a reason.
    override_gate: bool = False
    override_reason: str = Field(default="", max_length=500)


class FaqPatchBody(BaseModel):
    question: str | None = Field(default=None, min_length=1, max_length=1000)
    answer: str | None = Field(default=None, min_length=1, max_length=20000)
    paraphrases: list[str] | None = Field(default=None, max_length=10)
    effective_from: str | None = None
    effective_to: str | None = None
    #: D-12: the version the screen showed (409 ``STALE_VERSION`` when stale).
    row_version: int | None = Field(default=None, ge=1)
    override_gate: bool = False
    override_reason: str = Field(default="", max_length=500)


class RowVersionBody(BaseModel):
    """D-12 / R-17: the version the screen showed — REQUIRED on every FAQ write
    (checked by ``require_row_version`` so a missing one answers the shared 422)."""

    row_version: int | None = Field(default=None, ge=1)


class RetractBody(RowVersionBody):
    """Under a chain this is Gỡ (R-8): ``reason`` is then mandatory."""

    reason: str = Field(default="", max_length=500)


class RequestChangesBody(RowVersionBody):
    """R-6 "Yêu cầu chỉnh sửa" (no-chain tenants only, D-4). ``note`` is MANDATORY —
    required by the STORE so a missing / blank note answers the shared envelope."""

    note: str = Field(default="", max_length=1000)


def _transition(action: str, p: Principal, faq_id: int, **kwargs) -> dict:
    """Run one lifecycle transition of :mod:`_kb_faq_db`; failures map to the ONE FAQ
    envelope (``_kb_faq_http.faq_errors``) — the same mapping for every door."""

    def run() -> dict | None:
        with kbdb.kb_connection() as conn:
            return getattr(faqdb, action)(conn, tenant_of(p), faq_id,
                                          actor=p.username, **kwargs)

    row = faq_errors(run)
    if row is None:
        raise not_found()
    return row


# ── FAQ reads ────────────────────────────────────────────────────────────────


@router.get("/kb/faq")
async def list_faq(
    status: str | None = None, origin: str | None = None,
    needs_review: bool | None = None, document_id: int | None = None,
    category_id: int | None = None, q: str | None = None,
    needs_dup_review: bool | None = None, limit: int = kbdb.LIST_LIMIT,
    review_state: list[str] | None = Query(default=None),
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """All derived + manual FAQ of the tenant, newest change first.

    Includes ``rejected`` / ``retracted`` rows on purpose: with no approval queue, the
    KB admin's only way to see what the gate refused is to list it (role matrix:
    "Quản trị KB — tất cả, kể cả nội dung rejected/đã gỡ").

    Filters (R-6 / R-12, all optional and ANDed): ``status`` — one of
    ``statuses`` in the response (``candidate`` = Nháp/Chờ duyệt, ``published`` =
    Đã duyệt, ``rejected`` = Từ chối, ``changes_requested`` = Yêu cầu chỉnh sửa,
    ``retracted``/``archived`` = đã rút/lưu trữ); ``document_id``;
    ``category_id`` — the SOURCE DOCUMENT's category, since an FAQ inherits it
    (AD-10: there is no ``kb_faq.category_id`` to drift from the document's);
    ``q`` — substring of question or answer, OR an FAQ id when the term is a bare
    integer (R-25: one search box, no ``?id=`` and no ``/kb/faq/search`` second path);
    ``needs_dup_review`` — HR's R-11 worklist; ``review_state`` — the shown states
    (R-2, repeatable, any of), applied before ``limit`` (#3102).

    Each row carries ``allowed_actions`` — the server's verdict on which buttons this
    caller may use (R-25/R-12), computed from the lifecycle status AND the Governance
    approval chain. The FE renders that set and derives nothing from ``status``. The
    full vocabulary is echoed in ``actions`` so the client never spells an action name.

    An unknown ``status`` / ``review_state`` is rejected, never silently ignored.
    """
    from ._kb_faq_list import list_faq_response

    return list_faq_response(
        p, status=status, origin=origin, needs_review=needs_review,
        document_id=document_id, category_id=category_id, q=q,
        needs_dup_review=needs_dup_review, limit=limit, review_state=review_state)


@router.get("/kb/faq/{faq_id}")
async def get_faq(
    faq_id: int, p: Principal = Depends(require_permission(READ)),
) -> dict:
    with kbdb.kb_connection() as conn:
        row = faqdb.detail(conn, tenant_of(p), faq_id)
    if row is None:
        raise not_found()
    return row


@router.get("/kb/faq/{faq_id}/revisions")
async def list_revisions(
    faq_id: int, limit: int = 50, p: Principal = Depends(require_permission(READ)),
) -> dict:
    from services.runtime.knowledge import faq_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if faq_store.get_faq(conn, tenant_id, faq_id) is None:
            raise not_found()
        return {"revisions": faq_store.list_revisions(
            conn, tenant_id, faq_id, limit=kbdb.clamp_limit(limit, maximum=200))}


# ── FAQ mutations ────────────────────────────────────────────────────────────


@router.post("/kb/faq")
async def create_faq(
    body: FaqCreateBody, p: Principal = Depends(require_faq_edit),
) -> dict:
    """Add a FAQ by hand (UC13): level 1 ⇒ Chờ duyệt, final stage ⇒ Đã duyệt through
    the grounding gate (R-9, R-10b). ``warnings`` lists suspected duplicates."""
    reason = override_reason(body.override_gate, body.override_reason)

    def run() -> dict:
        with kbdb.kb_connection() as conn:
            return faqdb.create_manual(
                conn, tenant_of(p), question=body.question, answer=body.answer,
                document_id=body.source_document_id, section_id=body.section_id,
                paraphrases=body.paraphrases, actor=p.username,
                source_unanswered_id=body.source_unanswered_id, roles=p.kb_claims,
                override_reason=reason)

    return faq_errors(run)


@router.patch("/kb/faq/{faq_id}")
async def patch_faq(
    faq_id: int, body: FaqPatchBody,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """Edit an FAQ. The row becomes ``origin='manual'`` and regeneration skips it.

    R-6: a row the reviewer sent back (``changes_requested``) returns to
    ``candidate`` on save — the fix waits for approval instead of going straight
    back in front of employees. Any other row keeps publishing on save
    (ADR-0055 §6b: editing IS the approval, there is no second queue). Either way
    the transition is journalled in ``kb_gate_log``.
    """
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
    except ValueError as exc:
        raise unwrap_validation(exc)
    return _transition("update_manual", p, faq_id, roles=p.kb_claims,
                       row_version=require_row_version(body.row_version),
                       override_reason=override_reason(body.override_gate,
                                                       body.override_reason), **changes)


@router.post("/kb/faq/{faq_id}/request-changes")
async def request_changes(
    faq_id: int, body: RequestChangesBody,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """R-6 "Yêu cầu chỉnh sửa" (MANDATORY note) — historical, no-chain tenants only:
    under a chain it answers 409 ``SEND_BACK_DISABLED`` (D-4, BR-04)."""
    return _transition("request_changes", p, faq_id, note=body.note, roles=p.kb_claims,
                       row_version=require_row_version(body.row_version))


@router.post("/kb/faq/{faq_id}/paraphrase-suggestions")
async def paraphrase_suggestions(
    faq_id: int, p: Principal = Depends(require_faq_edit),
) -> dict:
    """R-11: AI-suggested equivalent ways to ASK this FAQ. Saves NOTHING.

    Returns ``{"suggestions": [...], "model": "..."}`` — candidates the editor
    picks from (HITL); accepting them is an ordinary ``PATCH`` with the chosen
    ``paraphrases``, so nothing enters the index without a human. Suggestions
    already present on the row (or equal to its question) are filtered out.

    The model being unreachable is a 503 with ``message_vi`` — not an empty list,
    which the screen would read as "this FAQ needs no other phrasing".
    """
    from services.runtime.ai import kb_faq_paraphrase as paraphrase
    from services.runtime.knowledge import faq_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        raise not_found()
    try:
        outcome = paraphrase.suggest(
            question=str(row.get("question") or ""),
            answer=str(row.get("answer") or ""), tenant_id=tenant_id,
            existing=[str(x) for x in (row.get("paraphrases") or [])],
            actor=p.username)
    except paraphrase.ParaphraseUnavailable as exc:
        logger.warning("kb.faq.paraphrase faq=%s unavailable: %s", faq_id, exc)
        raise HTTPException(503, {
            "error": "PARAPHRASE_UNAVAILABLE",
            "message_vi": "Trợ lý chưa đề xuất được cách hỏi lúc này — vui lòng "
                          "thử lại sau ít phút.",
        })
    except ValueError as exc:
        raise unwrap_validation(exc)
    return {"faq_id": faq_id, **outcome}


@router.post("/kb/faq/{faq_id}/retract")
async def retract_faq(
    faq_id: int, body: RetractBody | None = None,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """Pull an FAQ out of T1 (soft — T2 still answers from the source document)."""
    body = body or RetractBody()
    return _transition("retract", p, faq_id, reason=body.reason, roles=p.kb_claims,
                       row_version=require_row_version(body.row_version))


@router.post("/kb/faq/{faq_id}/restore")
async def restore_faq(
    faq_id: int, body: RowVersionBody | None = None,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """Re-admit a retracted/rejected/sent-back FAQ — only if it still passes the gate.

    This is also the APPROVE door of the R-6 review loop: a ``candidate`` row (a
    fix submitted after "Yêu cầu chỉnh sửa") enters service through exactly the
    gate checks, so a human approval can never publish ungrounded text.
    """
    return _transition("restore", p, faq_id, roles=p.kb_claims,
                       row_version=require_row_version((body or RowVersionBody()).row_version))


@router.post("/kb/faq/{faq_id}/acknowledge")
async def acknowledge_faq(
    faq_id: int, body: RowVersionBody | None = None,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """Confirm a manual FAQ after its source changed — clears "cần xem lại"."""
    return _transition("acknowledge", p, faq_id, roles=p.kb_claims,
                       row_version=require_row_version((body or RowVersionBody()).row_version))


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
    decision: str | None = None, origin: Literal["human", "system"] | None = None,
    limit: int = kbdb.LIST_LIMIT, p: Principal = Depends(require_permission(READ)),
) -> dict:
    """The publish-gate journal, in the reader's departments (R-37); ``origin`` splits a
    person's decision from the gate's own (R-52 "Huỷ" vs "Cổng chặn")."""
    from services.runtime.knowledge import faq_store

    from . import _kb_read_scope

    with kbdb.kb_connection() as conn:
        return {"entries": faq_store.list_gate_log(
            conn, tenant_of(p), decision=decision, origin=origin,
            limit=kbdb.clamp_limit(limit), departments=_kb_read_scope.scope(conn, p))}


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
