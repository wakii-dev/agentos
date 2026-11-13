"""Tests for /sessions/{session_id}/browser WebSocket endpoint."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch, MagicMock

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token


def _token(username: str = "finance.lead") -> str:
    return make_dev_token(username)


def _ws(session_id: str, token: str) -> str:
    """Browser-WS URL authenticated the ONLY accepted way (TD-0148): a ``sess:`` ticket
    minted for the principal behind ``token`` (no login JWT in the URL)."""
    from services.api._ws_ticket import mint_ws_ticket
    from services.api.routes_sessions import _ws_authenticate

    ticket = mint_ws_ticket(_ws_authenticate(token, allowed_roles=()), scope=f"sess:{session_id}")
    return f"/sessions/{session_id}/browser?ticket={ticket}"


def _start_session(client: TestClient, token: str) -> str:
    """Helper: create a session via API, return session_id."""
    resp = client.post(
        "/sessions/start",
        json={"name": "test-ws", "source_system": "fptshop", "target_url": "https://example.com"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return resp.json()["session_id"]


def _install_playwright_mock(mock_apw):
    """Wire async_playwright so a BrowserSession.start() succeeds without a real
    browser. Returns (page, browser, pw) so a test can force a failure at a point
    that actually propagates (e.g. make chromium.launch raise — note _goto_with_retry
    SWALLOWS goto failures, so a goto side_effect would NOT surface a start error)."""
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    # Concrete dict so _is_page_blank's post-await metrics.get(...) returns real
    # values rather than auto-AsyncMock proxies (which leak unawaited coroutines).
    mock_page.evaluate = AsyncMock(return_value={
        "textLen": 1500, "descendantCount": 200, "imgCount": 4,
        "inputCount": 10, "scrollHeight": 1800,
    })
    mock_page.screencast = MagicMock()
    mock_page.screencast.start = AsyncMock()
    mock_page.screencast.stop = AsyncMock()
    mock_page.on = MagicMock()
    mock_context = AsyncMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_context.storage_state = AsyncMock(return_value={"cookies": [], "origins": []})
    mock_context.cookies = AsyncMock(return_value=[])
    mock_browser = AsyncMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)
    mock_browser.close = AsyncMock()
    mock_pw = AsyncMock()
    mock_pw.chromium.launch = AsyncMock(return_value=mock_browser)
    mock_pw.stop = AsyncMock()
    mock_apw.return_value.start = AsyncMock(return_value=mock_pw)
    return mock_page, mock_browser, mock_pw


@pytest.fixture
def client():
    return TestClient(app)


def test_ws_rejects_without_token(client):
    """No token → connection accepted then closed with 4001."""
    with client.websocket_connect("/sessions/sess_fake/browser") as ws:
        # Server accepts then immediately closes
        pass  # WebSocketDisconnect raised on next receive


def test_ws_rejects_invalid_session(client):
    """Valid token but non-existent session_id → closed with 4004."""
    token = _token()
    with client.websocket_connect(_ws("sess_nonexist", token)) as ws:
        pass


def test_ws_rejects_unauthorized_role(client):
    """User without finance.tax_lead or platform.admin → closed with 4003."""
    token = make_dev_token("finance.auditor")
    with client.websocket_connect(_ws("sess_fake", token)) as ws:
        pass


@patch("playwright.async_api.async_playwright")
def test_ws_connects_with_valid_token(mock_apw, client):
    """Valid token + existing session → WS accepted, BrowserSession launched."""
    token = _token()
    session_id = _start_session(client, token)
    _install_playwright_mock(mock_apw)

    # Connect and immediately close — just verify acceptance
    try:
        with client.websocket_connect(_ws(session_id, token)) as ws:
            # Send capture command to exercise the input path
            ws.send_text(json.dumps({"type": "capture"}))
    except Exception:
        pass  # Disconnect is expected after capture or timeout


@patch("playwright.async_api.async_playwright")
def test_ws_emits_status_handshake_during_start(mock_apw, client):
    """The endpoint relays BrowserSession.start()'s boot milestones (launching →
    navigating → ready) as {type:status} frames. Without this liveness the FE's
    first-frame timeout false-alarms 'no frames yet' on a slow cold-launch."""
    token = _token()
    session_id = _start_session(client, token)
    _install_playwright_mock(mock_apw)

    phases: list[str] = []
    with client.websocket_connect(_ws(session_id, token)) as ws:
        for _ in range(12):  # bounded; status frames arrive before any (mocked) screencast frame
            msg = ws.receive()
            if msg["type"] == "websocket.close":
                break
            text = msg.get("text")
            if not text:
                continue
            data = json.loads(text)
            if data.get("type") == "status":
                phases.append(data["phase"])
                if data["phase"] == "ready":
                    break
    assert phases == ["launching", "navigating", "ready"]


@patch("playwright.async_api.async_playwright")
def test_ws_pings_after_ready_to_bridge_first_frame_gap(mock_apw, client):
    """After start() returns ("ready"), the boot 5s heartbeat is cancelled and the
    gather keepalive only pings at 20s — longer than the FE's 15s first-frame window.
    The endpoint sends one keepalive ping at the streaming handoff so a page that
    navigated but renders its first frame slowly can't trip the false 'no frames'
    warning. Assert a ping arrives AFTER the 'ready' status (the mocked screencast
    emits no binary frame, so this ping is the only post-ready liveness signal)."""
    token = _token()
    session_id = _start_session(client, token)
    _install_playwright_mock(mock_apw)

    seen_ready = False
    ping_after_ready = False
    with client.websocket_connect(_ws(session_id, token)) as ws:
        for _ in range(12):  # bounded; the handoff ping follows 'ready' immediately
            msg = ws.receive()
            if msg["type"] == "websocket.close":
                break
            text = msg.get("text")
            if not text:
                continue
            data = json.loads(text)
            if data.get("type") == "status" and data.get("phase") == "ready":
                seen_ready = True
            elif data.get("type") == "ping" and seen_ready:
                ping_after_ready = True
                break
    assert seen_ready, "must reach the 'ready' status first"
    assert ping_after_ready, "expected a keepalive ping right after 'ready' to bridge the first-frame gap"


@patch("playwright.async_api.async_playwright")
def test_ws_closes_with_explicit_code_and_reason_on_start_failure(mock_apw, client):
    """When start() raises, the endpoint closes with an explicit non-1000 code that
    carries the real error — not a bare ws.close() (1000 + empty reason) that the FE
    mislabels as the generic 'session worker not ready' hint."""
    from starlette.websockets import WebSocketDisconnect

    token = _token()
    session_id = _start_session(client, token)
    # Make the browser launch blow up so BrowserSession.start() raises (a real
    # "worker not ready" cause — stale image / no Chromium / OOM at launch).
    _, _, mock_pw = _install_playwright_mock(mock_apw)
    mock_pw.chromium.launch = AsyncMock(side_effect=RuntimeError("boom-launch"))

    saw_error_frame = False
    close_code = None
    with client.websocket_connect(_ws(session_id, token)) as ws:
        try:
            while True:
                msg = ws.receive()
                if msg["type"] == "websocket.close":
                    close_code = msg.get("code")
                    break
                text = msg.get("text")
                if text:
                    data = json.loads(text)
                    if data.get("type") == "error" and "boom-launch" in str(data.get("message", "")):
                        saw_error_frame = True
        except WebSocketDisconnect as exc:
            close_code = exc.code

    assert saw_error_frame, "client must receive the real error message before close"
    assert close_code == 4500, f"expected explicit 4500 close, got {close_code}"


# ── TD-0148: short-lived signed ticket (mint endpoint + WS accept precedence) ──


def _first_status_or_close(client, url, max_frames=12):
    """Connect; return ('status', phase) for the first boot status frame (auth
    passed → browser start reached) or ('close', code) when the server closes first
    (auth reject). Bounded so a mocked stream that emits no binary frame can't hang."""
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(url) as ws:
        for _ in range(max_frames):
            try:
                msg = ws.receive()
            except WebSocketDisconnect as exc:
                return ("close", exc.code)
            if msg["type"] == "websocket.close":
                return ("close", msg.get("code"))
            text = msg.get("text")
            if not text:
                continue
            data = json.loads(text)
            if data.get("type") == "status":
                return ("status", data.get("phase"))
    return ("open", None)


@patch("playwright.async_api.async_playwright")
def test_browser_ticket_mint_then_ws_accepts_it(mock_apw, client):
    """POST /sessions/{id}/browser-ticket (authed via header) mints a scoped ticket;
    the /browser WS accepts ``?ticket=<valid>`` — auth passes and reaches browser
    start (a boot status frame), NOT the 4001 auth close. Also traces the minted
    ticket E2E: verify_ws_ticket at the exact scope yields the caller principal."""
    from services.api._ws_ticket import verify_ws_ticket

    token = _token()
    session_id = _start_session(client, token)
    _install_playwright_mock(mock_apw)

    resp = client.post(
        f"/sessions/{session_id}/browser-ticket",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["expires_in"] == 60
    ticket = body["ticket"]
    # Boundary trace: the minted ticket round-trips to the caller principal.
    pr = verify_ws_ticket(ticket, scope=f"sess:{session_id}")
    assert pr is not None and pr.username == "finance.lead"

    kind, val = _first_status_or_close(
        client, f"/sessions/{session_id}/browser?ticket={ticket}"
    )
    assert kind == "status", f"valid ticket must be accepted, got {(kind, val)}"


@patch("playwright.async_api.async_playwright")
def test_ws_rejects_garbage_ticket(mock_apw, client):
    """A malformed/forged ``?ticket=`` is unauthorized → close 4001 (never accepted)."""
    token = _token()
    session_id = _start_session(client, token)
    _install_playwright_mock(mock_apw)

    kind, val = _first_status_or_close(
        client, f"/sessions/{session_id}/browser?ticket=not-a-real-ticket"
    )
    assert (kind, val) == ("close", 4001), (kind, val)


def test_browser_ticket_mint_requires_auth(client):
    """The mint endpoint is authed via the bearer HEADER: no token → 401, and a role
    without sessions.manage (finance.auditor) → 403."""
    resp = client.post("/sessions/sess_any/browser-ticket")
    assert resp.status_code in (401, 403), resp.status_code

    auditor = make_dev_token("finance.auditor")
    resp = client.post(
        "/sessions/sess_any/browser-ticket",
        headers={"Authorization": f"Bearer {auditor}"},
    )
    assert resp.status_code == 403, resp.status_code


# ── TD-0148 close-out: the login token never authenticates a WebSocket ───────

def test_ws_refuses_a_valid_jwt_in_the_query_string(client):
    """A VALID login JWT as ``?token=`` is no longer a WS credential: closed 4001
    (before the fix it authenticated and reached the 4004 session lookup)."""
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/sessions/sess_nonexist/browser?token={_token()}") as ws:
            ws.receive_text()
    assert exc.value.code == 4001


def test_session_start_ws_url_carries_no_token(client):
    """``POST /sessions/start`` must not hand out a WS URL with a login token in it
    (dev auth used to append ``?token=<JWT>``)."""
    resp = client.post(
        "/sessions/start",
        json={"name": "t", "source_system": "fptshop", "target_url": "https://example.com"},
        headers={"Authorization": f"Bearer {_token()}"},
    )
    assert resp.status_code == 200, resp.text
    assert "token" not in resp.json()["browser_ws_url"]


def test_ws_resolver_is_ticket_only():
    from services.api._ws_ticket import resolve_ws_principal

    with pytest.raises(ValueError):
        resolve_ws_principal(ticket=None, scope="sess:x")
    with pytest.raises(ValueError):
        resolve_ws_principal(ticket="garbage", scope="sess:x")
