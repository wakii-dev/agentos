"""``GET /kb/audience-options`` — the groups and roles a document's view access may name
(spec kb-audience-directory-picker R-1).

=========================================  ==========  ==========================
``GET /kb/audience-options``               kb.admin    ``{groups, roles}`` from the
                                                       identity directory
=========================================  ==========  ==========================

Each entry is ``{value, label}``; ``value`` is exactly what the token's ``groups`` claim
(full group path) / roles carry, because that is what retrieval matches the stored audience
against. Groups of another tenant are left out. A directory that cannot answer is 503
``KEYCLOAK_UNAVAILABLE`` — never an empty list. Mounted as a sub-router of
``routes_kb_doc_link`` (itself a sub-router of ``routes_kb_admin``, whose file is at its
line budget); registered WITHOUT the ``/api`` prefix (rules §5.6).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from . import _kb_audience_directory as kbaud
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


@router.get("/kb/audience-options")
@canonical_errors("KEYCLOAK_UNAVAILABLE")
async def get_audience_options(p: Principal = Depends(require_permission("kb.admin"))) -> dict:
    """``{"groups": [{value, label}], "roles": [{value, label}]}``, sorted by value."""
    return await kbaud.audience_options(tenant_of(p))


__all__ = ["router"]
