"""Synonym SETS of the KB dictionary — ``/kb/shorthand/synonym-sets`` (R-43, ADR-0098).

Mounted as a sub-router of ``routes_kb_shorthand`` (itself under ``routes_kb_admin``):
no extra registration in ``app.py``. Every statement is in
``services.runtime.ai.kb_synonym_sets`` / ``kb_shorthand_store`` (the one dictionary
door); this module is auth, validation and status codes. The level matrix (Cấp 1 only
proposes; Cấp 2 / Quản trị add, review, edit, reuse) is
``knowledge.dictionary_access``; the RBAC gate is ``kb.admin`` (a ``kb.read``-only
employee is 403 before any level is read).

=====================================================  ======  ======================
``GET  /kb/shorthand/synonym-sets``                    any     own + shared sets
``GET  /kb/shorthand/synonym-sets/{group_id}``         any     one set
``POST /kb/shorthand/synonym-sets``                    any     new set (Cấp 1 ⇒ proposed)
``PUT  /kb/shorthand/synonym-sets/{group_id}``         Cấp 2   the set becomes ``terms``
``POST /kb/shorthand/synonym-sets/{group_id}/approve`` Cấp 2   pending → active
``POST /kb/shorthand/synonym-sets/{group_id}/reject``  Cấp 2   whole set → Đã bỏ
``POST /kb/shorthand/synonym-sets/{group_id}/reuse``   Cấp 2   Đã bỏ → active
=====================================================  ======  ======================

``group_id`` is the smallest member id, so it can CHANGE when a write removes that
member — every write answers the set as it now is (use the returned ``group_id``).
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_synonym_sets")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


def require_level(p: Principal, action: str) -> str:
    """The caller's dictionary level for ``action``, else 403 in the KB envelope."""
    from services.runtime.knowledge import dictionary_access as access

    try:
        return access.require(p, action)
    except access.DictionaryDenied as exc:
        raise HTTPException(403, {"error": exc.code, "message_vi": str(exc),
                                  "level": exc.level})


NOT_FOUND_VI = "Không tìm thấy bộ đồng nghĩa này (có thể đã bị xoá hoặc thuộc chuỗi khác)."


def rule_call(fn: Callable[[], Any]) -> Any:
    """Run a store call, mapping its refusals to the HTTP envelope."""
    from services.runtime.ai.kb_shorthand_store import DictionaryRuleError

    try:
        return fn()
    except DictionaryRuleError as exc:
        raise HTTPException(exc.status, exc.body())
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc),
                                  "message_vi": str(exc)})


def default_status(level: str, requested: str | None) -> str:
    """Cấp 1 writes ``proposed`` only; Cấp 2 / Quản trị default to ``active``."""
    from services.runtime.knowledge import dictionary_access as access

    status = (requested or "").strip() or (
        "active" if access.may(level, access.ACTION_ADD) else "proposed")
    if status not in ("active", "proposed"):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"status": "active | proposed"},
                                  "message_vi": "Trạng thái chỉ nhận Đang dùng hoặc Đề xuất."})
    if status == "active":
        require_level_for(level, access.ACTION_ADD)
    return status


def require_level_for(level: str, action: str) -> None:
    from services.runtime.knowledge import dictionary_access as access

    if not access.may(level, action):
        raise HTTPException(403, {"error": access.CODE_LEAD_REQUIRED, "level": level,
                                  "message_vi": "Nhân viên soạn chỉ gửi đề xuất."})


class SetBody(BaseModel):
    terms: list[str] = Field(..., min_length=1, max_length=50)
    status: str | None = Field(default=None, max_length=20)
    note: str = Field(default="", max_length=300)


class SetPut(BaseModel):
    terms: list[str] = Field(..., min_length=1, max_length=50)
    status: str | None = Field(default=None, max_length=20)
    row_version: int | None = None


class VersionBody(BaseModel):
    row_version: int | None = None


def _missing(conn: Any, tenant_id: str, group_id: int) -> HTTPException:
    from services.runtime.ai import kb_synonym_sets as sets

    if sets.get_set(conn, tenant_id, group_id) is not None:   # a shared set
        return HTTPException(409, {"error": "SHARED_ENTRY_READONLY", "group_id": group_id,
                                   "message_vi": "Bộ dùng chung chỉ đọc."})
    return HTTPException(404, {"error": "SYNONYM_SET_NOT_FOUND", "group_id": group_id,
                                "message_vi": NOT_FOUND_VI})


@router.get("/kb/shorthand/synonym-sets")
async def list_sets(status: str | None = None, q: str | None = None, limit: int = 0,
                    p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    """``{sets: [set], count, my_level}``; ``?status=active|proposed|rejected``,
    ``?q=`` matches ANY member term (case-insensitive)."""
    from services.runtime.ai import kb_synonym_sets as sets
    from services.runtime.knowledge import dictionary_access as access

    level = require_level(p, access.ACTION_PROPOSE)
    if status and status not in ("active", "proposed", "rejected"):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"status": "active | proposed | rejected"},
                                  "message_vi": "Trạng thái lọc không hợp lệ."})
    with kbdb.kb_connection() as conn:
        found = sets.list_sets(conn, tenant_of(p), status=status, q=q or "",
                               limit=limit or 200)
    return {"sets": found, "count": len(found), "my_level": level}


@router.get("/kb/shorthand/synonym-sets/{group_id}")
async def get_set(group_id: int,
                  p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    from services.runtime.ai import kb_synonym_sets as sets
    from services.runtime.knowledge import dictionary_access as access

    require_level(p, access.ACTION_PROPOSE)
    with kbdb.kb_connection() as conn:
        found = sets.get_set(conn, tenant_of(p), group_id)
    if found is None:
        raise HTTPException(404, {"error": "SYNONYM_SET_NOT_FOUND", "group_id": group_id,
                                "message_vi": NOT_FOUND_VI})
    return found


@router.post("/kb/shorthand/synonym-sets")
async def create_set(body: SetBody,
                     p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    """A new set of 2–10 terms. Cấp 1 ⇒ ``proposed`` (``active`` ⇒ 403); Cấp 2 /
    Quản trị default ``active``. 409 ``SYNONYM_TERM_TAKEN`` (+ ``group_id``) ·
    ``SHARED_ENTRY_READONLY`` · ``TERM_EXISTS``; 422 ``SYNONYM_SET_SIZE``."""
    from services.runtime.ai import kb_synonym_sets as sets
    from services.runtime.knowledge import dictionary_access as access

    level = require_level(p, access.ACTION_PROPOSE)
    status = default_status(level, body.status)
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        result = rule_call(lambda: sets.create_set(conn, tenant_id, body.terms,
                                                   status=status, actor=p.username,
                                                   note=body.note))
    logger.info("kb synonym set create tenant=%s group=%s status=%s actor=%s",
                tenant_id, result["group_id"], status, p.username)
    return result


@router.put("/kb/shorthand/synonym-sets/{group_id}")
async def update_set(group_id: int, body: SetPut,
                     p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    """Sửa (Cấp 2 / Quản trị): the set becomes ``terms``; a dropped member goes to Đã bỏ.
    ``row_version`` (the set's, from a read) ⇒ 409 ``STALE_VERSION`` when stale."""
    from services.runtime.ai import kb_synonym_sets as sets
    from services.runtime.knowledge import dictionary_access as access

    require_level(p, access.ACTION_REVIEW)
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        try:
            return rule_call(lambda: sets.update_set(
                conn, tenant_id, group_id, body.terms,
                status=(body.status or "").strip() or None, actor=p.username,
                row_version=body.row_version))
        except LookupError:
            raise _missing(conn, tenant_id, group_id)


def _transition(verb: str):
    async def handler(group_id: int, body: VersionBody | None = None,
                      p: Principal = Depends(require_permission("kb.admin"))) -> dict:
        from services.runtime.ai import kb_synonym_sets as sets
        from services.runtime.knowledge import dictionary_access as access

        require_level(p, access.ACTION_REVIEW)
        tenant_id = tenant_of(p)
        with kbdb.kb_connection() as conn:
            try:
                result = rule_call(lambda: sets.transition(
                    conn, tenant_id, group_id, verb, actor=p.username,
                    row_version=(body or VersionBody()).row_version))
            except LookupError:
                raise _missing(conn, tenant_id, group_id)
        logger.info("kb synonym set %s tenant=%s group=%s actor=%s", verb, tenant_id,
                    group_id, p.username)
        return result

    handler.__name__ = f"{verb}_set"
    handler.__doc__ = (f"``{verb}`` the whole set (Cấp 2 / Quản trị); wrong state ⇒ 409 "
                       "``INVALID_TRANSITION``.")
    return handler


for _verb in ("approve", "reject", "reuse"):
    router.add_api_route(f"/kb/shorthand/synonym-sets/{{group_id}}/{_verb}",
                         _transition(_verb), methods=["POST"], name=f"{_verb}_set")


__all__ = ["default_status", "require_level", "require_level_for", "router", "rule_call"]
