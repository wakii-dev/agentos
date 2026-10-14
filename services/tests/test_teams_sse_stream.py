"""Tests for GET /v1/teams/{session_id}/stream — EventSourceResponse upgrade.

Verifies:
1. The endpoint returns 200 with Content-Type text/event-stream.
2. A Last-Event-ID header is accepted without error.
3. A malformed Last-Event-ID is ignored gracefully (still 200).
4. A missing or unknown session returns 404 (tenant gate honoured).
5. app.py imports cleanly after the sse_drain extraction (no import cycle).
6. The stream actually DELIVERS a ``draft_updated`` frame published over sse_bus.

Why a real uvicorn server (not TestClient.get/stream)
-----------------------------------------------------
``/v1/teams/{sid}/stream`` returns an *infinite* ``EventSourceResponse`` (it
tails the sse_bus topic + heartbeats forever until the client disconnects).
Starlette's ``TestClient`` runs the ASGI app to completion and buffers the
ENTIRE body before returning — so BOTH ``client.get(url)`` AND
``client.stream("GET", url)`` DEADLOCK on this endpoint (the generator never
returns; verified: a TestClient call hangs until killed).

The repo's established SSE test convention (see ``test_sse_streams.py``)
spins up a REAL ``uvicorn`` server on a loopback port in a daemon thread and
connects with ``httpx.AsyncClient`` bounded by ``asyncio.timeout`` — the only
pattern that can read just the headers (and first frame) of an infinite SSE
response, then close the socket so the server generator exits. Each streaming
test below opens the stream, asserts on headers / the first frame inside a
short deadline, then exits the ``with`` block which closes the connection.
"""
from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient


# ── Live-server helpers (mirrors test_sse_streams.py) ────────────────────────


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _UvicornThread(threading.Thread):
    """Run uvicorn in a daemon thread so streaming tests hit a real socket."""

    def __init__(self, app, host: str, port: int) -> None:
        super().__init__(daemon=True, name=f"uvicorn-teams-sse-{port}")
        config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level="warning",
            loop="asyncio",
            lifespan="off",  # FastAPI startup events not needed for SSE tests
            access_log=False,
        )
        self.server = uvicorn.Server(config)
        # Prevent uvicorn from hijacking signal handlers when not in main thread.
        self.server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    def run(self) -> None:  # pragma: no cover — runs in background thread
        self.server.run()

    def stop(self) -> None:
        self.server.should_exit = True


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))
    monkeypatch.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
    monkeypatch.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)


def _reset_all():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store
    from services.api.sse_bus import sse_bus

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    sse_bus._reset_for_tests()
    # sse-starlette caches a module-level ``AppStatus.should_exit_event`` bound
    # to whatever event loop FIRST ran an EventSourceResponse. Each streaming
    # test below spins up a fresh uvicorn loop via ``asyncio.run``; without this
    # reset the second test would ``await`` an Event bound to a dead loop and
    # raise "bound to a different event loop". Resetting to ``None`` makes
    # sse-starlette recreate the Event on the current loop (documented pattern).
    try:
        from sse_starlette.sse import AppStatus

        AppStatus.should_exit_event = None
        AppStatus.should_exit = False
    except Exception:  # pragma: no cover — sse_starlette always present here
        pass


@pytest.fixture
def app_mod():
    _reset_all()
    import services.api.app as _app_mod
    yield _app_mod
    _reset_all()


@pytest.fixture
def client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


@pytest.fixture
def live_server(app_mod):
    """Spin up uvicorn on a free loopback port for one test.

    Function-scoped so each test gets a clean app/bus state (the autouse
    ``_env`` + ``_reset_all`` already isolate session/bus state per test).
    """
    port = _free_port()
    thread = _UvicornThread(app_mod.app, host="127.0.0.1", port=port)
    thread.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                break
        except OSError:
            time.sleep(0.05)
    else:  # pragma: no cover — server failed to start
        thread.stop()
        raise RuntimeError(f"uvicorn test server did not start on port {port}")
    yield f"http://127.0.0.1:{port}"
    thread.stop()
    thread.join(timeout=5.0)


@pytest.fixture
def auth_token(client):
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture
def auth_headers(auth_token):
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.fixture
def session_id(auth_token):
    """Create a team session directly via the in-memory store."""
    from services.api._teams_session import get_store

    store = get_store()
    return store.create_session("fptshop", owner="finance.lead", name="SSE Test Team")


@asynccontextmanager
async def _async_client(base_url: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as c:
        yield c


async def _open_stream_headers(
    base_url: str, path: str, headers: dict[str, str]
) -> httpx.Response:
    """Open the SSE stream, return the Response after headers are read, close it.

    Bounded so an infinite stream can never hang the test: we read at most the
    first chunk inside a short deadline, then exit (closing the socket).
    """
    async with _async_client(base_url) as c:
        async with c.stream("GET", path, headers=headers) as resp:
            # Touch the body briefly so any header-time error surfaces, but never
            # drain the infinite stream — a 0.5s budget is plenty for headers.
            try:
                async with asyncio.timeout(0.5):
                    async for _ in resp.aiter_bytes():
                        break
            except asyncio.TimeoutError:
                pass
            return resp


class TestTeamsSSEStream:
    def test_stream_returns_event_stream_content_type(self, live_server, auth_headers, session_id):
        """GET /stream with a valid session → 200 + text/event-stream."""
        resp = asyncio.run(
            _open_stream_headers(live_server, f"/v1/teams/{session_id}/stream", auth_headers)
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

    def test_stream_accepts_last_event_id_header(self, live_server, auth_headers, session_id):
        """GET /stream with Last-Event-ID header → 200, no 400/422."""
        resp = asyncio.run(
            _open_stream_headers(
                live_server,
                f"/v1/teams/{session_id}/stream",
                {**auth_headers, "Last-Event-ID": "42"},
            )
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

    def test_stream_accepts_malformed_last_event_id(self, live_server, auth_headers, session_id):
        """A non-integer Last-Event-ID must not crash (graceful ignore → last_id=None)."""
        resp = asyncio.run(
            _open_stream_headers(
                live_server,
                f"/v1/teams/{session_id}/stream",
                {**auth_headers, "Last-Event-ID": "not-a-number"},
            )
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

    def test_stream_unknown_session_returns_404(self, client, auth_headers):
        """Unknown session_id → 404 (tenant gate enforced before subscribing).

        404 is a finite response, so the buffering TestClient returns promptly.
        """
        resp = client.get(
            "/v1/teams/nonexistent-session/stream",
            headers=auth_headers,
            timeout=2,
        )
        assert resp.status_code == 404

    def test_stream_delivers_draft_updated_frame(self, live_server, auth_headers, session_id):
        """End-to-end over a real socket: a ``draft_updated`` published on the
        session topic is delivered as an SSE frame carrying ``draft_updated``.

        Subscribe-then-publish: open the stream, wait for the SSE handshake to
        register a bus subscriber, publish, then read the first JSON ``data:``
        block within a short deadline and assert its ``event`` field.
        """
        from services.api.sse_bus import sse_bus
        from services.api._teams_session import SSE_TOPIC_PREFIX

        topic = f"{SSE_TOPIC_PREFIX}{session_id}"
        path = f"/v1/teams/{session_id}/stream"
        expected = {"fields": ["analysis"], "version": 7}

        async def _drive() -> dict:
            async with _async_client(live_server) as c:
                async with c.stream("GET", path, headers=auth_headers) as resp:
                    assert resp.status_code == 200
                    # Wait until the server-side subscriber is registered on the
                    # bus before publishing (avoids a publish-before-subscribe race).
                    deadline = time.monotonic() + 3.0
                    while not sse_bus._subscribers.get(topic):
                        if time.monotonic() > deadline:  # pragma: no cover
                            raise AssertionError("stream did not register a bus subscriber")
                        await asyncio.sleep(0.02)
                    sse_bus.publish_sync(topic, "draft_updated", dict(expected))

                    buf = bytearray()
                    async with asyncio.timeout(3.0):
                        async for chunk in resp.aiter_bytes():
                            buf.extend(chunk)
                            for env in _parse_sse_events(bytes(buf)):
                                if env.get("event") == "draft_updated":
                                    return env
                raise AssertionError("no draft_updated frame received")  # pragma: no cover

        envelope = asyncio.run(_drive())
        assert envelope["event"] == "draft_updated"
        assert envelope["data"] == expected

    def test_stream_replays_missed_events_after_reconnect(self, live_server, auth_headers, session_id):
        """W2 verification: kill the connection mid-stream → a reconnect with
        ``Last-Event-ID`` replays the missed events (none lost).

        Publish three events BEFORE subscribing (they land in the bus replay
        ring), then connect with ``Last-Event-ID: 1`` — events 2 and 3 must be
        delivered; event 1 must NOT repeat. Mirrors ``test_last_event_id_replay``
        in ``test_sse_streams.py`` for the teams session topic.
        """
        from services.api.sse_bus import sse_bus
        from services.api._teams_session import SSE_TOPIC_PREFIX

        topic = f"{SSE_TOPIC_PREFIX}{session_id}"
        for i in (1, 2, 3):
            sse_bus.publish_sync(topic, "draft_updated", {"fields": ["analysis"], "version": i})

        path = f"/v1/teams/{session_id}/stream"

        async def _drive() -> list[dict]:
            got: list[dict] = []
            async with _async_client(live_server) as c:
                async with c.stream(
                    "GET", path, headers={**auth_headers, "Last-Event-ID": "1"}
                ) as resp:
                    assert resp.status_code == 200
                    buf = bytearray()
                    async with asyncio.timeout(3.0):
                        async for chunk in resp.aiter_bytes():
                            buf.extend(chunk)
                            got = [
                                env for env in _parse_sse_events(bytes(buf))
                                if env.get("event") == "draft_updated"
                            ]
                            if len(got) >= 2:
                                return got
            return got  # pragma: no cover — deadline hit before both frames

        envelopes = asyncio.run(_drive())
        versions = [env["data"]["version"] for env in envelopes]
        assert versions == [2, 3], f"expected replay of events 2+3 only, got {versions}"

    def test_no_import_cycle(self):
        """Importing app.py must succeed after sse_drain extraction."""
        import services.api.app as app_mod  # should not raise

        assert hasattr(app_mod, "app")
        assert len(app_mod.app.routes) > 0

    def test_sse_drain_re_exports_event_source_response(self):
        """sse_drain re-exports EventSourceResponse for downstream consumers."""
        from services.api.sse_drain import EventSourceResponse, drain_subscription

        assert callable(drain_subscription)
        assert EventSourceResponse is not None


def _parse_sse_events(raw: bytes) -> list[dict]:
    """Parse a raw SSE byte stream into decoded JSON envelopes.

    Only ``data:`` blocks with JSON payloads are returned — heartbeat ``:``
    comment lines and dangling fields are dropped. Mirrors the parser in
    ``test_sse_streams.py`` (sse-starlette emits CRLF separators).
    """
    events: list[dict] = []
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith(":") or not line.startswith("data:"):
                continue
            data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        try:
            events.append(json.loads("\n".join(data_lines)))
        except json.JSONDecodeError:
            continue
    return events
