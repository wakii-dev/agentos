"""Portal v2 BFF — sessions facade (``/v2/sessions*``).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(b)/§(d)).
COMPOSE-ONLY over ``routes_sessions`` — the "Phiên đăng nhập portal" tab. Read routes
reshape via ``_v2_shapes.session_item`` (hide internal provenance); the action routes
(start/capture/revoke) forward the engine result verbatim (already outcome-shaped).
Routes register WITHOUT ``/api/`` (ingress strips it — rules.md §5.6).

Auth: every route declares ``require_permission("sessions.manage")`` — the SAME gate as
the engine endpoints (default-DENY, spec CR-5) — and forwards the ``Principal`` so the
engine's per-owner/tenant scoping runs unchanged.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from .auth import Principal, require_permission
from .routes_sessions import SessionCaptureRequest, SessionStartRequest
from . import _v2_shapes as shapes

router = APIRouter(prefix="/v2", tags=["portal-v2"])


@router.get("/sessions")
async def v2_list_sessions(
    include_revoked: bool = Query(False),
    p: Principal = Depends(require_permission("sessions.manage")),
) -> list[dict]:
    """List the caller's login sessions (outcome-first) — composes ``GET /sessions``."""
    from .routes_sessions import list_sessions

    rows = await list_sessions(include_revoked=include_revoked, p=p)
    return [shapes.session_item(s) for s in rows]


@router.get("/sessions/{session_id}")
async def v2_get_session(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Session detail (outcome-first) — composes ``GET /sessions/{id}``."""
    from .routes_sessions import get_session

    return shapes.session_item(await get_session(session_id, p))


@router.post("/sessions/start")
async def v2_session_start(
    req: SessionStartRequest,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Start a login session — composes ``POST /sessions/start``. Reshapes the returned
    ``browser_ws_url`` to the ``/v2`` facade WS path (spec R-4) so the v2 UI stays on
    ``/v2``; the rest of the outcome payload is forwarded verbatim."""
    from .routes_sessions import session_start

    return shapes.session_start(await session_start(req, p))


@router.post("/sessions/{session_id}/capture")
async def v2_session_capture(
    session_id: str,
    req: SessionCaptureRequest,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Persist captured cookies — composes ``POST /sessions/{id}/capture``."""
    from .routes_sessions import session_capture

    return await session_capture(session_id, req, p)


@router.post("/sessions/{session_id}/revoke")
async def v2_session_revoke(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Revoke a session — composes ``POST /sessions/{id}/revoke``."""
    from .routes_sessions import revoke_session

    return await revoke_session(session_id, p)
