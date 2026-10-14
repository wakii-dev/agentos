"""Shared live-browser WS input relay — ONE core for both browser-capture surfaces.

The session-capture WS (``routes_sessions``) and the recording-teach WS (``routes_recording``)
drive the SAME ``BrowserSession`` screencast + input engine. The ONLY thing that diverged was
this input loop: the recording lane forwarded ``BrowserSession.handle_input()``'s RETURN value
(the ``{"type":"select_open", options, rect}`` envelope a native ``<select>`` click produces,
so the FE can draw the option overlay) back to the client; the sessions lane DROPPED it —
which is exactly why a portal login dropdown was un-selectable in the /sessions capture browser.

Both lanes now call this one loop. The lane-specific chrome (auth, the recorder ``on_step``
push + pooled-registry heartbeat, the per-tenant live registry) stays in each route — only the
input relay is shared, so this is a thin shared seam, not a fork-by-mode mega-handler.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger("agentops.api.browser_ws")


async def relay_input_loop(
    session: Any,
    ws: WebSocket,
    *,
    on_capture: "Callable[[dict], Awaitable[None]] | None" = None,
) -> None:
    """Relay client input events to the ``BrowserSession`` and its replies back to the client.

    * A ``{"type":"capture"}`` event (the "Lưu phiên" finalize) → ``session.capture()`` →
      ``on_capture(state)`` (persist) → ``{"type":"captured", "state": …}``. Only honored when
      ``on_capture`` is provided (the recording lane auto-captures on URL-match instead).
    * Any other event → ``session.handle_input(event)`` and — CRUCIALLY — relay its return
      (e.g. the ``select_open`` overlay payload for a native ``<select>``) back to the client.

    A client disconnect / loop error stops the stream (``session._streaming = False``) so the
    enclosing ``asyncio.gather`` unwinds and the caller's ``finally`` closes the session.
    """
    try:
        while True:
            event = json.loads(await ws.receive_text())
            if event.get("type") == "capture" and on_capture is not None:
                state = await session.capture()
                await on_capture(state)
                await ws.send_text(json.dumps({"type": "captured", "state": state}))
            else:
                reply = await session.handle_input(event)
                if reply:
                    try:
                        await ws.send_text(json.dumps(reply))
                    except Exception:  # noqa: BLE001 - client may have gone away mid-relay
                        pass
    except WebSocketDisconnect:
        session._streaming = False  # normal client close
    except Exception as exc:  # noqa: BLE001 - any loop error ends the stream cleanly
        logger.debug("browser WS input loop ended: %s", exc)
        session._streaming = False
