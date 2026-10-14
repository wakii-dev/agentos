"""Owner-pod reverse proxy for live recordings (spec recording-owner-pod-ws-routing).

A live recording's pooled browser context is bound to the api pod that handled
``/start`` (its ``chromium.connect()`` connection; the Playwright run-server closes
the context when that connection drops, so it is NOT re-attachable from another
pod). With api replicas > 1 the live ``/stream`` WebSocket — and the ``/stop`` /
``/discard`` HTTP calls — can land on a NON-owning replica, which has no live
session and would close the socket (browser preview never streams) or 404 the stop.

This module reverse-proxies such a request to the OWNING pod, whose address is
stored on the live-session row (``recording_sessions_live.owner_pod``,
``"<podIP>:8000"``). It dials the pod IP **directly** (not the Service VIP) so
kube-proxy load-balancing / ClientIP affinity cannot bounce it back to a wrong pod.

Loop guard: the forwarded request carries ``?_proxied=1``. The owner pod, even on
its own local miss, will NOT re-proxy a request that already has the marker — so a
stale/relocated session degrades to a clean ``4010``/``404`` after exactly one hop,
never an A→B→A loop.

Uses ``aiohttp`` (already a dependency) for the upstream WS client and ``httpx``
(already a dependency) for the upstream HTTP call — no new dependency.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger("agentops.api.owner_proxy")

PROXY_MARKER = "_proxied"
# Bounded connect to the owner pod: it is in-cluster (same node-net), so a healthy
# owner answers in ms. A long stall means the owner is gone/wedged → fail fast to a
# clean 4010/502 rather than hanging the client (the very symptom we are fixing).
_CONNECT_TIMEOUT_S = 5.0
_HTTP_TIMEOUT_S = 15.0


class OwnerUnreachable(Exception):
    """The owning pod could not be reached (gone / wedged / network) — the caller
    should degrade to ``4010 re-record`` (WS) or ``502`` (HTTP), never hang."""


def is_proxied(value: Optional[str]) -> bool:
    """True when a request already carries the one-hop proxy marker (loop guard).

    Accepts the raw query-param value (``"1"``/``None``). Treats only an explicit
    truthy marker as proxied so a normal client request is never mistaken for one."""
    return str(value or "").strip() in ("1", "true", "True")


async def proxy_ws_to_owner(
    ws: WebSocket, owner_addr: str, *, path: str, token: Optional[str],
    ticket: Optional[str] = None,
) -> None:
    """Reverse-proxy an accepted-or-not client WS to the owner pod and relay both ways.

    Opens ``ws://{owner_addr}{path}?token=…&_proxied=1`` (pod IP direct). On a
    successful upstream connect the client WS is accepted and frames are relayed in
    both directions until either side closes. On an upstream connect failure raises
    ``OwnerUnreachable`` (the client WS is left un-accepted so the caller can close
    with a clear code). Never raises for a mid-stream disconnect — that ends the relay
    cleanly.

    TD-0148: when a short-lived ``ticket`` is supplied it is forwarded verbatim so the
    OWNER pod re-verifies the SAME stateless ticket (the derived signing key is shared
    across pods, so a ticket valid within its 60s TTL is valid on the owner too — this
    is why the ticket is deliberately multi-use, not single-use)."""
    import aiohttp

    params = {PROXY_MARKER: "1"}
    if ticket:
        params["ticket"] = ticket
    if token:
        params["token"] = token
    url = f"ws://{owner_addr}{path}"
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=_CONNECT_TIMEOUT_S)
    session = aiohttp.ClientSession(timeout=timeout)
    try:
        upstream = await session.ws_connect(url, params=params, heartbeat=30.0)
    except Exception as exc:  # noqa: BLE001 - connect failure → caller closes 4010
        await session.close()
        logger.warning("owner-proxy WS connect failed (owner=%s): %s", owner_addr, exc)
        raise OwnerUnreachable(str(exc)) from exc

    try:
        await ws.accept()
    except Exception as exc:  # noqa: BLE001 - client vanished during owner connect
        # The client disconnected in the sub-second window between the upstream
        # connect and accept(). Release the just-opened upstream WS + aiohttp
        # session so they don't leak ("Unclosed client session"), then return
        # cleanly (the caller has nothing more to do — the client is gone).
        try:
            await upstream.close()
        except Exception:  # noqa: BLE001 - best-effort
            pass
        await session.close()
        logger.debug("owner-proxy client gone before accept (owner=%s): %s", owner_addr, exc)
        return
    logger.info("owner-proxy WS relaying to owner=%s path=%s", owner_addr, path)

    async def client_to_owner() -> None:
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                text = msg.get("text")
                if text is not None:
                    await upstream.send_str(text)
                    continue
                data = msg.get("bytes")
                if data is not None:
                    await upstream.send_bytes(data)
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # noqa: BLE001 - end the relay cleanly
            logger.debug("owner-proxy client→owner ended: %s", exc)

    async def owner_to_client() -> None:
        from aiohttp import WSMsgType
        try:
            async for m in upstream:
                if m.type == WSMsgType.TEXT:
                    await ws.send_text(m.data)
                elif m.type == WSMsgType.BINARY:
                    await ws.send_bytes(m.data)
                elif m.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.ERROR):
                    break
        except Exception as exc:  # noqa: BLE001 - end the relay cleanly
            logger.debug("owner-proxy owner→client ended: %s", exc)

    c2o = asyncio.create_task(client_to_owner())
    o2c = asyncio.create_task(owner_to_client())
    try:
        # First side to finish (a close on either end) tears the relay down.
        done, pending = await asyncio.wait(
            {c2o, o2c}, return_when=asyncio.FIRST_COMPLETED
        )
        for t in pending:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
    finally:
        # Capture the owner's WS close code BEFORE we close from our side so the
        # FE's close-code contract (4010 re-record / 4003 forbidden / 4012 retry)
        # holds across the proxy hop — mirroring the direct-serve path. When the
        # CLIENT closed first we initiated the upstream close, so close_code is
        # None → fall back to a normal 1000 (the client socket is already gone).
        owner_code = getattr(upstream, "close_code", None)
        try:
            await upstream.close()
        except Exception:  # noqa: BLE001 - best-effort
            pass
        owner_code = getattr(upstream, "close_code", None) or owner_code
        await session.close()
        try:
            await ws.close(code=int(owner_code) if owner_code else 1000)
        except Exception:  # noqa: BLE001 - client may already be gone
            pass


async def proxy_http_to_owner(
    owner_addr: str, *, method: str, path: str, authorization: Optional[str]
) -> tuple[int, dict]:
    """Reverse-proxy a recording control call (``/stop`` / ``/discard``) to the owner
    pod and return ``(status_code, json_body)``.

    Forwards the caller's ``Authorization`` header (the owner re-authorizes the same
    principal) and the ``_proxied=1`` loop marker. Raises ``OwnerUnreachable`` on a
    transport failure so the caller degrades cleanly instead of leaking a 500."""
    import httpx

    url = f"http://{owner_addr}{path}"
    headers = {}
    if authorization:
        headers["Authorization"] = authorization
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_S) as client:
            resp = await client.request(
                method, url, params={PROXY_MARKER: "1"}, headers=headers
            )
    except Exception as exc:  # noqa: BLE001 - transport failure → caller maps to 502
        logger.warning("owner-proxy HTTP %s failed (owner=%s): %s", method, owner_addr, exc)
        raise OwnerUnreachable(str(exc)) from exc
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001 - non-JSON body (unexpected) → wrap
        body = {"ok": resp.status_code < 400, "status": resp.status_code}
    return resp.status_code, body
