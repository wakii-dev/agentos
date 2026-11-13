"""The /kb-admin worklist surface — tab-strip badge counts + the quarantine list.

R-27 / T-10. Mounted as a SUB-ROUTER of :mod:`routes_kb_admin` (the same pattern as
``routes_kb_ocr`` / ``routes_kb_sources`` / ``routes_kb_categories``): one
``kb.admin`` surface, ONE ``include_router`` in ``app.py``. Registered WITHOUT the
``/api`` prefix (ingress rewrite, rules.md §5.6) like every other KB admin route.

===============================================  ==========  =========================
``GET /kb/worklist/counts``                      kb.admin    one keyed-by-tab-id count map
``GET /kb/tables?status=quarantined``            kb.admin    quarantine worklist (cursor)
===============================================  ==========  =========================

**Why ``/kb/worklist/counts`` returns a FLAT ``{counts: {tab_id: n}}`` (R-27 (a)).**
The admin tab strip needs every badge from ONE request, and the FE renders
``counts[t.id]`` across its ``TABS`` with no ``if`` on a tab name — so the badge for
a tab the backend has no signal for is simply absent (``counts[t.id] ?? 0`` ⇒ no
badge). Adding a tab that needs a badge is adding a row to
:data:`_kb_worklist_db._TAB_SIGNALS`, never editing a handler. Three separate
``useQuery`` + summing on the FE is the anti-pattern this closes (AD-4: the worklist
is badges on the existing tabs, not a parallel "Việc cần làm" page / nav item).

**Why ``/kb/tables`` and not ``/kb/worklist/quarantine`` (R-27 (b), AD-2).** The
resource is ``kb_table`` rows; ``status=quarantined`` selects the worklist view of
it, the same way ``GET /kb/documents?status=`` filters documents. Cursor pagination
per ``docs/conventions/api-contract.md`` §3: ``?cursor=&limit=`` → envelope
``{items, next_cursor, has_more}``; ``?page=``/``?offset=``/``?per_page=`` fail loud
with 400 (``forbid_offset_params``), and a cursor this server did not mint is a 400
``INVALID_CURSOR`` (``cursor_errors``) — never a silent page 1. ``status`` only
admits the known table-status vocabulary; anything else is 422, so the route cannot
be turned into an unbounded dump of every table by a crafted query.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import _kb_read_scope as read_scope_http
from . import _kb_worklist_db as wl
from ._kb_chat_contract import cursor_errors, forbid_offset_params
from ._kb_db import kb_connection
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_worklist")

router = APIRouter(tags=["kb-worklist"], default_response_class=KbJSONResponse)


@router.get("/kb/worklist/counts")
async def worklist_counts(
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Every tab-strip badge in ONE request, keyed by tab id (R-27 (a)).

    Auth: ``kb.admin``. No body. Response: ``{"counts": {"<tab_id>": <int>, ...}}``
    — only tabs with a worklist signal appear; the FE reads ``counts[t.id] ?? 0`` so
    an absent tab shows no badge. A tab's counter that fails is logged and omitted
    (degrade-to-resolvable), never a wrong number and never a blanked strip.
    """
    with kb_connection() as conn:
        return {"counts": wl.tab_counts(conn, tenant_of(p),
                                        departments=read_scope_http.scope(conn, p))}


@router.get("/kb/tables")
async def list_tables(
    request: Request, status: str = "quarantined", limit: int = wl.LIST_LIMIT,
    cursor: str | None = None, document_id: int | None = Query(default=None, ge=1),
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """The quarantine worklist — tables the ingest gate held (R-27 (b)).

    Auth: ``kb.admin``. Query: ``?status=quarantined`` (the only served view today;
    an unknown status is 422), ``?cursor=<opaque>&limit=<default 50, max 200>``.
    Response: the api-contract §3 envelope ``{items, next_cursor, has_more}`` (AD-2);
    each item names its ``document_id`` / ``document_display_code`` / ``document_title``
    / ``department_slug`` (v2 R-52 link back), ``?document_id=`` narrows to one document.
    Parent-tenant + department scoped in SQL (v2 R-37), newest first. ``?page=``/``?offset=``/``?per_page=``
    → 400; a forged cursor → 400.
    """
    # ``status`` is a filter, not free text: only the known table-status vocabulary
    # may reach the query, and only ``quarantined`` has a worklist read in this task.
    from services.runtime.knowledge.table_verify import STATUS_QUARANTINED, TABLE_STATUSES

    if status not in TABLE_STATUSES:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"status": f"phải là một trong {list(TABLE_STATUSES)}"}})
    if status != STATUS_QUARANTINED:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"status": "chỉ hỗ trợ status=quarantined ở worklist này"}})
    forbid_offset_params(request)
    with cursor_errors(), kb_connection() as conn:
        return wl.quarantine_page(conn, tenant_of(p), limit=limit, cursor=cursor,
                                  departments=read_scope_http.scope(conn, p),
                                  document_id=document_id)


__all__ = ["router"]
