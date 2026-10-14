"""The shared live-browser WS input relay (one core for /sessions + recording).

The /sessions capture lane used to DROP BrowserSession.handle_input()'s return value, so the
``select_open`` overlay payload (native <select> click) never reached the FE → the portal
login dropdown was un-selectable. ``relay_input_loop`` is the one shared loop both lanes call;
it FORWARDS that reply. These tests pin the contract: reply forwarded, capture event persists
+ acks, and (recording lane) no on_capture treats a stray capture event as plain input.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import WebSocketDisconnect

from services.api._browser_ws import relay_input_loop


class _FakeWS:
    def __init__(self, events: list[str]):
        self._events = list(events)
        self.sent: list[dict] = []

    async def receive_text(self) -> str:
        if not self._events:
            raise WebSocketDisconnect()
        return self._events.pop(0)

    async def send_text(self, s: str) -> None:
        self.sent.append(json.loads(s))


class _FakeSession:
    def __init__(self, reply: dict | None = None):
        self._streaming = True
        self._reply = reply
        self.captured = False

    async def handle_input(self, event: dict):
        return self._reply if event.get("type") == "click" else None

    async def capture(self) -> dict:
        self.captured = True
        return {"cookies": [{"name": "SESS"}]}


def _run(coro):
    return asyncio.run(coro)


def test_forwards_select_open_reply():
    """THE FIX: a click whose handle_input returns a select_open envelope is relayed to the
    client (so the FE can draw the dropdown overlay)."""
    sess = _FakeSession(reply={"type": "select_open", "options": ["A", "B"], "rect": {}})
    ws = _FakeWS([json.dumps({"type": "click", "x": 1, "y": 2})])
    _run(relay_input_loop(sess, ws))
    assert any(m.get("type") == "select_open" for m in ws.sent), ws.sent


def test_capture_event_persists_and_acks():
    sess = _FakeSession()
    persisted: list[dict] = []

    async def _on_cap(state: dict) -> None:
        persisted.append(state)

    ws = _FakeWS([json.dumps({"type": "capture"})])
    _run(relay_input_loop(sess, ws, on_capture=_on_cap))
    assert sess.captured and persisted
    assert any(m.get("type") == "captured" for m in ws.sent), ws.sent


def test_no_on_capture_treats_capture_as_plain_input():
    """Recording lane: no on_capture → a stray capture event falls to handle_input (no crash,
    capture() not called — recording auto-captures on URL-match, not via this event)."""
    sess = _FakeSession()
    ws = _FakeWS([json.dumps({"type": "capture"})])
    _run(relay_input_loop(sess, ws))
    assert sess.captured is False


def test_non_reply_input_sends_nothing():
    sess = _FakeSession(reply=None)
    ws = _FakeWS([json.dumps({"type": "move", "x": 5, "y": 6})])
    _run(relay_input_loop(sess, ws))
    assert ws.sent == []
