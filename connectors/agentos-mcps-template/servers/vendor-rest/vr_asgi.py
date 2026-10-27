"""ASGI pieces of the adapter that do not need the MCP SDK (testable in ``services/tests``).

* :func:`idempotency_from_meta` — the platform puts a write's idempotency key in the
  JSON-RPC body (``params._meta["io.agentos/idempotency-key"]``, ``mcp_wire.call_tool``),
  but an SDK tool handler only sees the request HEADERS (``CallContext.headers``). This
  wrapper reads the body once, copies the key into :data:`vr_engine.IDEMPOTENCY_HEADER`
  and replays the body unchanged. Any inbound header of that name is dropped first, so
  the key can only come from the body the platform signed off.
* :func:`dispatch` — ``/<server_key>/…`` → that vendor's app with the prefix stripped
  (the same routing as ``tools/mcp_mock --server all``), anything else → the root app.
* :func:`run_lifespans` — Starlette never runs a sub-app's lifespan, and each SDK app's
  lifespan starts its session manager (required even when stateless — MCP SDK v2.3.0
  docs "Two servers, one app"). The SDK app is wrapped by ``require_bearer``, so its
  router is not reachable; this drives the plain ASGI lifespan protocol on each wrapped
  app instead, which the wrapper passes through.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Any

from vr_engine import IDEMPOTENCY_HEADER, IDEMPOTENCY_META_KEY

ASGI = Callable[[dict, Callable[[], Awaitable[dict]], Callable[[dict], Awaitable[None]]],
                Awaitable[None]]
#: Above this the body is passed through untouched (the SDK answers 413 for it anyway).
MAX_INSPECT_BYTES = 4 * 1024 * 1024
_HEADER = IDEMPOTENCY_HEADER.encode("latin-1")


def _key_of(body: bytes) -> str | None:
    try:
        msg = json.loads(body)
    except ValueError:
        return None
    if not isinstance(msg, dict) or msg.get("method") != "tools/call":
        return None
    meta = (msg.get("params") or {}).get("_meta") if isinstance(msg.get("params"), dict) \
        else None
    key = meta.get(IDEMPOTENCY_META_KEY) if isinstance(meta, dict) else None
    if isinstance(key, str) and key.strip() and key.isascii() and \
            not any(c in key for c in "\r\n"):
        return key.strip()
    return None


def idempotency_from_meta(app: ASGI) -> ASGI:
    async def wrapped(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await app(scope, receive, send)
            return
        headers = [(k, v) for k, v in scope.get("headers") or [] if k.lower() != _HEADER]
        if scope.get("method") != "POST":
            await app(dict(scope, headers=headers), receive, send)
            return
        chunks: list[bytes] = []
        size, more = 0, True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            chunks.append(chunk)
            size += len(chunk)
            more = message.get("more_body", False)
        body = b"".join(chunks)
        key = _key_of(body) if size <= MAX_INSPECT_BYTES else None
        if key is not None:
            headers.append((_HEADER, key.encode("latin-1")))
        sent = False

        async def replay() -> dict:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await app(dict(scope, headers=headers), replay, send)

    return wrapped


def dispatch(apps: Mapping[str, ASGI], root: ASGI) -> ASGI:
    async def route(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            key, sep, rest = scope.get("path", "").lstrip("/").partition("/")
            if key in apps:
                path = "/" + rest if sep else "/"
                await apps[key](dict(scope, path=path, raw_path=path.encode("latin-1")),
                                receive, send)
                return
        await root(scope, receive, send)

    return route


class LifespanError(RuntimeError):
    """A sub-app failed to start (its lifespan answered ``startup.failed``)."""


async def _start(app: ASGI) -> tuple[asyncio.Queue, asyncio.Queue, asyncio.Task]:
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
async def run_lifespans(apps: Mapping[str, ASGI]) -> AsyncIterator[None]:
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


__all__ = ["MAX_INSPECT_BYTES", "LifespanError", "dispatch", "idempotency_from_meta",
           "run_lifespans"]
