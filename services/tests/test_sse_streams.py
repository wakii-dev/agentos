"""SSE endpoint tests — Wave 2 Stream B (RBAC + SSE gap closure plan §2.3, §3).

Covers the 3 ``text/event-stream`` endpoints added in ``services/api/app.py``:

* ``GET /api/runs/{run_id}/events`` — run-scoped, ``Last-Event-ID`` replay
* ``GET /api/approvals/stream``    — global approvals fan-out
* ``GET /api/runs/stream``         — global runs fan-out

Test surface:

* Auth — 401 without bearer, 403 with wrong role, 200 with correct role.
* Wire format — every data line is JSON matching the ADR-0005 envelope shape.
* Pub-sub — events published via ``sse_bus.publish`` reach subscribers.
* ``Last-Event-ID`` replay on the run-scoped endpoint.
* Heartbeat — invisible SSE comment lines (``:``) are emitted while the
  stream is open. The fixture overrides ``_SSE_HEARTBEAT_SECONDS`` so the
  test does not wait 25s.

Streaming test pattern
----------------------
``httpx.AsyncClient`` against ``ASGITransport`` does NOT reliably stream
chunks from a long-lived ``sse-starlette`` ``EventSourceResponse`` — the
anyio memory-stream backing the response holds bytes until the generator
returns, which never happens for an SSE endpoint. Tests therefore spin up
a REAL ``uvicorn.Server`` on a free localhost port in a daemon thread and
connect via ``httpx.AsyncClient`` over the loopback. This exercises the
exact response path (headers, ping, chunking) that production browsers use.

The server fixture is module-scoped so all streaming tests share one
uvicorn process; the autouse ``_reset_bus`` fixture clears subscriber and
replay state between tests so they remain isolated.
"""
from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from typing import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token
from services.api.sse_bus import (
    TOPIC_APPROVALS_GLOBAL,
    TOPIC_RUNS_GLOBAL,
    sse_bus,
    topic_run_events,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _UvicornThread(threading.Thread):
    """Run uvicorn in a daemon thread so streaming tests hit a real socket."""

    def __init__(self, app, host: str, port: int) -> None:
        super().__init__(daemon=True, name=f"uvicorn-test-{port}")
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


@pytest.fixture(scope="module")
def live_server() -> "tuple[str, _UvicornThread]":
    """Spin up uvicorn on a free loopback port for the test module.

    Yields ``(base_url, thread)``. The thread is torn down at module end.
    """
    port = _free_port()
    thread = _UvicornThread(app, host="127.0.0.1", port=port)
    thread.start()
    # Wait for the port to accept connections (cap ~3s).
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                break
        except OSError:
            time.sleep(0.05)
    else:  # pragma: no cover — server failed to start
        thread.stop()
        raise RuntimeError(f"uvicorn test server did not start on port {port}")
    yield f"http://127.0.0.1:{port}", thread
    thread.stop()
    thread.join(timeout=3.0)


@asynccontextmanager
async def _async_client(base_url: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        yield client


async def _collect_chunks(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    until_bytes: int = 0,
    deadline_s: float = 3.0,
) -> bytes:
    """Stream a request until ``until_bytes`` is reached or ``deadline_s`` expires."""
    buf = bytearray()
    async with client.stream(method, url, headers=headers or {}) as response:
        assert response.status_code == 200, (
            f"expected 200, got {response.status_code} body={await response.aread()!r}"
        )
        try:
            async with asyncio.timeout(deadline_s):
                async for chunk in response.aiter_bytes():
                    buf.extend(chunk)
                    if until_bytes and len(buf) >= until_bytes:
                        break
        except asyncio.TimeoutError:
            pass
    return bytes(buf)


def _parse_sse_events(raw: bytes) -> list[dict]:
    """Parse a raw SSE byte stream into a list of decoded JSON envelopes.

    Only ``data:`` blocks with JSON payloads are returned — heartbeat
    ``:`` comments and dangling fields are dropped.
    """
    events: list[dict] = []
    text = raw.decode("utf-8", errors="replace")
    # sse-starlette uses CRLF line separators by default; normalise to LF
    # before splitting on the blank-line block delimiter.
    text = text.replace("\r\n", "\n")
    blocks = text.split("\n\n")
    for block in blocks:
        if not block.strip():
            continue
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        payload = "\n".join(data_lines)
        try:
            events.append(json.loads(payload))
        except json.JSONDecodeError:
            continue
    return events


def _heartbeat_count(raw: bytes) -> int:
    """Count invisible SSE comment lines (``:`` prefix) — these are heartbeats."""
    count = 0
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    for line in text.splitlines():
        if line.startswith(":"):
            count += 1
    return count


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_bus():
    sse_bus._reset_for_tests()
    yield
    sse_bus._reset_for_tests()


@pytest.fixture
def fast_heartbeat(monkeypatch):
    """Lower the heartbeat interval so tests don't wait 25s.

    ``EventSourceResponse`` reads ``ping`` once at construction time, so
    patching ``_SSE_HEARTBEAT_SECONDS`` on the module is sufficient for
    new requests opened AFTER the monkeypatch.
    """
    # P7a: SSE handlers + _SSE_HEARTBEAT_SECONDS moved to routes_streams.
    monkeypatch.setattr("services.api.routes_streams._SSE_HEARTBEAT_SECONDS", 0.2)


@pytest.fixture
def client_no_raise() -> TestClient:
    # Auth-gate failures (401/403) close the stream BEFORE any body bytes
    # flow, so the in-process TestClient is sufficient (and simpler) for them.
    return TestClient(app, raise_server_exceptions=False)


def _seed_legacy_run(run_id: str) -> None:
    """Insert a chain-less (legacy) run row so ``GET /runs/{id}/events`` passes the
    Gating-MR1 tenant gate (which 404s on an unknown run, 403s cross-tenant). A
    legacy run with no chain is visible to ALL tenants, so these
    plumbing-focused tests stay tenant-agnostic. Idempotent (runs against the
    SQLite TestStore in the pytest harness). Skips silently if the row exists."""
    from services.api.app import _store
    if _store.get_run(run_id):
        return
    with _store._conn() as c:
        # PG flip: the runs row carries workflow_id='wf'; seed that parent
        # workflows row first so runs_workflow_id_fkey is satisfied (PG enforces
        # it; the legacy SQLite TestStore did not). Dialect-safe via _store._exec
        # (placeholder converted for PG/SQLite); status='active' passes the PG
        # CHECK constraint. ON CONFLICT keeps it idempotent across seeded runs.
        _store._exec(
            c,
            "INSERT INTO workflows (id, name, status) VALUES (?,?,?) "
            "ON CONFLICT (id) DO NOTHING",
            ("wf", "wf", "published"),
        )
        _store._exec(
            c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, inputs_json, workspace, initiator, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, "wf", "1", "running", _store._now(),
             _store._json({}), "/tmp/ws", "finance.lead", ""),
        )


# ── 1. Auth gates ──────────────────────────────────────────────────────────


class TestAuthGates:
    """Every SSE endpoint must enforce bearer + role-allow set (ADR-0006)."""

    def test_run_events_401_without_token(self, client_no_raise: TestClient):
        r = client_no_raise.get("/runs/run_test/events")
        assert r.status_code == 401

    def test_runs_stream_401_without_token(self, client_no_raise: TestClient):
        r = client_no_raise.get("/runs/stream")
        assert r.status_code == 401

    def test_approvals_stream_401_without_token(self, client_no_raise: TestClient):
        r = client_no_raise.get("/approvals/stream")
        assert r.status_code == 401

    def test_approvals_stream_403_with_auditor_role(self, client_no_raise: TestClient):
        # finance.auditor has run-stream access but NOT approvals-stream access.
        r = client_no_raise.get(
            "/approvals/stream", headers=_bearer("finance.auditor")
        )
        assert r.status_code == 403

    def test_run_events_403_with_unknown_role(
        self, client_no_raise: TestClient, monkeypatch
    ):
        # Forge a JWT with no known role: the run is somebody else's (#3345).
        _seed_legacy_run("run_x")
        from services.api.auth import _decode_dev
        import jwt
        import time as _time

        from services.api.config import KEYCLOAK_AUDIENCE, JWT_DEV_SECRET

        now = int(_time.time())
        token = jwt.encode(
            {
                "iss": "agentos-dev",
                "aud": KEYCLOAK_AUDIENCE,
                "sub": "stranger",
                "preferred_username": "stranger",
                "email": "x@x",
                "name": "Stranger",
                "roles": ["some.other.role"],
                "groups": [],
                "iat": now,
                "exp": now + 3600,
            },
            JWT_DEV_SECRET,
            algorithm="HS256",
        )
        # Sanity: token decodes.
        _decode_dev(token)
        r = client_no_raise.get(
            "/runs/run_x/events",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 403


# ── 2. Envelope shape + pub-sub plumbing ──────────────────────────────────


@pytest.mark.asyncio
async def test_run_events_envelope_shape(live_server, fast_heartbeat):
    """Publish via sse_bus → subscriber receives ADR-0005 envelope."""
    base_url, _ = live_server
    run_id = "run_envelope_test"
    _seed_legacy_run(run_id)  # Gating-MR1: run must exist to pass the tenant gate

    async def _publisher():
        # Give the subscriber time to register on the bus before we publish.
        await asyncio.sleep(0.3)
        sse_bus.publish_sync(
            topic_run_events(run_id),
            "run.succeeded",
            {"status": "succeeded"},
            run_id=run_id,
        )

    async with _async_client(base_url) as client:
        pub_task = asyncio.create_task(_publisher())
        raw = await _collect_chunks(
            client,
            "GET",
            f"/runs/{run_id}/events",
            headers=_bearer("finance.lead"),
            deadline_s=2.5,
            until_bytes=200,
        )
        await pub_task

    events = _parse_sse_events(raw)
    assert events, f"no events parsed from stream; raw={raw[:400]!r}"
    env = events[0]
    # ADR-0005 envelope fields (run-scoped MUST include run_id).
    assert env["event"] == "run.succeeded"
    assert env["data"]["status"] == "succeeded"
    assert "ts" in env and env["ts"].endswith("Z")
    assert env["run_id"] == run_id


@pytest.mark.asyncio
async def test_approvals_stream_receives_published_event(live_server, fast_heartbeat):
    base_url, _ = live_server

    async def _publisher():
        await asyncio.sleep(0.3)
        sse_bus.publish_sync(
            TOPIC_APPROVALS_GLOBAL,
            "approval.created",
            {"approval_id": "appr_test", "role": "finance.approver"},
        )

    async with _async_client(base_url) as client:
        pub = asyncio.create_task(_publisher())
        raw = await _collect_chunks(
            client,
            "GET",
            "/approvals/stream",
            headers=_bearer("finance.approver"),
            deadline_s=2.5,
            until_bytes=200,
        )
        await pub

    events = _parse_sse_events(raw)
    assert events
    env = events[0]
    assert env["event"] == "approval.created"
    assert env["data"]["approval_id"] == "appr_test"
    assert "ts" in env


@pytest.mark.asyncio
async def test_runs_stream_receives_published_event(live_server, fast_heartbeat):
    base_url, _ = live_server

    async def _publisher():
        await asyncio.sleep(0.3)
        sse_bus.publish_sync(
            TOPIC_RUNS_GLOBAL,
            "run.created",
            {"run_id": "run_listtest", "workflow_id": "wf"},
            run_id="run_listtest",
        )

    async with _async_client(base_url) as client:
        pub = asyncio.create_task(_publisher())
        raw = await _collect_chunks(
            client,
            "GET",
            "/runs/stream",
            headers=_bearer("finance.lead"),
            deadline_s=2.5,
            until_bytes=200,
        )
        await pub

    events = _parse_sse_events(raw)
    assert events
    env = events[0]
    assert env["event"] == "run.created"
    assert env["run_id"] == "run_listtest"


# ── 3. Heartbeat ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_heartbeat_fires_within_deadline(live_server, fast_heartbeat):
    """sse-starlette must emit an invisible ``:`` comment within the ping window."""
    base_url, _ = live_server
    async with _async_client(base_url) as client:
        raw = await _collect_chunks(
            client,
            "GET",
            "/runs/stream",
            headers=_bearer("finance.lead"),
            deadline_s=1.5,  # 7.5x the fast 0.2s heartbeat
        )
    assert _heartbeat_count(raw) >= 1, (
        f"expected at least one heartbeat comment, raw={raw!r}"
    )


# ── 4. Last-Event-ID replay (run-scoped only) ──────────────────────────────


@pytest.mark.asyncio
async def test_last_event_id_replay(live_server, fast_heartbeat):
    """Events published BEFORE subscribe are replayed when Last-Event-ID is set.

    Sequence:
    1. Publish 3 events to ``topic_run_events(run_id)`` (queue holds them in
       the bus replay ring).
    2. Subscribe with ``Last-Event-ID: 1`` → expect events 2 + 3 only.
    """
    base_url, _ = live_server
    run_id = "run_replay_test"
    _seed_legacy_run(run_id)  # Gating-MR1: run must exist to pass the tenant gate
    topic = topic_run_events(run_id)
    # Pre-publish 3 envelopes BEFORE the stream opens.
    e1 = sse_bus.publish_sync(topic, "run.created", {"i": 1}, run_id=run_id)
    e2 = sse_bus.publish_sync(topic, "run.running", {"i": 2}, run_id=run_id)
    e3 = sse_bus.publish_sync(topic, "run.succeeded", {"i": 3}, run_id=run_id)
    assert (e1, e2, e3) == (1, 2, 3)

    async with _async_client(base_url) as client:
        raw = await _collect_chunks(
            client,
            "GET",
            f"/runs/{run_id}/events",
            headers={**_bearer("finance.lead"), "Last-Event-ID": "1"},
            deadline_s=1.5,
            until_bytes=400,
        )

    events = _parse_sse_events(raw)
    indices = [e["data"]["i"] for e in events]
    assert 1 not in indices, "event 1 must NOT replay when Last-Event-ID=1"
    assert 2 in indices and 3 in indices, (
        f"events 2 and 3 must replay; got indices={indices}"
    )


# ── 5. Audit integration — audit() publishes to bus ───────────────────────


@pytest.mark.asyncio
async def test_store_audit_publishes_to_run_topic(live_server, fast_heartbeat):
    """Calling ``Store.audit`` for a run_id must reach the run-scoped subscriber."""
    from services.api.app import _store

    base_url, _ = live_server
    run_id = "run_audit_integration"
    _seed_legacy_run(run_id)  # Gating-MR1: run must exist to pass the tenant gate

    async def _audit_publisher():
        await asyncio.sleep(0.3)
        # Direct audit() call — exercises the fan-out hook in Store.audit.
        # Run in a thread because Store.audit is synchronous and uses blocking
        # DB I/O; we don't want to stall the event loop.
        await asyncio.to_thread(
            _store.audit,
            run_id=run_id,
            event_type="run.succeeded",
            payload={"status": "succeeded"},
        )

    async with _async_client(base_url) as client:
        pub = asyncio.create_task(_audit_publisher())
        raw = await _collect_chunks(
            client,
            "GET",
            f"/runs/{run_id}/events",
            headers=_bearer("finance.lead"),
            deadline_s=2.5,
            until_bytes=200,
        )
        await pub

    events = _parse_sse_events(raw)
    succeeded = [e for e in events if e["event"] == "run.succeeded"]
    assert succeeded, f"expected run.succeeded envelope; got {events}"
    assert succeeded[0]["run_id"] == run_id
