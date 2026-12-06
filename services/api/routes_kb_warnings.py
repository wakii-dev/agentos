"""Cảnh báo vòng đời KB cho Portal: văn bản thiếu FAQ (BR-06), cutover hoãn quá hạn, OCR quá SLA,
sắp hết hiệu lực, quyền xem không có trong danh bạ (spec kb-doc-faq-lifecycle R-15, T-6;
kb-audience-directory-picker R-7).

Mounted under `routes_kb_faq_lifecycle.router` (one KB router tree; `app.py` untouched),
registered WITHOUT the ``/api`` prefix (rules §5.6). The Portal is the guaranteed channel
(OQ-5): R-15 is met by these two reads, whatever happens to the message channel.

==============================  =======  ==================================================
``GET /kb/warnings/counts``     kb.read  ``{counts: {kind: n}, total, unavailable, day}``
``GET /kb/warnings``            kb.read  ``{items: [...], counts, unavailable, day}`` —
                                         ``?kind=&department=``
==============================  =======  ==================================================

Scope (R-4, D-15): a platform admin reads every department; anyone else reads the
departments their token gives them a level in (``department_access.visible_departments``, ADR-0097).
Rows of a category with NO owner department are shown only to ``kb.admin`` holders —
an ordinary ``kb.read`` employee must not learn titles of documents outside their
department. Lists are computed by :mod:`services.runtime.knowledge.kb_warnings` — the
SAME SQL the daily job reminds from. Errors: 422 ``VALIDATION_ERROR`` on an unknown
``kind``.

``audience_unmatched`` needs the identity directory: the set is resolved ONCE per request
(``kb_audience_directory.options`` — the function ``GET /kb/audience-options`` and the write
doors use; sync I/O ⇒ threadpool) and only when the kinds asked for include it. A directory
that cannot answer does not fail the read: that kind is left out of ``counts`` / ``total`` /
``items`` and named in ``unavailable`` (``[]`` when everything asked for was checked) — never
a fake 0; the other kinds are unchanged.
"""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_warnings")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


def _kinds(kind: str) -> tuple[str, ...]:
    from services.runtime.knowledge import kb_warnings

    kinds = tuple(k for k in (kind or "").split(",") if k.strip())
    unknown = sorted(set(kinds) - set(kb_warnings.WARNING_KINDS))
    if unknown:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"kind": f"không hỗ trợ: {unknown}"},
            "message_vi": "Loại cảnh báo không hợp lệ.",
            "allowed": list(kb_warnings.WARNING_KINDS)})
    return kinds


#: After the directory failed for a tenant, the warnings reads report ``unavailable`` for
#: this long without calling it again (each attempt costs the admin client's bounded retry
#: in the shared threadpool). Only the "not checked" answer is remembered — never a set —
#: and the write doors always ask the directory.
DIRECTORY_DOWN_BACKOFF_SECONDS = 30.0
_directory_down_until: dict[str, float] = {}
_clock = time.monotonic  # test seam


async def _known_audience(tenant_id: str, kinds: tuple[str, ...]):
    """``(known pairs | None, unavailable kinds)`` — the directory is read only when the
    audience kind is asked for, and its failure is reported, not raised."""
    from services.runtime.knowledge import kb_audience_directory, kb_warnings

    if kinds and kb_warnings.WARN_AUDIENCE_UNMATCHED not in kinds:
        return None, []
    if _directory_down_until.get(tenant_id, 0.0) > _clock():
        return None, [kb_warnings.WARN_AUDIENCE_UNMATCHED]
    try:
        found = await run_in_threadpool(kb_audience_directory.options, tenant_id)
    except RuntimeError as exc:  # DirectoryUnavailableError ⊂ RuntimeError
        logger.warning("kb warnings: audience directory unavailable: %s", type(exc).__name__)
        _directory_down_until[tenant_id] = _clock() + DIRECTORY_DOWN_BACKOFF_SECONDS
        return None, [kb_warnings.WARN_AUDIENCE_UNMATCHED]
    _directory_down_until.pop(tenant_id, None)
    return found.known_pairs(), []


async def _read(p: Principal, kind: str, department: str) -> dict:
    from services.runtime.knowledge import department_access, kb_warnings

    from .authz_evaluator import authorize

    kinds = _kinds(kind)
    tenant_id = tenant_of(p)
    known, unavailable = await _known_audience(tenant_id, kinds)
    with kbdb.kb_connection() as conn:
        departments = department_access.visible_departments(
            conn, tenant_id, actor=p.username, roles=p.kb_claims)
        if department.strip():
            wanted = frozenset({department.strip()})
            departments = wanted if departments is None else departments & wanted
        today = kb_warnings.business_today(conn)
        lists = kb_warnings.list_warnings(
            conn, tenant_id, today, kinds=kinds, departments=departments,
            include_unowned=not department.strip() and authorize(p, "kb.admin").allow,
            known_audience=known)
    return {"day": today.isoformat(), "lists": lists, "unavailable": unavailable}


@router.get("/kb/warnings/counts")
async def warning_counts(p: Principal = Depends(require_permission("kb.read"))) -> dict:
    """Số đếm theo loại cảnh báo trong phạm vi phòng ban của người xem (R-15)."""
    data = await _read(p, "", "")
    counts = {kind: len(items) for kind, items in data["lists"].items()}
    return {"day": data["day"], "counts": counts, "total": sum(counts.values()),
            "unavailable": data["unavailable"]}


@router.get("/kb/warnings")
async def warning_list(
    kind: str = Query(default="", max_length=200),
    department: str = Query(default="", max_length=100),
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """Danh sách cảnh báo: mỗi mục có ``document_id``, ``display_code``, ``title``,
    ``since``, ``department_slug`` (+ ``pending_faq`` cho cutover hoãn, ``unmatched`` cho
    quyền xem không khớp danh bạ)."""
    data = await _read(p, kind, department)
    items = [item for kind_items in data["lists"].values() for item in kind_items]
    return {"day": data["day"], "items": items,
            "counts": {k: len(v) for k, v in data["lists"].items()},
            "unavailable": data["unavailable"]}


__all__ = ["router"]
