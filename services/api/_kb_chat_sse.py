"""SSE bridge of ``POST /kb/chat`` — the sync cascade generator onto the async response.

Split out of ``routes_kb_chat`` (400-LOC route budget, kb-v2-port T-11) without a
behaviour change; ``routes_kb_chat`` re-exports :func:`_event_stream` so the route and
its tests keep one name.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterator
from typing import Any

import anyio
from fastapi import Request

from ._kb_chat_contract import done_payload
from services.runtime.knowledge import metrics as kb_metrics

logger = logging.getLogger("agentos.api.routes_kb_chat")

#: End-of-iteration marker for driving the sync generator via asyncio.to_thread.
_STREAM_END = object()


def _sse_frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"



async def _event_stream(
    events: Iterator[dict[str, Any]], request: Request, *, turn_id: str,
    timer: "kb_metrics.KbTurnTimer | None" = None,
) -> AsyncIterator[str]:
    """Bridge the sync cascade generator onto the async SSE response.

    A client disconnect stops the drive loop; the generator is always closed. A
    mid-stream exception becomes the contract ``error`` frame instead of a torn
    response (the user has already seen partial text, so the stream must end with
    a frame that tells the FE to discard it).

    ``timer`` (a per-turn :class:`~services.runtime.knowledge.metrics.KbTurnTimer`,
    T-8) observes the R-1 TTFT (first user-visible frame) + R-2 full-turn latency
    per tenant, and the R-4 transport-error count. It records nothing itself until
    the tier is known at ``done`` (first-frame is deferred inside the timer), so a
    torn stream still counts as an error without a bogus latency sample.
    """
    loop = asyncio.get_running_loop()
    inflight: "asyncio.Future[Any] | None" = None
    try:
        while True:
            if await request.is_disconnected():
                return
            try:
                # Shielded: a client disconnect cancels THIS await, not the worker
                # step — the sync generator (and its DB connection) is still running
                # on a thread and must finish before close/park touch it (TD-0320).
                inflight = loop.run_in_executor(None, next, events, _STREAM_END)
                event = await asyncio.shield(inflight)
            except Exception as exc:  # noqa: BLE001 — terminal: never a torn stream
                logger.error("kb chat %s: stream failed mid-turn: %s", turn_id, exc)
                if timer is not None:
                    timer.error("STREAM_FAILED")
                yield _sse_frame("error", {
                    "error": "STREAM_FAILED",
                    "message_vi": "Phiên trả lời bị gián đoạn — vui lòng thử lại.",
                })
                return
            if event is _STREAM_END:
                return
            name = str(event.get("event") or "")
            data = event.get("data") or {}
            if name == "done":
                # TTFT is the time to the FIRST visible frame; mark it here too so a
                # frame-free turn (immediate done) still records a TTFT == turn time.
                # mark_first_frame is idempotent — an earlier delta already pinned it.
                if timer is not None:
                    timer.mark_first_frame()
                    timer.finish(str(data.get("tier") or "other"))
                yield _sse_frame("done", done_payload(data))
                return
            if name == "error":
                if timer is not None:
                    timer.error(str(data.get("error") or "STREAM_FAILED"))
                yield _sse_frame("error", data)
                return
            if timer is not None:
                timer.mark_first_frame()
            yield _sse_frame(name or "message", data)
    finally:
        # Serialise cleanup AFTER any in-flight step: closing a generator executing
        # on another thread returned the parking conn while in use → corrupt psycopg
        # → native crash (perf S2 2026-10-12, TD-0320). anyio-shielded: Starlette
        # cancels a disconnect via an anyio scope that re-cancels EVERY await, so a
        # bare asyncio.shield() await raised at once and skipped this cleanup.
        with anyio.CancelScope(shield=True):
            if inflight is not None and not inflight.done():
                await asyncio.wait([inflight])
            try:
                await asyncio.to_thread(events.close)
            except Exception as exc:  # noqa: BLE001 — cleanup must not mask the outcome
                logger.warning("kb chat %s: generator close failed: %s", turn_id, exc)
