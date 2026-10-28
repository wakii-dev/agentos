"""KB chatbot kill switch — admin + notice endpoints (spec kb-doc-faq-lifecycle v2 R-40, D-18).

Mounted under ``routes_kb_chat.router`` (one KB chat router tree; ``app.py`` untouched),
registered WITHOUT the ``/api`` prefix (rules §5.6). Every read / write goes through the
one owner of the tables, :mod:`services.runtime.knowledge.kb_chat_switch`; the turn-time
enforcement is NOT here (it is ``run_kb_turn``'s first step).

=============================================  =========  ===============================
``GET  /kb/chat-switch``                       kb.admin   state + who / when / why (red bar)
``GET  /kb/chat-switch/notice``                kb.read    state + notice + contact (chat)
``POST /kb/chat-switch/off``                   kb.config  ``{reason, confirm: true, row_version}``
``POST /kb/chat-switch/on``                    kb.config  ``{note?, row_version}``
``PUT  /kb/chat-switch/message``               kb.config  ``{message, contact, row_version}``
``GET  /kb/chat-switch/log``                   kb.admin   journal, cursor-paged, newest first
=============================================  =========  ===============================

Envelope ``{error, message_vi, …}`` like the sibling KB admin routes: 422
``VALIDATION_ERROR`` (+ ``fields``), 409 ``STALE_VERSION`` (+ ``edited_by``,
``updated_at``, ``current_row_version``) / ``INVALID_TRANSITION`` (+ ``state``) /
``SWITCH_NOT_INITIALISED``, 400 ``INVALID_CURSOR`` / ``OFFSET_PAGINATION_UNSUPPORTED``.
Each write commits the row, its ``kb_chat_switch_log`` line and its ``audit_events`` row in
ONE transaction (``kb.chat_switch.{off,on,message}``).
"""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ._kb_chat_contract import forbid_offset_params
from ._kb_db import kb_connection
from ._kb_faq_http import require_row_version, stale_version
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of
from services.runtime.knowledge import kb_chat_switch as switch

router = APIRouter(tags=["kb-chat-switch"], default_response_class=KbJSONResponse)

READ = "kb.admin"
NOTICE = "kb.read"
CONFIG = "kb.config"


class OffBody(BaseModel):
    #: Optional at the schema level so a missing value answers the shared 422 envelope.
    reason: str | None = Field(default=None, max_length=switch.REASON_MAX_CHARS)
    confirm: bool | None = None
    row_version: int | None = Field(default=None, ge=0)


class OnBody(BaseModel):
    note: str | None = Field(default=None, max_length=switch.REASON_MAX_CHARS)
    row_version: int | None = Field(default=None, ge=0)


class MessageBody(BaseModel):
    message: str | None = Field(default=None, max_length=switch.MESSAGE_MAX_CHARS)
    contact: str | None = Field(default=None, max_length=switch.CONTACT_MAX_CHARS)
    row_version: int | None = Field(default=None, ge=0)


def _write(call: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    """Run one switch write and map its failures to the envelope above."""
    try:
        with kb_connection() as conn:
            return call(conn)
    except switch.InvalidSwitchInput as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {exc.field: str(exc)},
                                  "message_vi": str(exc)})
    except switch.StaleVersion as exc:
        raise stale_version(exc)
    except switch.SwitchConflict as exc:
        raise HTTPException(409, {"error": exc.code, "state": exc.state,
                                  "message_vi": str(exc)})


@router.get("/kb/chat-switch")
async def get_switch(p: Principal = Depends(require_permission(READ))) -> dict:
    """The tenant's switch for every KB admin screen (the red bar reads it). A tenant
    without a row reads ``state: off, seeded: false, row_version: 0`` (fail-closed)."""
    with kb_connection() as conn:
        return switch.read_state(conn, tenant_of(p)).as_dict()


@router.get("/kb/chat-switch/notice")
async def get_notice(p: Principal = Depends(require_permission(NOTICE))) -> dict:
    """What an employee's chat shows while paused: ``{state, message, contact}`` — no
    actor or reason (those are admin data). Same fail-closed read as the gateway."""
    with kb_connection() as conn:
        return switch.notice(switch.answering_state(conn, tenant_of(p)))


@router.post("/kb/chat-switch/off")
async def turn_off(body: OffBody, p: Principal = Depends(require_permission(CONFIG))) -> dict:
    version = require_row_version(body.row_version)
    return _write(lambda conn: switch.turn_off(
        conn, tenant_of(p), actor=p.username, reason=body.reason or "",
        confirm=body.confirm is True, row_version=version))


@router.post("/kb/chat-switch/on")
async def turn_on(body: OnBody, p: Principal = Depends(require_permission(CONFIG))) -> dict:
    version = require_row_version(body.row_version)
    return _write(lambda conn: switch.turn_on(
        conn, tenant_of(p), actor=p.username, note=body.note, row_version=version))


@router.put("/kb/chat-switch/message")
async def put_message(body: MessageBody,
                      p: Principal = Depends(require_permission(CONFIG))) -> dict:
    version = require_row_version(body.row_version)
    return _write(lambda conn: switch.update_message(
        conn, tenant_of(p), actor=p.username, message=body.message or "",
        contact=body.contact or "", row_version=version))


@router.get("/kb/chat-switch/log")
async def get_log(request: Request, limit: int = switch.LOG_DEFAULT_LIMIT,
                  cursor: str | None = None,
                  p: Principal = Depends(require_permission(READ))) -> dict:
    """``{entries: [{id, action, actor, created_at, reason, note}], next_cursor,
    has_more}``; ``limit`` clamped to 1…200; a foreign cursor is 400."""
    forbid_offset_params(request)
    try:
        with kb_connection() as conn:
            return switch.list_log(conn, tenant_of(p), limit=limit, cursor=cursor)
    except switch.InvalidLogCursor as exc:
        raise HTTPException(400, {"error": "INVALID_CURSOR",
                                  "detail": "con trỏ phân trang không hợp lệ"}) from exc


__all__ = ["router"]
