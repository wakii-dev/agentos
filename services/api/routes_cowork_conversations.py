"""Cowork conversations + "Việc của tôi" (spec cowork-chat-sessions R-5–R-7, contract H1 §4).

====================================================  ===========  =======================
``GET   /cowork/conversations``                       intent.route own active threads (paged, ?q=)
``GET   /cowork/conversations/{id}``                  intent.route one thread + newest turns
``PATCH /cowork/conversations/{id}``                  intent.route rename (title_source=user)
``POST  /cowork/conversations/{id}/hide``             intent.route soft delete (idempotent)
``GET   /cowork/my-work``                             intent.route own runs + teach sessions
====================================================  ===========  =======================

No ``/api`` prefix on the decorators (the ingress strips it, rules §5.6). The permission
is the one ``POST /chat`` needs ("may chat in Cowork"): whoever can write a thread can
read it back. Ownership is enforced in SQL on top of it — a foreign, unknown, hidden or
malformed id is ONE ``404 CONVERSATION_NOT_FOUND`` (never 403: an opaque id must not
reveal that another employee has a thread). Cursor paging per api-contract §3 with the
KB sidebar's codec + error mapping (``_kb_chat_contract``): ``?page=/offset=`` and a
cursor the server did not mint are ``400``. All logic lives in
``runtime/cowork_conversation_store`` and ``runtime/cowork_my_work``.
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ._kb_chat_contract import cursor_errors, forbid_offset_params
from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["cowork"])

_PERMISSION = "intent.route"


class RenameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)


def _connection():
    from ._kb_db import kb_connection
    return kb_connection


def _not_found() -> HTTPException:
    return HTTPException(404, {"error": "CONVERSATION_NOT_FOUND"})


def _iso(row: dict[str, Any], *keys: str) -> dict[str, Any]:
    from services.runtime.cowork_conversation_store import iso

    return {**row, **{k: iso(row.get(k)) for k in keys}}


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    return _iso({k: row.get(k) for k in ("conversation_id", "title", "updated_at",
                                         "last_turn_at")}, "updated_at", "last_turn_at")


@router.get("/cowork/conversations")
async def list_conversations(
    request: Request, limit: int = 50, cursor: str | None = None, q: str | None = None,
    p: Principal = Depends(require_permission(_PERMISSION)),
) -> dict:
    """The caller's ACTIVE threads, newest turn first; ``q`` = title or turn text."""
    from services.runtime import cowork_conversation_store as store

    forbid_offset_params(request)
    with cursor_errors(), _connection()() as conn:
        page = store.list_page(conn, tenant_id=tenant_of(p), owner_id=p.username,
                               limit=limit, cursor=cursor, q=q)
    return {**page, "conversations": [_brief(r) for r in page["conversations"]]}


@router.get("/cowork/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str, request: Request, limit: int = 50,
    before: int | None = Query(None, ge=1),
    p: Principal = Depends(require_permission(_PERMISSION)),
) -> dict:
    """The thread + its NEWEST ``limit`` turns (ascending inside the page). ``before`` is
    the ``seq`` of the oldest turn in hand; ``has_more`` = older turns exist."""
    from services.runtime import cowork_conversation_store as store

    forbid_offset_params(request)
    tenant_id = tenant_of(p)
    with _connection()() as conn:
        row = store.get_owned(conn, tenant_id=tenant_id, owner_id=p.username,
                              conversation_id=conversation_id)
        if row is None:
            raise _not_found()
        page = store.turns_page(conn, tenant_id=tenant_id, conversation_id=conversation_id,
                                limit=limit, before=before)
    return {"conversation": {**_brief(row), "title_source": row["title_source"],
                             "created_at": store.iso(row["created_at"])},
            "turns": [_iso(t, "created_at") for t in page["turns"]],
            "has_more": page["has_more"]}


@router.patch("/cowork/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str, body: RenameBody,
    p: Principal = Depends(require_permission(_PERMISSION)),
) -> dict:
    """Rename (1..120 characters after collapsing whitespace) ⇒ ``title_source='user'``."""
    from services.runtime import cowork_conversation_store as store

    if not " ".join(body.title.split()):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "detail": "tên hội thoại không được để trống"})
    with _connection()() as conn:
        row = store.rename(conn, tenant_id=tenant_of(p), owner_id=p.username,
                           conversation_id=conversation_id, title=body.title)
    if row is None:
        raise _not_found()
    return {"conversation": {**_brief(row), "title_source": "user"}}


@router.post("/cowork/conversations/{conversation_id}/hide")
async def hide_conversation(
    conversation_id: str, p: Principal = Depends(require_permission(_PERMISSION)),
) -> dict:
    """Soft delete; hiding twice is ``200`` with ``changed: false``."""
    from services.runtime import cowork_conversation_store as store

    with _connection()() as conn:
        changed = store.hide(conn, tenant_id=tenant_of(p), owner_id=p.username,
                             conversation_id=conversation_id)
    if changed is None:
        raise _not_found()
    return {"conversation_id": conversation_id, "status": "hidden", "changed": changed}


@router.get("/cowork/my-work")
async def my_work(
    request: Request,
    filter: Literal["running", "needs_me", "done", "failed"] | None = None,  # noqa: A002
    limit: int = 50, cursor: str | None = None,
    p: Principal = Depends(require_permission(_PERMISSION)),
) -> dict:
    """The caller's runs (as ``GET /runs`` scopes them) + teach sessions (as
    ``/teach?mine=1``), newest first, with a human title (never an id)."""
    from services.runtime import cowork_my_work

    from .config import tenant_timezone

    forbid_offset_params(request)
    tenant_id = tenant_of(p)
    with cursor_errors(), _connection()() as conn:
        page = cowork_my_work.list_page(
            conn, tenant_id=tenant_id, owner_id=p.username,
            tz_name=tenant_timezone(tenant_id), filter_=filter, limit=limit, cursor=cursor)
    return {**page, "items": [_iso(i, "started_at", "finished_at") for i in page["items"]]}


__all__ = ["RenameBody", "router"]
