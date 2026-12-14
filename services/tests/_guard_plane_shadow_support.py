"""Shared fakes for the Guard Plane shadow tests: a recording Shadow, a fake turn, a loopback stub."""
from __future__ import annotations

import http.server
import importlib
import json
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

TURN_ID = "turn-42"
QUESTION = "Nghỉ phép năm được mấy ngày"
TEXT = "SECRET-QUESTION-7731 số điện thoại 0901234567"
TOKEN = "tok-SECRET-9913"
SHADOW_LOGGER = "guard_plane.shadow"
SHADOW_MODULE = "services.runtime.ai.guard.shadow"


class RecordingShadow:
    """Stands in for ``Shadow``: records every submit, in order, into ``events``."""

    def __init__(self, events: list | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.events = events if events is not None else []

    def submit(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        self.events.append(("shadow", kwargs["check_id"], kwargs["text"]))


class _FakeConn:
    def commit(self) -> None:
        return None


class _FakeRed:
    token_map: dict = {}

    def redact_text(self, text: str) -> str:
        return text


def fake_turn(**overrides: Any) -> SimpleNamespace:
    """A KB turn with only the attributes the guard and output paths read."""
    turn = SimpleNamespace(
        turn_id=TURN_ID,
        question=TEXT,
        clean_question=TEXT,
        search_question=QUESTION,
        tenant_id="tenant-a",
        conversation_id="conv-1",
        conn=_FakeConn(),
        red=_FakeRed(),
        security_events=[],
    )
    for name, value in overrides.items():
        setattr(turn, name, value)
    return turn


def shadow_module():
    """The shadow module, imported fresh so each test starts with no built Shadow."""
    module = importlib.import_module(SHADOW_MODULE)
    return importlib.reload(module)


def install_shadow(monkeypatch: pytest.MonkeyPatch, shadow: Any) -> None:
    """Make every shadow call go to ``shadow`` (a fake, or None to switch the shadow off)."""
    monkeypatch.setattr(shadow_module(), "get_shadow", lambda: shadow)


def shadow_lines(caplog: pytest.LogCaptureFixture, deadline_s: float = 10.0) -> list[dict]:
    """Wait for the shadow records a background submit writes, and return them as dicts."""
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        rows = [json.loads(r.getMessage()) for r in caplog.records if r.name == SHADOW_LOGGER]
        if rows:
            return rows
        time.sleep(0.05)
    pytest.fail("no guard_plane.shadow line was written")


class EngineStub:
    """A loopback Guard Plane stand-in answering every POST with one fixed reply."""

    def __init__(self, status: int = 200, body: bytes = b"", delay_s: float = 0.0) -> None:
        self.status = status
        self.body = body
        self.delay_s = delay_s
        self.requests: list[dict] = []
        self._server: http.server.ThreadingHTTPServer | None = None

    def __enter__(self) -> str:
        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                stub.requests.append({"path": self.path, "body": raw})
                time.sleep(stub.delay_s)
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(stub.body)))
                self.end_headers()
                self.wfile.write(stub.body)

            def log_message(self, *args: Any) -> None:
                return None

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __exit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.shutdown()
        self._server.server_close()
