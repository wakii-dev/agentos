"""TD-0320: a client disconnect while a cascade step runs on a worker thread must not
close the generator (or return its connection) until that step has finished."""
from __future__ import annotations

import asyncio
import threading
import time

from services.api import routes_kb_chat


class _Req:
    def __init__(self) -> None:
        self.calls = 0

    async def is_disconnected(self) -> bool:
        self.calls += 1
        return False


def test_cancel_mid_step_waits_for_the_step_before_close():
    log: list[str] = []
    in_step = threading.Event()

    def gen():
        try:
            log.append("step-start")
            in_step.set()
            time.sleep(0.4)  # slow model step on the worker thread
            log.append("step-end")
            yield {"event": "delta", "data": {"text": "x"}}
        finally:
            log.append("closed")

    async def run() -> None:
        agen = routes_kb_chat._event_stream(gen(), _Req(), turn_id="t")
        task = asyncio.ensure_future(agen.__anext__())
        await asyncio.to_thread(in_step.wait)
        task.cancel()  # client went away mid-step
        try:
            await task
        except asyncio.CancelledError:
            pass
        await agen.aclose()

    asyncio.run(run())
    assert log.index("step-end") < log.index("closed"), log


# ── Starlette's REAL disconnect path: anyio cancel scope (level-triggered) ──────
# StreamingResponse (starlette 0.38, ASGI spec 2.3) runs the body in an anyio task
# group and cancels its scope on ``http.disconnect``. anyio re-delivers that
# cancellation at EVERY await inside the scope, so a bare ``asyncio.shield(...)``
# await in a ``finally`` raises immediately and the rest of the cleanup is skipped
# (the plain ``task.cancel()`` above is edge-triggered and never showed it).


def _slow_gen(log: list[str], in_step: threading.Event):
    try:
        log.append("step-start")
        in_step.set()
        time.sleep(0.4)
        log.append("step-end")
        yield {"event": "delta", "data": {"text": "x"}}
        yield {"event": "delta", "data": {"text": "y"}}
    finally:
        log.append("closed")


async def _drive_then_disconnect(body, in_step: threading.Event) -> None:
    import anyio

    async with anyio.create_task_group() as tg:
        async def consume() -> None:
            async for _ in body:
                pass

        async def disconnect() -> None:
            await asyncio.to_thread(in_step.wait)
            tg.cancel_scope.cancel()  # exactly what StreamingResponse does

        tg.start_soon(consume)
        tg.start_soon(disconnect)


def test_anyio_disconnect_still_waits_for_the_step_then_closes():
    log: list[str] = []
    in_step = threading.Event()
    gen = _slow_gen(log, in_step)  # held: GC must not be the one that closes it
    body = routes_kb_chat._event_stream(gen, _Req(), turn_id="t")
    asyncio.run(_drive_then_disconnect(body, in_step))
    assert "closed" in log, log  # red before the fix: close was skipped
    del gen
    assert log.index("step-end") < log.index("closed"), log


def test_anyio_disconnect_releases_the_admission_slot_after_the_conn(monkeypatch):
    """The route's own stream wrapper: the parking connection is returned only after
    the in-flight step, and the admission slot is ALWAYS released (a skipped release
    leaks a slot per disconnect until every turn of the pod answers "busy")."""
    from contextlib import contextmanager

    from services.api import admission

    log: list[str] = []
    in_step = threading.Event()

    @contextmanager
    def fake_conn():
        yield object()
        log.append("conn-returned")

    class _Slot:
        def release(self) -> None:
            log.append("slot-released")

    async def fake_acquire(_surface):
        return _Slot()

    class _Timer:
        def __init__(self, *_a): ...
        def mark_first_frame(self): ...
        def finish(self, *_a): ...
        def error(self, *_a): ...

    monkeypatch.setattr(admission, "acquire_admission", fake_acquire)
    monkeypatch.setattr(routes_kb_chat, "kb_turn_connection", fake_conn)
    monkeypatch.setattr(routes_kb_chat.kb_metrics, "KbTurnTimer", _Timer)
    monkeypatch.setattr(routes_kb_chat, "tenant_of", lambda _p: "t1")
    monkeypatch.setattr(routes_kb_chat, "_prepare_turn",
                        lambda *_a: _slow_gen(log, in_step))

    async def run() -> None:
        resp = await routes_kb_chat.kb_chat(
            routes_kb_chat.ChatBody(message="hỏi"), _Req(), p=object(), _q=object())
        await _drive_then_disconnect(resp.body_iterator, in_step)

    asyncio.run(run())
    assert "slot-released" in log, log  # red before the fix
    assert log.index("step-end") < log.index("conn-returned") < log.index("slot-released"), log
