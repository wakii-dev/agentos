"""WebSocket ticket mint endpoints (TD-0148).

Short-lived, resource-scoped, signed WS tickets (see ``_ws_ticket``) are minted HERE,
authed via the Bearer HEADER — so the long-lived JWT never rides a WebSocket query string
(and cannot leak into a browser history / proxy / nginx access log). Centralised in one
module so the (grandfathered, >400-LOC) recording/session route files do not grow to hold
them. Two routers because the two WS resources live under different path roots:
``/v1/agents/{agent}/recordings/{rec}/stream-ticket`` and ``/sessions/{id}/browser-ticket``.

A 503 (no signing key derivable) tells the caller to fall back to the legacy ``?token=``
JWT path — never a hard failure (the change is additive / non-breaking).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, require_permission
from ._ws_ticket import TICKET_TTL_SECONDS, WsTicketUnavailable, mint_ws_ticket

# Same prefix/tags as routes_recording so the minted path sits beside the stream WS.
agent_router = APIRouter(prefix="/v1/agents", tags=["recordings"])
# No prefix — mirrors routes_sessions_ws (full ``/sessions/...`` paths).
session_router = APIRouter(tags=["sessions"])


def _legacy_ticket_scope() -> bool:
    return False


@agent_router.post("/{agent_id}/recordings/{recording_id}/stream-ticket")
async def recording_stream_ticket(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
    *,
    allow_provisional: bool = Depends(_legacy_ticket_scope),
) -> dict:
    """Mint a short-lived scoped ticket (``rec:{agent_id}:{recording_id}``) for the
    live-recording stream WebSocket. The FE passes it as ``?ticket=`` on the stream WS."""
    from .routes_recording import _active_recordings, _vault_tenant
    rec = _active_recordings.get(recording_id)
    if rec:
        if rec.get("tenant_id") != _vault_tenant(p):
            raise HTTPException(404, "active recording not found")
        if rec.get("route_key", rec.get("agent_id")) != agent_id:
            raise HTTPException(404, "active recording not found")
        if rec.get("provisional") and allow_provisional is not True:
            raise HTTPException(404, "active recording not found")
    try:
        ticket = mint_ws_ticket(p, scope=f"rec:{agent_id}:{recording_id}")
    except WsTicketUnavailable:
        raise HTTPException(503, "ws ticket unavailable")
    return {"ticket": ticket, "expires_in": TICKET_TTL_SECONDS}


@session_router.post("/sessions/{session_id}/browser-ticket")
async def session_browser_ticket(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Mint a short-lived scoped ticket (``sess:{session_id}``) for the live-capture
    browser WebSocket. The FE passes it as ``?ticket=`` on the browser WS."""
    try:
        ticket = mint_ws_ticket(p, scope=f"sess:{session_id}")
    except WsTicketUnavailable:
        raise HTTPException(503, "ws ticket unavailable")
    return {"ticket": ticket, "expires_in": TICKET_TTL_SECONDS}


# ONE parent router so app.py mounts both WS-ticket endpoints with a single include
# (keeps app.py under the 500-LOC budget). include_router copies the sub-routers' routes.
router = APIRouter()
router.include_router(agent_router)
router.include_router(session_router)
