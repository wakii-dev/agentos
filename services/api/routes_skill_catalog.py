"""``GET /skill-catalog`` — every published skill the caller can see, by functional
category, with whether the caller can use it and who resolves what blocks it, plus the
systems to order from (spec skill-catalog-api R-1…R-5).

Thin router: auth gate → runtime projection (``runtime/capabilities/skill_catalog``) →
HTTP status. Gate = ``skill.read`` (the permission of ``GET /skills``: the same people see
the same skills, R-1); the tenant is the caller's own, fail-closed (``skill_actor``).

**Path note:** a path of its own, not ``/skills/catalog``, so it never competes with
``GET /skills/{skill_id}``; the ``Skill`` contract (``additionalProperties: false``) is
left as it is. No ``/api`` prefix (rules P3.3). Read-only; no paging (a tenant has a few
hundred skills; spec OQ-3 measures the answer time).
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ._skills_access import require_skill_permission, skill_actor
from .auth import Principal

router = APIRouter(tags=["skills"])

READ_PERMISSION = "skill.read"


def _connection():
    from ._kb_db import kb_connection
    return kb_connection


def _catalog():
    from ..runtime.capabilities import skill_catalog
    return skill_catalog


@router.get("/skill-catalog")
def get_skill_catalog(
    category: str | None = Query(default=None, max_length=32),
    source: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, max_length=256),
    usable: bool | None = Query(default=None),
    locale: Literal["vi", "en"] = Query(default="vi"),
    p: Principal = Depends(require_skill_permission(READ_PERMISSION)),
) -> dict:
    """The caller's skill catalog in their own tenant (spec skill-catalog-api)."""
    tenant, _sub, _admin = skill_actor(p)
    with _connection()() as conn:
        try:
            return _catalog().build_catalog(conn, p, tenant_id=tenant, locale=locale,
                                            category=category, source=source, q=q,
                                            usable=usable)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


__all__ = ["READ_PERMISSION", "router"]
