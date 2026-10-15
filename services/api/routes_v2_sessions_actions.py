"""Portal v2 BFF — session action + remediation + portal-catalog facade
(``/v2/sessions/{id}/*``, ``/v2/session-remediations/*``, ``/v2/portal-catalog``).

Tầng D of ``docs/specs/portal_v2/`` (HANDOFF-E §B). Split out of ``routes_v2_sessions``
for the 400-LOC route budget. COMPOSE-ONLY: every route calls the EXISTING engine
handler and forwards its result verbatim; the live-capture WebSocket (B2) DELEGATES to
the engine coroutine (same pattern as ``routes_v2_recording``), reusing its ticket/token
auth + frame pump. No ``services/runtime/*`` change, no new logic, no new dependency.
Routes register WITHOUT ``/api/`` (ingress strips it — rules.md §5.6).

Auth mirrors each engine endpoint EXACTLY (default-DENY, spec CR-5):
- ``sessions.manage`` — browser-ticket, probe, bind-worker, inherit-from, rename,
  session-remediations (get + apply);
- ``sessions.admin`` — transfer-ownership (higher-trust owner reassignment; the engine
  gates it with ``sessions.admin``, NOT ``sessions.manage`` — mirrored here);
- ``current_principal`` — portal-catalog list (engine default: any authenticated user,
  tenant-scoped internally).

The live-capture browser WS (``browser_ws_url``) is reshaped to its ``/v2`` path in
``routes_v2_sessions.v2_session_start`` (``_v2_shapes.session_start``) so the v2 UI never
sees the engine ``/sessions`` path (spec R-4).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, WebSocket

from .auth import Principal, current_principal, require_permission
from .routes_sessions_bindings import (
    BindWorkerBody,
    InheritBindingsBody,
    RenameSessionBody,
    TransferOwnerBody,
)

router = APIRouter(prefix="/v2", tags=["portal-v2"])


# ── B1/B2: live-capture browser (mint ticket + stream WS) ─────────────────────

@router.post("/sessions/{session_id}/browser-ticket")
async def v2_session_browser_ticket(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``POST /sessions/{id}/browser-ticket`` — mints the short-lived scoped
    WS ticket the FE passes as ``?ticket=`` on the browser WS. Returns {ticket, expires_in}."""
    from .routes_ws_tickets import session_browser_ticket

    return await session_browser_ticket(session_id, p)


@router.websocket("/sessions/{session_id}/browser")
async def v2_session_browser_ws(
    ws: WebSocket,
    session_id: str,
    token: str | None = Query(None),
    ticket: str | None = Query(None),
) -> None:
    """Live-capture browser stream — DELEGATES to the engine WS coroutine verbatim
    (ticket/token auth + frame pump are the engine's). Only exposes the ``/v2`` entrypoint
    path so the v2 UI stays on ``/v2`` (spec R-4). No reshape possible on a raw WebSocket."""
    from .routes_sessions_ws import browser_ws

    await browser_ws(session_id, ws, token, ticket)


# ── B3–B7: session actions ────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/probe")
async def v2_session_probe(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``POST /sessions/{id}/probe`` — portal liveness probe. Keeps the engine
    ``{ok, data: ProbeOutcome}`` envelope verbatim."""
    from .routes_sessions_probe import probe_session

    return await probe_session(session_id, p)


@router.post("/sessions/{session_id}/bind-worker")
async def v2_session_bind_worker(
    session_id: str,
    body: BindWorkerBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``POST /sessions/{id}/bind-worker`` — bind a login session to a fetch worker."""
    from .routes_sessions_bindings import bind_session_worker

    return await bind_session_worker(session_id, body, p)


@router.post("/sessions/{session_id}/inherit-from")
async def v2_session_inherit_from(
    session_id: str,
    body: InheritBindingsBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``POST /sessions/{id}/inherit-from`` — carry an expired session's bindings
    onto the freshly re-logged-in session."""
    from .routes_sessions_bindings import inherit_session_bindings

    return await inherit_session_bindings(session_id, body, p)


@router.post("/sessions/{session_id}/transfer-ownership")
async def v2_session_transfer_ownership(
    session_id: str,
    body: TransferOwnerBody,
    p: Principal = Depends(require_permission("sessions.admin")),
) -> dict:
    """Composes ``POST /sessions/{id}/transfer-ownership`` — reassign the session owner.
    Auth mirrors the engine's ``sessions.admin`` gate (higher-trust than the other B routes)."""
    from .routes_sessions_bindings import transfer_session_ownership

    return await transfer_session_ownership(session_id, body, p)


@router.patch("/sessions/{session_id}")
async def v2_session_rename(
    session_id: str,
    body: RenameSessionBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``PATCH /sessions/{id}`` — rename a login session."""
    from .routes_sessions_bindings import rename_session

    return await rename_session(session_id, body, p)


# ── B8: session remediations (repair descriptor) ──────────────────────────────

@router.get("/session-remediations/{remediation_id}")
async def v2_get_session_remediation(
    remediation_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``GET /session-remediations/{id}`` — the owner-authorized repair snapshot
    (``{ok, data: SessionRemediation}``)."""
    from .routes_session_remediations import get_session_remediation

    return await get_session_remediation(remediation_id, p)


@router.post("/session-remediations/{remediation_id}/apply")
async def v2_apply_session_remediation(
    remediation_id: str,
    request: Request,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Composes ``POST /session-remediations/{id}/apply`` — re-point every snapshot target
    onto a live destination session. Forwards ``request`` (the engine parses/validates the
    body itself → canonical 422)."""
    from .routes_session_remediations import apply_session_remediation

    return await apply_session_remediation(remediation_id, request, p)


# ── B9: portal catalog (systems list for the new-session picker) ──────────────

@router.get("/portal-catalog")
async def v2_list_portal_catalog(p: Principal = Depends(current_principal)) -> list[dict]:
    """Composes ``GET /portal-catalog`` — the caller's tenant-scoped portal list. Auth
    mirrors the engine (any authenticated user; tenant-scoped internally)."""
    from .routes_portal_catalog import list_portal_catalog

    return await list_portal_catalog(p)
