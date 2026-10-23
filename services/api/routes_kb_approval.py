"""KB FAQ approval-chain endpoints (spec kb-quality-wave-2 R-19 R-20 R-26b).

Mounted on :mod:`services.api.routes_kb_faq`'s router — the KB admin surface stays ONE
router tree and ``app.py`` keeps its single ``include_router``. Registered WITHOUT the
``/api`` prefix (ingress rewrite, rules.md §5.6).

=================================================  =============  =====================
``GET  /kb/approval/chain``                        kb.admin       the chain + my rights
``GET  /kb/approval/queue``                        kb.admin       what waits at a stage
``GET  /kb/approval/stages``                       kb.admin       the chain AS CONFIGURED
``POST /kb/approval/stages``                       kb.admin       add / re-configure a step
``PATCH /kb/approval/stages/{id}``                 kb.admin       re-word · reorder · archive
``POST /kb/approval/faq/{id}/submit``              kb.faq.edit    (re-)enter at stage 1
``POST /kb/approval/faq/{id}/approve``             kb.faq.edit    per_question verdict
``POST /kb/approval/faq/{id}/reject``              kb.faq.edit    refuse (reason req.)
``POST /kb/approval/documents/{id}/approve``       kb.faq.edit    per_document release
=================================================  =============  =====================

**Why ``kb.faq.edit`` gates every mutation and not a new ``kb.faq.approve`` key.** The
permission answers "may this person touch FAQ at all"; WHO may approve at a given step
is the stage's ``role`` column — DATA, enforced by :mod:`faq_approval`. A second
permission key would duplicate that decision in a place HR cannot edit, and would drift
the moment a stage's role changes.

"Yêu cầu chỉnh sửa" is deliberately NOT here: ``POST /kb/faq/{id}/request-changes``
already exists on the FAQ router and now delegates to the same engine, so there is one
door per action.

Errors use the shared FAQ envelope (``error`` + ``message_vi``, :mod:`_kb_faq_http`):
409 for a chain-state refusal with the engine's machine code (``NOT_IN_CHAIN``,
``WRONG_GRANULARITY``, ``NOTHING_PENDING``, ``NO_CHAIN``, ``STAGE_NOT_FOUND``,
``ALREADY_PUBLISHED``), 403 ``FORBIDDEN_APPROVAL_STAGE`` / ``STAGE_NOT_EDITABLE`` when
the step belongs to another role, 404 ``FAQ_NOT_FOUND``, 422 ``VALIDATION_ERROR`` for a
missing mandatory reason.

**R-13 — the chain is scoped by business CATEGORY, and admins edit it here.** The three
``/kb/approval/stages`` routes are that surface (``kb.admin``; no ``DELETE`` —
``status='archived'`` is the soft-delete, rules §5.3), rendered as a TAB of
``/kb-admin`` rather than a new nav item (AD-4). Three codes are new: 409
``STAGE_AMBIGUOUS`` (a step configured only per category, asked for without one — the
system does not pick for you), 403 ``FORBIDDEN_SOD`` (the step demands someone other
than the person who moved this FAQ through the previous step), 409 ``STAGE_IS_SHARED``
(a shared row is read-only; override it by posting the same ``stage_key``). Every write
re-checks the R-12 invariant (D-A2) and answers 422 with ``applied: true`` if it left a
step nobody can decide — ``_kb_faq_http.stage_written``.

**``sod_mode`` is the step's separation-of-duties POLICY, as data** (spec
kb-faq-admin-restore R-9, OQ-1 (b)): ``off`` (default = v2) · ``no_prev_actor``
(403 ``FORBIDDEN_SOD``) · ``no_self_edit`` (403 ``FORBIDDEN_SELF_APPROVAL``: whoever
wrote or last rewrote the FAQ may not pass it forward at that step). The vocabulary is
validated against ``approval_chain.SOD_MODES`` (owned by the CHECK in
``migrations.kb_sod_self_edit``) and shipped as ``sod_modes`` with the list. Every
create/patch — a ``sod_mode`` change included — is audited in ``audit_events``
(``kb.approval_stage.write``, actor + tenant + the row's ``sod_mode``) by
``stage_written``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_faq_http import (
    READ, chain_conflict, chain_forbidden, chain_warnings, not_found,
    not_found_stage, require_faq_edit, shared_stage_409, stage_written,
    unwrap_validation,
)
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_approval")

router = APIRouter(tags=["kb-faq-approval"], default_response_class=KbJSONResponse)


class DecisionBody(BaseModel):
    """A stage's verdict. ``note`` is free text journalled with the decision."""

    note: str = Field(default="", max_length=1000)


class RejectBody(BaseModel):
    """``reason`` is MANDATORY — enforced by the engine so the message is Vietnamese and
    arrives in the same ``VALIDATION_ERROR`` envelope as every other refused save."""

    reason: str = Field(default="", max_length=500)


class DocumentApprovalBody(BaseModel):
    """``stage`` is the ``stage_key`` the screen is showing; omit it to let the engine
    pick the lowest-``ord`` waiting stage this caller may act on."""

    stage: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=1000)


class StageBody(BaseModel):
    """One approval step as the admin screen sends it (R-13 (2)).

    ``stage_key`` is the machine id that travels on ``?stage=`` — English ASCII
    kebab-case (rules §13.1); ``label`` is the Vietnamese wording people read.
    ``category`` is a ``kb_category.slug``: omit it for the SHARED floor that applies
    to every category. ``role`` must be a role identity (``hr.lead``) — a display label
    pasted here would create a step nobody can ever decide (R-12).
    """

    stage_key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=200)
    role: str = Field(..., min_length=1, max_length=64)
    category: str = Field(default="", max_length=80)
    granularity: str = Field(default="per_question", max_length=20)
    can_edit: bool = False
    ord: int = Field(default=10, ge=1, le=100_000)
    sod_mode: str = Field(default="off", max_length=20)
    status: str = Field(default="active", max_length=20)


class StagePatch(BaseModel):
    """``stage_key`` and ``category`` are absent on purpose: both identify the queue
    people have open, so they are not patchable — archive the row and create the new
    one. ``status='archived'`` IS the delete (soft, rules §5.3)."""

    label: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=64)
    granularity: str | None = Field(default=None, max_length=20)
    can_edit: bool | None = None
    ord: int | None = Field(default=None, ge=1, le=100_000)
    sod_mode: str | None = Field(default=None, max_length=20)
    status: str | None = Field(default=None, max_length=20)


@router.get("/kb/approval/stages")
async def list_approval_stages(
    include_archived: bool = False,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """The chain AS CONFIGURED — every row this tenant can see (R-13 (2)).

    Not a resolved chain: the screen shows the shared floor and the per-category rows
    side by side, because deciding which categories get which steps is the whole point
    of this surface. ``warnings`` is D-A2's — a step whose role lost the permission is
    shown as broken HERE, where it can be repaired. Vocabularies ride along so the FE
    never re-spells them.
    """
    from . import _kb_approval_db as stagedb

    with kbdb.kb_connection() as conn:
        rows = stagedb.list_stages(conn, tenant_of(p),
                                   include_archived=include_archived)
        found = chain_warnings(conn, tenant_of(p))
    return {"stages": rows, "total": len(rows), "warnings": found,
            **stagedb.vocabularies()}


@router.post("/kb/approval/stages")
async def create_approval_stage(
    body: StageBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Create — or re-configure — one step for THIS tenant.

    Re-posting an existing ``(category, stage_key)`` edits that row; posting a
    ``stage_key`` that exists only as a SHARED seed creates this tenant's override,
    which is how one unit changes a step the others keep (the ``POST /kb/categories``
    contract, applied to the chain).
    """
    from . import _kb_approval_db as stagedb

    try:
        with kbdb.kb_connection() as conn:
            row = stagedb.create_stage(
                conn, tenant_of(p), stage_key=body.stage_key, label=body.label,
                role=body.role, granularity=body.granularity, can_edit=body.can_edit,
                ord_=body.ord, sod_mode=body.sod_mode, status=body.status,
                category_id=stagedb.resolve_category(conn, tenant_of(p), body.category))
            return stage_written(conn, tenant_of(p), p.username, row)
    except ValueError as exc:
        raise unwrap_validation(exc)


@router.patch("/kb/approval/stages/{stage_id}")
async def patch_approval_stage(
    stage_id: int, body: StagePatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Re-word / re-point / reorder / ARCHIVE a step owned by this tenant.

    A SHARED row is read-only here and answers **409 ``STAGE_IS_SHARED``** with the
    remedy: one unit's admin must not re-point a step another unit's FAQ are waiting
    at, so the way to change it for yourself is to ``POST`` the same ``stage_key``.
    404 when the id is not visible at all — the two are told apart by reading the row
    back, so a wrong id never masquerades as a permission problem.
    """
    from . import _kb_approval_db as stagedb

    try:
        with kbdb.kb_connection() as conn:
            row = stagedb.update_stage(
                conn, tenant_of(p), stage_id, label=body.label, role=body.role,
                granularity=body.granularity, can_edit=body.can_edit, ord_=body.ord,
                sod_mode=body.sod_mode, status=body.status)
            if row is not None:
                return stage_written(conn, tenant_of(p), p.username, row)
            existing = stagedb.get_stage(conn, tenant_of(p), stage_id)
    except ValueError as exc:
        raise unwrap_validation(exc)
    if existing is None:
        raise not_found_stage(stage_id)
    raise shared_stage_409(existing)


@router.get("/kb/approval/chain")
async def approval_chain(
    category: str = "", p: Principal = Depends(require_permission(READ)),
) -> dict:
    """The chain that governs ``?category=<slug>`` (omit it for the floor), plus what
    this caller may do at each step.

    The screen renders the steps from this response and never hardcodes them: switching
    HR from 3 levels to 2 is a data edit, so a FE that counted stages would be wrong the
    day after. ``pending_total`` feeds the per-stage badge, ``can_act`` /
    ``can_edit_here`` decide which buttons exist, ``granularity`` decides WHICH button
    (per question vs release the whole document).

    Two R-13 additions: the chain is resolved for a CATEGORY (an unknown slug is 422,
    never silently the floor), and ``warnings`` carries D-A2 so the screen can say
    "nobody can decide at this step" instead of showing an empty queue that reads as
    "nothing to do".
    """
    from . import _kb_approval_db as stagedb
    from services.runtime.knowledge import faq_approval

    try:
        with kbdb.kb_connection() as conn:
            tenant_id = tenant_of(p)
            category_id = stagedb.resolve_category(conn, tenant_id, category)
            resolved = faq_approval.resolve_chain(conn, tenant_id,
                                                  category_id=category_id)
            counts = faq_approval.pending_counts(conn, tenant_id)
            found = chain_warnings(conn, tenant_id)
    except ValueError as exc:
        raise unwrap_validation(exc)
    chain = resolved.stages
    return {
        "stages": [{**stage.as_dict(), "pending_total": sum(counts.get(i, 0) for i in stage.ids),
                    "can_act": faq_approval.may_act(stage, p.roles),
                    "can_edit_here": faq_approval.may_edit(stage, p.roles),
                    "is_final": faq_approval.is_final(chain, stage)} for stage in chain],
        "final_stage_key": chain[-1].stage_key if chain else "",
        "granularities": [faq_approval.GRANULARITY_PER_QUESTION,
                          faq_approval.GRANULARITY_PER_DOCUMENT],
        "category_slug": category,
        # A step that exists only per category, asked for without one: reported, never
        # guessed (a verdict path answers 409 ``STAGE_AMBIGUOUS`` for the same state).
        "ambiguous": [{"stage_key": a.stage_key, "category_ids": list(a.category_ids),
                       "category_labels": list(a.category_labels),
                       "code": faq_approval.CODE_STAGE_AMBIGUOUS,
                       "message_vi": a.message_vi} for a in resolved.ambiguous],
        "warnings": found,
    }



@router.get("/kb/approval/queue")
async def approval_queue(
    stage: str, category: str = "", document_id: int | None = None,
    limit: int = kbdb.LIST_LIMIT, p: Principal = Depends(require_permission(READ)),
) -> dict:
    """FAQ waiting at one stage (``?stage=<stage_key>``), newest change first.

    Rows in ``candidate`` AND ``changes_requested`` are both "waiting here": the second
    is a row an upper stage sent back, and hiding it would lose the work. An unknown
    ``stage`` answers 409 ``STAGE_NOT_FOUND`` rather than an empty list — an empty queue
    for a typo'd filter reads as "nothing to do".

    ``?category=`` resolves the SAME chain the tab came from (R-13): a step that exists
    only in the finance chain is not a step of the floor chain, and answering its queue
    from the wrong chain would show one unit's work under another unit's tab.
    """
    from . import _kb_approval_db as stagedb
    from services.runtime.knowledge import faq_approval

    try:
        with kbdb.kb_connection() as conn:
            tenant_id = tenant_of(p)
            chain = faq_approval.resolve_chain(
                conn, tenant_id,
                category_id=stagedb.resolve_category(conn, tenant_id, category),
            ).require()
            target = faq_approval.stage_by_key(chain, stage)
            if target is None:
                raise faq_approval.ChainStateError(
                    f"Không có bước duyệt {stage!r} đang hoạt động.",
                    code="STAGE_NOT_FOUND", status=str(stage))
            rows = faq_approval.pending_for_stage(
                conn, tenant_id, target, document_id=document_id,
                limit=kbdb.clamp_limit(limit))
    except faq_approval.ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)
    return {"stage": {**target.as_dict(),
                      "can_act": faq_approval.may_act(target, p.roles),
                      "can_edit_here": faq_approval.may_edit(target, p.roles),
                      "is_final": faq_approval.is_final(chain, target)},
            "faq": rows, "total": len(rows)}


def _decide(action: str, p: Principal, faq_id: int, **kwargs) -> dict:
    """Run one engine transition and shape its failures into the FAQ envelope."""
    from services.runtime.knowledge import faq_approval

    try:
        with kbdb.kb_connection() as conn:
            row = getattr(faq_approval, action)(
                conn, tenant_of(p), faq_id, actor=p.username, roles=p.roles, **kwargs)
    except faq_approval.ChainRoleError as exc:
        raise chain_forbidden(exc)
    except faq_approval.ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)
    if row is None:
        raise not_found()
    logger.info("kb approval %s faq=%s actor=%s → status=%s stage=%s",
                action, faq_id, p.username, row.get("status"),
                row.get("approval_stage_id"))
    return row


@router.post("/kb/approval/faq/{faq_id}/submit")
async def submit_faq(faq_id: int, p: Principal = Depends(require_faq_edit)) -> dict:
    """Put an FAQ (back) into the chain at stage 1 — "gửi duyệt".

    Generated and hand-written FAQ enter the chain on creation, so this is the door for
    a row that fell out of it (rejected, or written before the chain existed).
    """
    return _decide("submit", p, faq_id)


@router.post("/kb/approval/faq/{faq_id}/approve")
async def approve_faq(
    faq_id: int, body: DecisionBody | None = None,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """This stage approves ONE question (``per_question`` stages).

    Passing the FINAL stage publishes — the only path to T1. A ``per_document`` stage
    answers 409 ``WRONG_GRANULARITY``: how a step reviews is its data, not the caller's
    choice.
    """
    return _decide("approve", p, faq_id, note=(body.note if body else ""))


@router.post("/kb/approval/faq/{faq_id}/reject")
async def reject_faq(
    faq_id: int, body: RejectBody, p: Principal = Depends(require_faq_edit),
) -> dict:
    """This stage refuses the FAQ (reason MANDATORY, journalled with stage + role)."""
    return _decide("reject", p, faq_id, reason=body.reason)


@router.post("/kb/approval/documents/{document_id}/approve")
async def approve_document(
    document_id: int, body: DocumentApprovalBody | None = None,
    p: Principal = Depends(require_faq_edit),
) -> dict:
    """Approve EVERY waiting question of one document (``per_document`` stages).

    The HR director's release: the whole FAQ set of a policy moves together in one
    transaction, so employees never see half a document. Returns which ids went live and
    which moved on, plus the next stage (``null`` = this was the release).
    """
    from services.runtime.knowledge import faq_approval

    try:
        with kbdb.kb_connection() as conn:
            result = faq_approval.approve_document(
                conn, tenant_of(p), document_id, actor=p.username, roles=p.roles,
                stage_key=(body.stage if body else ""),
                note=(body.note if body else ""))
    except faq_approval.ChainRoleError as exc:
        raise chain_forbidden(exc)
    except faq_approval.ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)
    logger.info("kb approval document=%s actor=%s published=%s advanced=%s",
                document_id, p.username, len(result["published_faq_ids"]),
                len(result["advanced_faq_ids"]))
    return result


__all__ = ["router"]
