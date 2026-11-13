"""R-9 — the KB-admin feedback review surface (👍/👎 with reasons).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6) and
mounted by :mod:`routes_kb_faq` (``router.include_router``), so the KB admin
screens keep ONE router tree and ``app.py`` needs no edit.

=================================  ==========  ================================
``GET /kb/feedback``               kb.admin    rated turns, newest first (cursor)
``GET /kb/feedback/summary``       kb.admin    👍/👎 + per-reason counts
=================================  ==========  ================================

``kb.admin`` (not ``kb.read``): a rated turn carries another employee's question
and the answer they were given, so this is the authoring group's oversight
surface, not something the asker's own permission opens.

**Department scope (v2 R-37, D-23).** Cấp 1 / Cấp 2 read the turns whose answer
cites a document of their department (the turn's stored category, else the first
cited document's); a turn that cites nothing has no department and stays visible to
every reader (``knowledge.read_scope``). Admin reads all. Filtered in SQL before the
page is cut, in the list AND the summary, so the counts describe the same rows.

**Nguồn trả lời (v2 R-39).** Each row carries ``answer_source`` =
``{kind: faq|document|none, faq_id, faq_code ("VB-…-Fnnn"), document_id,
document_code ("VB-…"), doc_code (the official number)}``, read from the stored
citations — never recomputed.

**Tenant scoping is the SQL's** (:mod:`kb_feedback_store`), from ``tenant_of(p)``
— the verified identity's chain. There is no tenant query parameter to forge, so
one chain's admin cannot page into another's conversations.

Both endpoints take the SAME filters and run them through the same WHERE, so a
count can never describe a different window than the rows under it. Paging is
cursor-only (``docs/conventions/api-contract.md`` §3) and reuses the one
``(timestamp, id)`` codec the chat pagers use; ``?offset=``/``?page=`` fail loud
with 400 instead of silently re-serving page 1.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from . import _kb_db as kbdb
from . import _kb_read_scope as read_scope_http
from ._kb_chat_contract import cursor_errors, forbid_offset_params
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_feedback")

router = APIRouter(tags=["kb-feedback"], default_response_class=KbJSONResponse)

READ = "kb.admin"


def _reasons() -> tuple[str, ...]:
    """The quick-reason vocabulary (DB CHECK → store → here; never re-spelled)."""
    from services.runtime.ai.kb_feedback_store import FEEDBACK_REASONS

    return tuple(FEEDBACK_REASONS)


def _filters(request: Request, value: int | None, reason: str | None,
             date_from: str | None, date_to: str | None) -> dict:
    """Validate + normalise the shared filter set (fail loud, never a silent widen).

    An unknown ``reason`` or ``value`` is rejected rather than ignored: ignoring it
    would answer a filtered question with an UNFILTERED list, which the reviewer
    would read as "no rows match that reason".
    """
    forbid_offset_params(request)
    if value is not None and value not in (1, -1):
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"value": "chỉ nhận 1 hoặc -1"},
            "message_vi": "Bộ lọc đánh giá chỉ nhận 1 (hữu ích) hoặc -1 (không hữu ích).",
        })
    if reason is not None and reason not in _reasons():
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"reason": f"chỉ nhận {sorted(_reasons())}"},
            "message_vi": "Lý do không hợp lệ.",
        })
    return {
        "value": value, "reason": reason,
        "date_from": kbdb.as_date(date_from, "from"),
        "date_to": kbdb.as_date(date_to, "to"),
    }


@router.get("/kb/feedback")
async def list_feedback(
    request: Request,
    value: int | None = None,
    reason: str | None = None,
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    cursor: str | None = None,
    limit: int | None = None,
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """One page of rated turns: question, answer, citations, verdict/tier, who, when.

    ``from``/``to`` are ``YYYY-MM-DD``; ``to`` includes the whole day named. Each
    row carries ``question`` (what the employee typed), ``answer``,
    ``citations``, ``verdict``/``tier``, ``conversation_id`` + ``user_sub`` (so the
    admin can open the thread), ``feedback``/``feedback_reason``/``feedback_note``,
    ``department_slug`` (``None`` = no cited department) and ``answer_source`` (R-39).
    """
    from services.runtime.ai import kb_feedback_store as store

    filters = _filters(request, value, reason, date_from, date_to)
    with cursor_errors(), kbdb.kb_connection() as conn:
        page = store.list_feedback(
            conn, tenant_of(p), limit=(limit if limit is not None else store.LIST_LIMIT),
            cursor=cursor, departments=read_scope_http.scope(conn, p), **filters)
    return {**page, "reasons": list(_reasons())}


@router.get("/kb/feedback/summary")
async def feedback_summary(
    request: Request,
    value: int | None = None,
    reason: str | None = None,
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    p: Principal = Depends(require_permission(READ)),
) -> dict:
    """Counts over the same window the list pages: ``total``/``up``/``down`` +
    ``by_reason`` (every reason, including the zeroes, so the filter row is stable)
    + ``no_reason`` (votes cast before R-9 or 👍 without one)."""
    from services.runtime.ai import kb_feedback_store as store

    filters = _filters(request, value, reason, date_from, date_to)
    with kbdb.kb_connection() as conn:
        summary = store.summarize_feedback(
            conn, tenant_of(p), departments=read_scope_http.scope(conn, p), **filters)
    return {**summary, "reasons": list(_reasons())}


__all__ = ["READ", "router"]
