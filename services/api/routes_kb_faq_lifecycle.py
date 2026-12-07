"""The two reasoned ends of an FAQ — Huỷ and Gỡ (spec kb-doc-faq-lifecycle R-7, R-8).

Mounted on :mod:`routes_kb_faq`'s router (ONE KB-admin router tree, ``app.py``
untouched), registered WITHOUT the ``/api`` prefix (rules §5.6). Both are FAQ writes:
``kb.faq.edit`` opens the surface, then the chain stage + department decide
(:mod:`services.runtime.knowledge.faq_delete`).

=================================  ===========  ================================
``POST /kb/faq/{id}/cancel``       kb.faq.edit  Huỷ — FAQ at Mở / Chờ duyệt
``POST /kb/faq/{id}/remove``       kb.faq.edit  Gỡ — FAQ Đã duyệt, final stage
``GET  /kb/faq/{id}/history``      kb.read      revisions + journal (R-20, BR-14)
``GET  /kb/me/permissions``        kb.read      my levels per department (ADR-0097)
=================================  ===========  ================================

Both require ``row_version`` (D-12). Errors are the shared FAQ envelope
(``_kb_faq_http.faq_errors``): 422 ``VALIDATION_ERROR`` (missing / unknown / archived
code, ``KHAC`` without a note, ``LOI_OCR`` on a non-OCR FAQ, note > 500), 409
``NOT_IN_CHAIN`` / ``NOT_PUBLISHED`` / ``FAQ_TERMINAL`` / ``STALE_VERSION``, 403
``FORBIDDEN_APPROVAL_STAGE`` / ``FINAL_STAGE_ONLY`` / ``FORBIDDEN_DEPARTMENT`` /
``ADMIN_READ_ONLY``, 404 ``FAQ_NOT_FOUND``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_faq_http import faq_errors, not_found, require_faq_edit, require_row_version
from . import (
    routes_kb_doc_lifecycle, routes_kb_faq_import, routes_kb_lifecycle_admin,
    routes_kb_quality, routes_kb_warnings,
)
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_faq_lifecycle")

router = APIRouter(tags=["kb-faq-lifecycle"], default_response_class=KbJSONResponse)
# spec kb-doc-faq-lifecycle S3: document lifecycle, quality metrics and lifecycle config
# routers share this mount so `app.py` / `routes_kb_admin.py` stay untouched.
router.include_router(routes_kb_doc_lifecycle.router)
router.include_router(routes_kb_quality.router)
router.include_router(routes_kb_lifecycle_admin.router)
router.include_router(routes_kb_warnings.router)
router.include_router(routes_kb_faq_import.router)   # kb-faq-excel-import (#2736)


class CancelBody(BaseModel):
    """``reason_code`` — an active ``kb_cancel_reason`` code; ``note`` mandatory when
    the code says so (``KHAC``), ≤ 500 characters."""

    reason_code: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=500)
    row_version: int | None = Field(default=None, ge=1)  # required: require_row_version


class RemoveBody(BaseModel):
    """``reason`` is mandatory (R-8); stored as ``removal_note`` with ``GO_LE``."""

    reason: str = Field(default="", max_length=500)
    row_version: int | None = Field(default=None, ge=1)  # required: require_row_version


def _run(action: str, p: Principal, faq_id: int, **kwargs) -> dict:
    from services.runtime.knowledge import faq_delete

    def run() -> dict | None:
        with kbdb.kb_connection() as conn:
            return getattr(faq_delete, action)(conn, tenant_of(p), faq_id,
                                               actor=p.username, roles=p.kb_claims, **kwargs)

    row = faq_errors(run)
    if row is None:
        raise not_found()
    logger.info("kb faq %s faq=%s actor=%s → status=%s", action, faq_id, p.username,
                row.get("status"))
    return row


@router.post("/kb/faq/{faq_id}/cancel")
async def cancel_faq(faq_id: int, body: CancelBody,
                     p: Principal = Depends(require_faq_edit)) -> dict:
    """Huỷ (R-7): status → rejected with the 6.3 attributes, immutable afterwards."""
    return _run("cancel_faq", p, faq_id, reason_code=body.reason_code, note=body.note,
                row_version=require_row_version(body.row_version))


@router.post("/kb/faq/{faq_id}/remove")
async def remove_faq(faq_id: int, body: RemoveBody,
                     p: Principal = Depends(require_faq_edit)) -> dict:
    """Gỡ lẻ (R-8 / UC10): Đã duyệt → retracted, ``removal_code = GO_LE``."""
    return _run("remove_faq", p, faq_id, reason=body.reason,
                row_version=require_row_version(body.row_version))


@router.get("/kb/faq/{faq_id}/history")
async def faq_history(faq_id: int,
                      p: Principal = Depends(require_permission("kb.read"))) -> dict:
    """One FAQ's revisions + its ``kb_gate_log`` lines (actor, role, stage, decision,
    reason, at). Department scope as ``/kb/warnings``: level holders read their departments, a
    platform admin every one; an FAQ of a category with no owner department only for
    ``kb.admin`` holders. Outside ⇒ 403 ``FORBIDDEN_DEPARTMENT``; unknown ⇒ 404."""
    from services.runtime.knowledge import department_access as access
    from services.runtime.knowledge.faq_history import history

    from .authz_evaluator import authorize

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = access.load_faq(conn, tenant_id, faq_id)
        if row is None:
            raise not_found()
        dept = row.get("department_slug") or None
        visible = access.visible_departments(conn, tenant_id, actor=p.username,
                                             roles=p.kb_claims)
        allowed = (authorize(p, "kb.admin").allow if dept is None
                   else visible is None or dept in visible)
        if not allowed:
            raise HTTPException(403, {
                "error": access.CODE_FORBIDDEN_DEPARTMENT, "department": dept,
                "message_vi": "Anh chị chỉ xem được lịch sử FAQ của phòng ban mình."})
        return history(conn, tenant_id, faq_id)


@router.get("/kb/me/permissions")
async def my_permissions(p: Principal = Depends(require_permission("kb.read"))) -> dict:
    """What the caller's token grants (ADR-0097, read-only): Cấp 1 / Cấp 2 per department
    from the IdP claims — nothing here is stored or editable in AgentOS."""
    from services.runtime.knowledge import department_access as access

    return access.my_permissions(p.kb_claims)


__all__ = ["router"]
