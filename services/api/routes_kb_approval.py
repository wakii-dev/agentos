"""KB FAQ approval-chain endpoints (spec kb-quality-wave-2 R-19 R-20 R-26b).

Mounted on :mod:`services.api.routes_kb_faq`'s router — the KB admin surface stays ONE
router tree and ``app.py`` keeps its single ``include_router``. Registered WITHOUT the
``/api`` prefix (ingress rewrite, rules.md §5.6).

=================================================  =============  =====================
``GET  /kb/approval/chain``                        kb.admin       the chain + my rights
``GET  /kb/approval/queue``                        kb.admin       what waits at a stage
``GET  /kb/approval/stages``                       kb.admin       the chain AS CONFIGURED
``POST /kb/approval/stages``                       kb.config      add / re-configure a step
``PATCH /kb/approval/stages/{id}``                 kb.config      re-word · reorder · archive
``POST /kb/approval/faq/{id}/submit``              kb.faq.edit    (re-)enter at stage 1
``POST /kb/approval/faq/{id}/approve``             kb.faq.edit    per_question verdict
``POST /kb/approval/faq/{id}/reject``              kb.faq.edit    alias of cancel (code)
``POST /kb/approval/documents/{id}/approve``       kb.faq.edit    per_document release
=================================================  =============  =====================

``kb.faq.edit`` gates every mutation; WHO approves at a step is the stage's ``role`` (DATA).

Errors (``error`` + ``message_vi``, ``faq_errors``): 409 ``NOT_IN_CHAIN`` /
``WRONG_GRANULARITY`` / ``NOTHING_PENDING`` / ``NO_CHAIN`` / ``STAGE_NOT_FOUND`` /
``STAGE_AMBIGUOUS`` / ``FAQ_TERMINAL`` / ``STALE_VERSION`` / ``CHAIN_FIXED``, 403
``FORBIDDEN_APPROVAL_STAGE`` / ``FORBIDDEN_SOD`` / ``FORBIDDEN_DEPARTMENT`` /
``DEPARTMENT_REQUIRED`` / ``ADMIN_READ_ONLY`` / ``FINAL_STAGE_ONLY`` /
``OVERRIDE_FORBIDDEN``, 404 ``FAQ_NOT_FOUND``, 422 ``VALIDATION_ERROR`` / ``GATE_BLOCKED``.

**The chain is scoped by business CATEGORY (R-13); platform admins edit it here**
(``kb.config``; ``status='archived'`` = soft delete; 409 ``STAGE_IS_SHARED`` for a shared
row; a lifecycle category's 2-level shape is fixed, v2 R-27). Every write re-checks R-12
(422 + ``applied: true`` if it left a step nobody can decide); audited as
``kb.approval_stage.write``. Skip-ahead ``can_act``, department queues (R-4), D-12.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from services.runtime.knowledge.approval_chain import ChainStateError

from . import _kb_db as kbdb
from ._kb_faq_http import (
    EDIT, READ, chain_conflict, chain_warnings, faq_errors, not_found, not_found_stage,
    override_reason, require_faq_edit, require_row_version, shared_stage_409, stage_written,
    unwrap_validation,
)
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

CONFIG = "kb.config"
logger = logging.getLogger("agentos.api.routes_kb_approval")

router = APIRouter(tags=["kb-faq-approval"], default_response_class=KbJSONResponse)


class DecisionBody(BaseModel):
    """A stage's verdict. ``row_version`` = the version the screen showed (D-12, 409
    ``STALE_VERSION`` when stale). ``override_gate`` + ``override_reason``: the final
    stage releasing past a refused grounding gate (D-14, direct approve at Mở)."""

    note: str = Field(default="", max_length=1000)
    row_version: int | None = Field(default=None, ge=1)
    override_gate: bool = False
    override_reason: str = Field(default="", max_length=500)


class RejectBody(BaseModel):
    """ALIAS of ``POST /kb/faq/{id}/cancel`` (R-7): ``reason_code`` is MANDATORY (an
    active ``kb_cancel_reason`` code); ``reason`` (legacy free text) becomes the note."""

    reason_code: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=500)
    reason: str = Field(default="", max_length=500)
    row_version: int | None = Field(default=None, ge=1)


class DocumentApprovalBody(BaseModel):
    """``stage`` is the ``stage_key`` the screen is showing; omit it to let the engine
    pick the lowest-``ord`` waiting stage this caller may act on. ``row_versions``
    (faq id → version, D-12) is REQUIRED and checked per question."""

    stage: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=1000)
    row_versions: dict[int, int] | None = None


class StageBody(BaseModel):
    """One approval step (R-13 (2)): ``stage_key`` English kebab-case (``?stage=``);
    ``category`` a ``kb_category.slug`` (omit = SHARED floor); ``role`` a role identity
    (a display label would create a step nobody can decide, R-12)."""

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
    """``stage_key`` / ``category`` are not patchable (they identify an open queue —
    archive and re-create); ``status='archived'`` IS the delete (soft, rules §5.3)."""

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
    """The chain AS CONFIGURED (not resolved) — every row this tenant can see (R-13 (2));
    ``warnings`` (D-A2) shows broken steps where they are repaired; vocabularies ride along."""
    from . import _kb_approval_db as stagedb

    with kbdb.kb_connection() as conn:
        rows = stagedb.list_stages(conn, tenant_of(p),
                                   include_archived=include_archived)
        found = chain_warnings(conn, tenant_of(p))
    return {"stages": rows, "total": len(rows), "warnings": found,
            **stagedb.vocabularies()}


@router.post("/kb/approval/stages")
async def create_approval_stage(
    body: StageBody, p: Principal = Depends(require_permission(CONFIG)),
) -> dict:
    """Create — or re-configure — one step for THIS tenant.

    Re-posting an existing ``(category, stage_key)`` edits that row; posting a SHARED
    seed's ``stage_key`` creates this tenant's override (``POST /kb/categories`` contract).
    A lifecycle category's chain shape is fixed (409 ``CHAIN_FIXED``, D-16).
    """
    from services.runtime.knowledge import chain_shape

    from . import _kb_approval_db as stagedb

    try:
        with kbdb.kb_connection() as conn:
            category_id = stagedb.resolve_category(conn, tenant_of(p), body.category)
            chain_shape.guard_create(conn, tenant_of(p), category_id=category_id,
                                     stage_key=body.stage_key,
                                     **chain_shape.shape_changes(body))
            row = stagedb.create_stage(
                conn, tenant_of(p), stage_key=body.stage_key, label=body.label,
                role=body.role, granularity=body.granularity, can_edit=body.can_edit,
                ord_=body.ord, sod_mode=body.sod_mode, status=body.status,
                category_id=category_id)
            return stage_written(conn, tenant_of(p), p.username, row)
    except ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)


@router.patch("/kb/approval/stages/{stage_id}")
async def patch_approval_stage(
    stage_id: int, body: StagePatch,
    p: Principal = Depends(require_permission(CONFIG)),
) -> dict:
    """Re-word / re-point / reorder / ARCHIVE a step owned by this tenant.

    A SHARED row answers **409 ``STAGE_IS_SHARED``** (remedy: ``POST`` the same
    ``stage_key``); a fixed chain's shape **409 ``CHAIN_FIXED``**; 404 when not visible.
    """
    from services.runtime.knowledge import chain_shape

    from . import _kb_approval_db as stagedb

    try:
        with kbdb.kb_connection() as conn:
            chain_shape.guard_patch(conn, tenant_of(p),
                                    stagedb.get_stage(conn, tenant_of(p), stage_id),
                                    **chain_shape.shape_changes(body))
            row = stagedb.update_stage(
                conn, tenant_of(p), stage_id, label=body.label, role=body.role,
                granularity=body.granularity, can_edit=body.can_edit, ord_=body.ord,
                sod_mode=body.sod_mode, status=body.status)
            if row is not None:
                return stage_written(conn, tenant_of(p), p.username, row)
            existing = stagedb.get_stage(conn, tenant_of(p), stage_id)
    except ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)
    if existing is None:
        raise not_found_stage(stage_id)
    raise shared_stage_409(existing)


def _visible(conn, tenant_id: str, p: Principal):
    """R-4 worklists: the caller's departments (``None`` = all, platform admin)."""
    from services.runtime.knowledge import department_access as access

    return access.visible_departments(conn, tenant_id, actor=p.username, roles=p.kb_claims)


def _scoped(conn, tenant_id: str, p: Principal, category_id) -> tuple[str, ...]:
    """The caller's roles for ``category_id``'s department (no category = the floor: any
    of the token's departments); none without a level (buttons off, steps shown)."""
    from services.runtime.knowledge import department_access as access

    try:
        if category_id is None:
            return access.scope_roles_any(conn, tenant_id, actor=p.username, roles=p.kb_claims)
        return access.scope_roles(conn, tenant_id, actor=p.username, roles=p.kb_claims,
                                  department=access.owner_department(conn, tenant_id,
                                                                     category_id))
    except access.DepartmentDenied:
        return ()


@router.get("/kb/approval/chain")
async def approval_chain(
    category: str = "", p: Principal = Depends(require_permission(READ)),
) -> dict:
    """The chain governing ``?category=<slug>`` (floor without it) + what THIS caller
    may do at each step (skip-ahead + department, R-4). The screen renders steps from
    here, never a hardcoded list; ``ambiguous`` / ``warnings`` report, never guess."""
    from . import _kb_approval_db as stagedb
    from services.runtime.knowledge import faq_approval

    try:
        with kbdb.kb_connection() as conn:
            tenant_id = tenant_of(p)
            category_id = stagedb.resolve_category(conn, tenant_id, category)
            resolved = faq_approval.resolve_chain(conn, tenant_id,
                                                  category_id=category_id)
            counts = faq_approval.pending_counts(
                conn, tenant_id, departments=_visible(conn, tenant_id, p))
            scoped = _scoped(conn, tenant_id, p, category_id)
            found = chain_warnings(conn, tenant_id)
    except ValueError as exc:
        raise unwrap_validation(exc)
    chain = resolved.stages
    return {
        "stages": [{**stage.as_dict(), "pending_total": sum(counts.get(i, 0) for i in stage.ids),
                    "can_act": faq_approval.acted_through(chain, stage, scoped) is not None,
                    "can_edit_here": bool(stage.can_edit) and faq_approval.acted_through(
                        chain, stage, scoped) is not None,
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
    """FAQ waiting at one stage of the ``?category=`` chain (``candidate`` +
    ``changes_requested``), only the caller's departments (R-4), each row with its
    ``row_version`` + ``allowed_actions`` (as ``GET /kb/faq``). Unknown stage ⇒ 409
    ``STAGE_NOT_FOUND`` (an empty list for a typo would read "nothing to do")."""
    from services.runtime.knowledge import faq_actions, faq_approval

    from . import _kb_approval_db as stagedb
    from .authz_evaluator import authorize

    try:
        with kbdb.kb_connection() as conn:
            tenant_id = tenant_of(p)
            category_id = stagedb.resolve_category(conn, tenant_id, category)
            chain = faq_approval.resolve_chain(conn, tenant_id,
                                               category_id=category_id).require()
            target = faq_approval.stage_by_key(chain, stage)
            if target is None:
                raise faq_approval.ChainStateError(
                    f"Không có bước duyệt {stage!r} đang hoạt động.",
                    code="STAGE_NOT_FOUND", status=str(stage))
            rows = faq_approval.pending_for_stage(
                conn, tenant_id, target, document_id=document_id,
                limit=kbdb.clamp_limit(limit), departments=_visible(conn, tenant_id, p))
            acts = faq_approval.acted_through(
                chain, target, _scoped(conn, tenant_id, p, category_id)) is not None
            faq_actions.actions_for_rows(conn, tenant_id, rows, actor=p.username,
                                         roles=p.kb_claims, is_editor=authorize(p, EDIT).allow)
    except faq_approval.ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        raise unwrap_validation(exc)
    return {"stage": {**target.as_dict(), "can_act": acts,
                      "can_edit_here": bool(target.can_edit) and acts,
                      "is_final": faq_approval.is_final(chain, target)},
            "faq": rows, "total": len(rows)}


def _decide(action: str, p: Principal, faq_id: int, **kwargs) -> dict:
    """Run one engine transition (``approve`` goes through ``_kb_faq_db`` so the
    grounding gate is wired in) and shape its failures into the FAQ envelope."""
    from services.runtime.knowledge import faq_approval

    from . import _kb_faq_db as faqdb

    owner = faqdb if action in ("approve", "submit") else faq_approval

    def run() -> dict | None:
        with kbdb.kb_connection() as conn:
            return getattr(owner, action)(conn, tenant_of(p), faq_id, actor=p.username,
                                          roles=p.kb_claims, **kwargs)

    row = faq_errors(run)
    if row is None:
        raise not_found()
    logger.info("kb approval %s faq=%s actor=%s → status=%s stage=%s",
                action, faq_id, p.username, row.get("status"),
                row.get("approval_stage_id"))
    return row


@router.post("/kb/approval/faq/{faq_id}/submit")
async def submit_faq(faq_id: int, body: DecisionBody | None = None,
                     p: Principal = Depends(require_faq_edit)) -> dict:
    """Put an FAQ (back) into the chain at stage 1 — "gửi duyệt".

    Generated and hand-written FAQ enter the chain on creation, so this is the door for
    a row that fell out of it (rejected, or written before the chain existed).
    """
    return _decide("submit", p, faq_id,
                   row_version=require_row_version((body or DecisionBody()).row_version))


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
    body = body or DecisionBody()
    return _decide("approve", p, faq_id, note=body.note,
                   row_version=require_row_version(body.row_version),
                   override_reason=override_reason(body.override_gate, body.override_reason))


@router.post("/kb/approval/faq/{faq_id}/reject")
async def reject_faq(
    faq_id: int, body: RejectBody, p: Principal = Depends(require_faq_edit),
) -> dict:
    """Alias of Huỷ (R-7): ``reason_code`` mandatory (422 without), journalled."""
    return _decide("reject", p, faq_id, reason_code=body.reason_code, note=body.note,
                   reason=body.reason, row_version=require_row_version(body.row_version))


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

    body = body or DocumentApprovalBody()
    require_row_version(body.row_versions, "row_versions")

    def run() -> dict:
        with kbdb.kb_connection() as conn:
            return faq_approval.approve_document(
                conn, tenant_of(p), document_id, actor=p.username, roles=p.kb_claims,
                stage_key=body.stage, note=body.note, row_versions=body.row_versions)

    result = faq_errors(run)
    logger.info("kb approval document=%s actor=%s published=%s advanced=%s",
                document_id, p.username, len(result["published_faq_ids"]),
                len(result["advanced_faq_ids"]))
    return result


__all__ = ["router"]
