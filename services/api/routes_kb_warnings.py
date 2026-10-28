"""Cảnh báo vòng đời KB cho Portal: văn bản thiếu FAQ (BR-06), cutover hoãn quá hạn, OCR quá SLA,
sắp hết hiệu lực (spec kb-doc-faq-lifecycle R-15, T-6).

Mounted under `routes_kb_faq_lifecycle.router` (one KB router tree; `app.py` untouched),
registered WITHOUT the ``/api`` prefix (rules §5.6). The Portal is the guaranteed channel
(OQ-5): R-15 is met by these two reads, whatever happens to the message channel.

==============================  =======  ==================================================
``GET /kb/warnings/counts``     kb.read  ``{counts: {kind: n}, total, day}``
``GET /kb/warnings``            kb.read  ``{items: [...], counts, day}`` — ``?kind=&department=``
==============================  =======  ==================================================

Scope (R-4, D-15): a platform admin reads every department; anyone else reads the
departments their token gives them a level in (``department_access.visible_departments``, ADR-0097).
Rows of a category with NO owner department are shown only to ``kb.admin`` holders —
an ordinary ``kb.read`` employee must not learn titles of documents outside their
department. Lists are computed by :mod:`services.runtime.knowledge.kb_warnings` — the
SAME SQL the daily job reminds from. Errors: 422 ``VALIDATION_ERROR`` on an unknown
``kind``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


def _read(p: Principal, kind: str, department: str) -> dict:
    from services.runtime.knowledge import department_access, kb_warnings

    from .authz_evaluator import authorize

    kinds = tuple(k for k in (kind or "").split(",") if k.strip())
    unknown = sorted(set(kinds) - set(kb_warnings.WARNING_KINDS))
    if unknown:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"kind": f"không hỗ trợ: {unknown}"},
            "message_vi": "Loại cảnh báo không hợp lệ.",
            "allowed": list(kb_warnings.WARNING_KINDS)})
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        departments = department_access.visible_departments(
            conn, tenant_id, actor=p.username, roles=p.kb_claims)
        if department.strip():
            wanted = frozenset({department.strip()})
            departments = wanted if departments is None else departments & wanted
        today = kb_warnings.business_today(conn)
        lists = kb_warnings.list_warnings(
            conn, tenant_id, today, kinds=kinds, departments=departments,
            include_unowned=not department.strip() and authorize(p, "kb.admin").allow)
    return {"day": today.isoformat(), "lists": lists}


@router.get("/kb/warnings/counts")
async def warning_counts(p: Principal = Depends(require_permission("kb.read"))) -> dict:
    """Số đếm theo loại cảnh báo trong phạm vi phòng ban của người xem (R-15)."""
    data = _read(p, "", "")
    counts = {kind: len(items) for kind, items in data["lists"].items()}
    return {"day": data["day"], "counts": counts, "total": sum(counts.values())}


@router.get("/kb/warnings")
async def warning_list(
    kind: str = Query(default="", max_length=200),
    department: str = Query(default="", max_length=100),
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """Danh sách cảnh báo: mỗi mục có ``document_id``, ``display_code``, ``title``,
    ``since``, ``department_slug`` (+ ``pending_faq`` cho cutover hoãn)."""
    data = _read(p, kind, department)
    items = [item for kind_items in data["lists"].values() for item in kind_items]
    return {"day": data["day"], "items": items,
            "counts": {k: len(v) for k, v in data["lists"].items()}}


__all__ = ["router"]
