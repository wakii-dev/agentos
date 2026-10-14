"""Regression test locking in the PURE-ASGI shape of ``_TraceMiddleware``.

``services.api.app._TraceMiddleware`` is deliberately a pure-ASGI middleware, NOT
a Starlette ``BaseHTTPMiddleware`` (``@app.middleware("http")``). BaseHTTPMiddleware
buffers the whole response and breaks long-lived SSE (``EventSourceResponse``): on a
client disconnect it raises ``RuntimeError: No response returned``, which surfaced as
api crash-loops (exit 137) under concurrent ``/runs/stream`` + ``/approvals/stream``
load.

A future refactor to ``@app.middleware("http")`` would silently reintroduce that bug
with NO failing test — these tests are that guard. They are DB-free and run in the
(blocking) be-checks subset.
"""
from __future__ import annotations

import inspect

import pytest
from starlette.middleware.base import BaseHTTPMiddleware

from services.api.app import _TraceMiddleware, app


# ───────────────────────── 1. structural: pure-ASGI shape ────────────────────

def test_trace_middleware_is_not_base_http_middleware():
    """The whole point: it must NOT be a BaseHTTPMiddleware (which buffers and
    breaks SSE). A refactor to ``@app.middleware('http')`` would fail here."""
    assert not issubclass(_TraceMiddleware, BaseHTTPMiddleware), (
        "_TraceMiddleware must stay a PURE-ASGI middleware; BaseHTTPMiddleware "
        "buffers responses and breaks long-lived SSE (exit-137 crash-loop)."
    )


def test_trace_middleware_has_pure_asgi_callable_shape():
    """Pure-ASGI contract: ``__call__(self, scope, receive, send)`` and an
    ``__init__(self, app)`` that just wraps the inner ASGI app."""
    call = _TraceMiddleware.__call__
    assert inspect.iscoroutinefunction(call), "__call__ must be async (ASGI)"
    params = list(inspect.signature(call).parameters)
    assert params == ["self", "scope", "receive", "send"], (
        f"pure-ASGI __call__ must be (self, scope, receive, send), got {params}"
    )
    init_params = list(inspect.signature(_TraceMiddleware.__init__).parameters)
    assert init_params == ["self", "app"], (
        f"pure-ASGI __init__ must be (self, app), got {init_params}"
    )


# ────────────────────── 2. it is actually installed on the app ───────────────

def test_trace_middleware_installed_on_app():
    installed = [m.cls for m in app.user_middleware]
    assert _TraceMiddleware in installed, (
        "_TraceMiddleware is not installed on the app middleware stack"
    )


# ─────────────────── 3. behavioral: streams chunks straight through ──────────

def _http_scope(path: str = "/stream") -> dict:
    return {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [],
        "query_string": b"",
    }


async def _drain(middleware, scope, receive):
    """Drive the middleware and collect every ASGI message it sends."""
    sent: list[dict] = []

    async def send(message):
        sent.append(message)

    await middleware(scope, receive, send)
    return sent


@pytest.mark.asyncio
async def test_streams_each_chunk_through_without_buffering():
    """A streaming inner app emits 3 body chunks with more_body=True; the
    middleware must forward EACH chunk as it is produced (no coalescing, no
    waiting for a return value)."""
    chunks = [b"data: 1\n\n", b"data: 2\n\n", b"data: 3\n\n"]

    async def streaming_app(scope, receive, send):
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/event-stream")],
        })
        for i, chunk in enumerate(chunks):
            await send({
                "type": "http.response.body",
                "body": chunk,
                "more_body": i < len(chunks) - 1,
            })

    mw = _TraceMiddleware(streaming_app)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    sent = await _drain(mw, _http_scope(), receive)

    # start + 3 body messages, in order, each chunk preserved (not coalesced).
    assert sent[0]["type"] == "http.response.start"
    body_msgs = [m for m in sent if m["type"] == "http.response.body"]
    assert [m["body"] for m in body_msgs] == chunks, "chunks were coalesced/reordered"
    assert body_msgs[-1].get("more_body", False) is False


@pytest.mark.asyncio
async def test_client_disconnect_does_not_raise_no_response_returned():
    """The BaseHTTPMiddleware failure mode is ``RuntimeError: No response
    returned`` on client disconnect mid-stream. A pure-ASGI middleware must
    simply forward the disconnect and NOT raise — even if the inner app stops
    sending and never 'returns a response'."""

    async def disconnecting_app(scope, receive, send):
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/event-stream")],
        })
        await send({"type": "http.response.body", "body": b"data: 1\n\n", "more_body": True})
        # Stream until the client goes away, exactly like an SSE generator loop.
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                # Inner app returns WITHOUT completing the response — exactly the
                # case that makes BaseHTTPMiddleware raise "No response returned".
                return

    mw = _TraceMiddleware(disconnecting_app)

    events = iter([
        {"type": "http.request", "body": b"", "more_body": False},
        {"type": "http.disconnect"},
    ])

    async def receive():
        return next(events)

    # Must NOT raise RuntimeError("No response returned") or anything else.
    sent = await _drain(mw, _http_scope(), receive)
    assert any(m["type"] == "http.response.start" for m in sent)


# ──────────────────── 4. non-http scopes forwarded untouched ─────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("scope_type", ["lifespan", "websocket"])
async def test_non_http_scope_forwarded_untouched(scope_type):
    """lifespan / websocket scopes must be passed straight to the inner app
    (the middleware only wraps the 'http' path in a tracing span)."""
    seen: dict = {}

    async def inner(scope, receive, send):
        seen["scope_type"] = scope.get("type")
        await send({"type": f"{scope_type}.ack"})

    mw = _TraceMiddleware(inner)

    async def receive():
        return {"type": f"{scope_type}.connect"}

    sent = await _drain(mw, {"type": scope_type}, receive)
    assert seen["scope_type"] == scope_type
    assert sent == [{"type": f"{scope_type}.ack"}]
