"""ASGI glue of the three-route mail server.

* :func:`route_by_path` — ``/mcp/<route>`` (exact, optional trailing ``/``) → that route's
  SDK app with the path rewritten to ``/mcp`` (where the SDK serves and where its bearer
  guard checks); anything else → the root app (``/healthz``, ``/metrics``, 404).
* :func:`run_lifespans` — each SDK app's lifespan starts its session manager (needed
  even when stateless; MCP SDK 2.3.0 "Two servers, one app"). The app is wrapped by
  ``require_bearer``, so its router is unreachable from a parent ``Mount``; this drives
  the plain ASGI lifespan protocol on each wrapped app. Same approach as
  ``servers/vendor-rest/vr_asgi.py`` (separate image, so not imported from there).
"""
from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Mapping
from typing import Any

MCP_PREFIX = "/mcp/"


def route_by_path(apps: Mapping[str, Any], root: Any) -> Any:
    async def route(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            path = scope.get("path", "")
            if path.startswith(MCP_PREFIX):
                name = path[len(MCP_PREFIX):].rstrip("/")
                if name in apps:
                    await apps[name](dict(scope, path="/mcp", raw_path=b"/mcp"),
                                     receive, send)
                    return
        await root(scope, receive, send)

    return route


class LifespanError(RuntimeError):
    """A sub-app failed to start (its lifespan answered ``startup.failed``)."""


async def _start(app: Any) -> tuple[asyncio.Queue, asyncio.Queue, asyncio.Task]:
    inbox: asyncio.Queue = asyncio.Queue()
    outbox: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(app({"type": "lifespan", "asgi": {"version": "3.0"}},
                                   inbox.get, outbox.put))
    await inbox.put({"type": "lifespan.startup"})
    reply = await outbox.get()
    if reply.get("type") != "lifespan.startup.complete":
        task.cancel()
        raise LifespanError(str(reply.get("message") or reply.get("type")))
    return inbox, outbox, task


@contextlib.asynccontextmanager
async def run_lifespans(apps: Mapping[str, Any]) -> AsyncIterator[None]:
    started: list[tuple[asyncio.Queue, asyncio.Queue, asyncio.Task]] = []
    try:
        for app in apps.values():
            started.append(await _start(app))
        yield
    finally:
        for inbox, outbox, task in reversed(started):
            await inbox.put({"type": "lifespan.shutdown"})
            await outbox.get()
            await task


__all__ = ["LifespanError", "route_by_path", "run_lifespans"]
