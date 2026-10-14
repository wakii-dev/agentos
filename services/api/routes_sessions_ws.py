"""Live-browser capture WebSocket — ``WS /sessions/{session_id}/browser``.

Split out of ``routes_sessions.py`` (code-health 400-LOC route guardrail, MR394
package 2A.1). Behaviour-preserving move: identical path, identical authenticate →
authorize → tenant-scoped meta lookup → accept ordering, identical close codes
(4003 forbidden / 4001 unauthorized / 4004 session not found / 4500 start failure),
identical status/ping/keepalive frames and identical capture persistence.

``_ws_authenticate`` stays in ``routes_sessions`` on purpose: it reads that module's
``DEV_AUTH`` global (tests patch ``services.api.routes_sessions.DEV_AUTH``), so the
gate must keep resolving through the original module namespace.
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Query, WebSocket

from ._sessions_helpers import _jwt_ttl_seconds
from ..runtime.session_identity import (
    SessionLane,
    persist_session_identity,
    resolve_inherited_identity,
)
from ._ws_ticket import resolve_ws_principal
from .routes_sessions import _get_vault, _vault_tenant, _ws_authenticate

logger = logging.getLogger("agentops.api.routes_sessions")

router = APIRouter(tags=["sessions"])


@router.websocket("/sessions/{session_id}/browser")
async def browser_ws(
    session_id: str,
    ws: WebSocket,
    token: str | None = Query(None),
    ticket: str | None = Query(None),
):
    from ..runtime.browser_session import BrowserSession

    # TD-0148 (additive, non-breaking): prefer a short-lived scoped ``?ticket=``
    # (stateless-verified); else the legacy ``?token=`` JWT. Invalid ticket → 4001.
    try:
        principal = resolve_ws_principal(
            ticket=ticket, token=token,
            scope=f"sess:{session_id}", jwt_authenticate=_ws_authenticate,
        )
        # Same gate as the HTTP session endpoints, through the ONE dual-read evaluator.
        from .authz_evaluator import authorize
        if not authorize(principal, "sessions.manage").allow:
            raise PermissionError("forbidden")
    except PermissionError:
        await ws.accept()
        await ws.close(code=4003, reason="forbidden")
        return
    except Exception:
        await ws.accept()
        await ws.close(code=4001, reason="unauthorized")
        return

    vault = _get_vault()
    tid = _vault_tenant(principal)
    meta = vault._read_meta(session_id, tenant_id=tid)
    if not meta or meta.get("revoked"):
        await ws.accept()
        await ws.close(code=4004, reason="session not found")
        return

    await ws.accept()

    async def _persist_capture(state: dict) -> None:
        blob = json.dumps(state).encode()
        # R-09/Q4: derive TTL from the captured token's real exp so the pre-flight
        # liveness check works for the live-browser (WS) capture path too — not
        # only the manual /capture endpoint.
        ttl_seconds = _jwt_ttl_seconds(state)
        vault.put(session_id, blob, actor=principal.username,
                  source_system=meta.get("source_system"), ttl_seconds=ttl_seconds)
        vmeta = vault._read_meta(session_id) or {}
        for k in ("name", "entity", "target_url", "success_pattern"):
            if meta.get(k):
                vmeta[k] = meta[k]
        # MR394 package 2B: same shared identity writer as the HTTP capture lane — one
        # validated policy, one provenance rule, no per-lane copy.
        identity = resolve_inherited_identity(
            vault, vmeta, tenant_id=tid, lane=SessionLane.CAPTURE
        )
        persist_session_identity(
            vault, session_id, identity, base_meta=vmeta, status="captured"
        )

    session = BrowserSession(session_id, on_captured=_persist_capture)
    target_url = meta.get("target_url", "about:blank")
    success_pattern = meta.get("success_pattern")

    from ..runtime.browser_session import ws_keepalive

    async def _send_status(phase: str) -> None:
        # Best-effort BE→FE liveness/progress so the client doesn't false-alarm
        # "no frames yet" during the (slow) cold-launch + navigation. The FE resets
        # its first-frame timeout on any status/ping frame and paints a soft phase note.
        try:
            await ws.send_text(json.dumps({"type": "status", "phase": phase}))
        except Exception:
            pass

    async def _send_keepalive_ping() -> None:
        # Best-effort single keepalive ping (the FE re-arms its first-frame timer on it
        # and otherwise ignores it). Wrapped so a send on a half-closed socket can't raise.
        try:
            await ws.send_text(json.dumps({"type": "ping"}))
        except Exception:
            pass

    async def _start_with_heartbeat() -> None:
        # A short-interval heartbeat runs DURING start() so the gap inside a long
        # goto() (no status frame between "navigating" and "ready") still carries
        # liveness — the default 20s keepalive is longer than the FE's first-frame
        # window, so a slow page would otherwise trip the false "no frames" warning.
        hb = asyncio.create_task(ws_keepalive(ws, interval=5.0))
        try:
            await session.start(
                target_url, success_pattern=success_pattern,
                source_system=meta.get("source_system"), on_progress=_send_status,
            )
        finally:
            hb.cancel()
            try:
                await hb
            except asyncio.CancelledError:
                pass

    try:
        await _start_with_heartbeat()
    except Exception as exc:
        # Honest close: carry the real error + an explicit non-1000 code so the FE
        # surfaces the actual cause instead of the generic "worker not ready" fallback
        # (a bare ws.close() defaulted to code 1000 + empty reason, mislabeling start
        # failures as a clean disconnect).
        await ws.send_text(json.dumps({"type": "error", "message": str(exc)}))
        await ws.close(code=4500, reason=str(exc)[:120])
        return

    # Bridge the start()→first-screencast-frame handoff: the boot 5s heartbeat is
    # cancelled when start() returns, but the gather's keepalive only pings at 20s —
    # longer than the FE's 15s first-frame window. One ping NOW resets that window at
    # the exact moment streaming begins, so a page that finished navigation ("ready")
    # but renders its first frame a touch slowly can't trip the false "no frames" warning.
    await _send_keepalive_ping()

    from ._browser_ws import relay_input_loop  # shared input relay — now FORWARDS select_open
    try:
        await asyncio.gather(
            session.stream_frames(ws),
            relay_input_loop(session, ws, on_capture=_persist_capture),
            ws_keepalive(ws),
        )
    except Exception as exc:
        logger.warning("session WS stream error: %s", exc)
    finally:
        await session.close()
