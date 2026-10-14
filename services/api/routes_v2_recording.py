"""Portal v2 BFF — "Dạy Portal" recording live-view + review + test-run
(``/v2/setup/agents/*``).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(f), OQ-5). Scope
expansion of the setup wizard's teach step: the v2 UI needs to (1) watch the recording
live (WS), (2) review a saved recording's steps, (3) test-run it + poll status + fetch
downloaded files — capabilities the engine ALREADY exposes under ``/v1/agents/*``.

COMPOSE-ONLY (spec CR-2): every route calls the EXISTING engine handler and forwards the
result. The only reshape is swapping self-referential ``/v1/agents/...`` URLs in the
payload to their ``/v2/setup/agents/...`` facade path (``_v2_shapes``), so the v2 UI
never sees ``/v1`` (spec R-4 invariant). No ``services/runtime/*`` change, no new logic,
no new dependency. Routes register WITHOUT ``/api/`` (ingress strips it — rules.md §5.6).

The live-view WebSocket (OQ-5, Option A) is a DELEGATION route: it re-registers a ``/v2``
WS path whose body just ``await``s the engine coroutine ``recording_stream_ws`` — reusing
its ticket/token auth, owner-pod proxy and frame pump verbatim. The engine's owner-proxy
still uses the ``/v1`` path INTERNALLY between pods (never exposed to the client).

Auth: each route declares the SAME dependency as the engine endpoint it wraps
(default-DENY, spec CR-5): ``recording.manage`` for ticket/detail/test-run/status,
``current_principal_or_token`` for the file stream (accepts ``?t=`` for <a href> clicks).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, WebSocket

from .auth import Principal, current_principal_or_token, require_permission
from ._recording_shared import TestRunBody
from . import _v2_shapes as shapes

router = APIRouter(prefix="/v2/setup", tags=["portal-v2"])


# ── Live view: mint WS ticket + the stream WebSocket (OQ-5 Option A) ──────────

@router.post("/agents/{agent_id}/recordings/{recording_id}/stream-ticket")
async def v2_recording_stream_ticket(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /v1/agents/{aid}/recordings/{rid}/stream-ticket`` — mints the
    short-lived scoped WS ticket, and adds the ``/v2`` ``ws_url`` the FE connects to
    (``?ticket=``) so the client never learns the ``/v1`` stream path."""
    from .routes_ws_tickets import recording_stream_ticket

    resp = await recording_stream_ticket(
        agent_id, recording_id, p, allow_provisional=True
    )
    return {"ok": True, "data": shapes.recording_stream_ticket(
        resp, agent_id, recording_id
    )}


@router.websocket("/agents/{agent_id}/recordings/{recording_id}/stream")
async def v2_recording_stream_ws(
    ws: WebSocket,
    agent_id: str,
    recording_id: str,
    token: str | None = Query(None),
    ticket: str | None = Query(None),
    proxied: str | None = Query(None, alias="_proxied"),
) -> None:
    """Live-recording stream — DELEGATES to the engine WS coroutine verbatim (OQ-5
    Option A). All auth (ticket/token), owner-pod proxy and frame/step pumping are the
    engine's; this route only exposes the ``/v2`` entrypoint path so the v2 UI stays on
    ``/v2`` (spec R-4). No reshape possible/needed on a raw WebSocket."""
    from .routes_recording import recording_stream_ws

    await recording_stream_ws(
        agent_id, recording_id, ws, token, ticket, proxied,
        allow_provisional=True,
    )


# ── Review: recording detail (list of recorded steps) ────────────────────────

@router.get("/agents/{agent_id}/recordings/{recording_id}")
async def v2_get_recording(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``GET /v1/agents/{aid}/recordings/{rid}`` — the saved recording with its
    ``recorded_steps`` + last ``test_result``. Rewrites the embedded
    ``test_result.downloads[].download_url`` (/v1 → /v2) so the detail view never leaks
    ``/v1`` (spec R-4); every other field passes through unchanged."""
    from .routes_recording_library import get_recording

    resp = await get_recording(
        agent_id, recording_id, p, allow_provisional=True
    )
    return {"ok": True, "data": shapes.recording_detail(resp)}


# ── Test-run: start (async) + poll status + download file ─────────────────────

@router.post("/agents/{agent_id}/recordings/{recording_id}/test-run")
async def v2_recording_test_run(
    agent_id: str,
    recording_id: str,
    body: TestRunBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /v1/agents/{aid}/recordings/{rid}/test-run`` — starts the async
    replay. Rewrites the returned ``poll_url`` to its ``/v2`` facade path."""
    from .routes_recording_library import recording_test_run

    resp = await recording_test_run(
        agent_id, recording_id, body, p, allow_provisional=True
    )
    return {"ok": True, "data": shapes.recording_test_run_start(resp)}


@router.get("/agents/{agent_id}/recordings/{recording_id}/test-run/status")
async def v2_recording_test_run_status(
    agent_id: str,
    recording_id: str,
    invocation_id: str | None = Query(None),
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``GET /v1/.../test-run/status`` — polls the latest replay result.
    Rewrites each ``downloads[].download_url`` to its ``/v2`` facade path."""
    from .routes_recording_library import recording_test_run_status

    resp = await recording_test_run_status(
        agent_id, recording_id, invocation_id, p, allow_provisional=True
    )
    return {"ok": True, "data": shapes.recording_test_run_status(resp)}


@router.get("/agents/{agent_id}/recordings/{recording_id}/test-run/file")
async def v2_test_run_download_file(
    agent_id: str,
    recording_id: str,
    key: str = Query(..., description="S3 key returned by the test-run download entry"),
    p: Principal = Depends(current_principal_or_token),
):
    """Composes ``GET /v1/.../test-run/file`` — streams a file downloaded during a
    test-run. Uses ``current_principal_or_token`` (accepts ``?t=``) so the reshaped
    ``download_url`` works as a plain ``<a href>`` click. The engine re-validates the
    tenant/recording key scope; the raw ``Response`` is forwarded unchanged."""
    from .routes_recording_library import test_run_download_file

    return await test_run_download_file(
        agent_id, recording_id, key, p, allow_provisional=True
    )
