"""Local mock e-invoice portal for the deterministic record→replay→download E2E.

Stands up a tiny HTTP server (stdlib ``http.server`` in a background thread — no
new dependency, so the test collects even where the optional ``aiohttp`` test
server is absent) that imitates the *shape* of a real portal a taught browser
agent drives:

    GET  /login      → HTML login form (username/password + submit button)
    POST /login      → validates creds, Set-Cookie: session=…, 302 → /dashboard
    GET  /dashboard  → HTML dashboard with an "Export CSV" link/button
    GET  /export.csv → Content-Disposition: attachment; filename=export.csv
                       + DETERMINISTIC CSV bytes (so the test can byte-compare)

The CSV bytes are fixed (``EXPORT_CSV_BYTES``) so the E2E can assert both the
raw downloaded bytes AND the parsed DataFrame without any nondeterminism.

The server binds to 127.0.0.1 on an OS-assigned free port; the fixture yields
the base URL (e.g. ``http://127.0.0.1:54123``). No real credentials, no network
egress — everything is loopback.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

# Deterministic export payload — the single source of truth the E2E asserts
# against (both as raw bytes and as the parsed DataFrame rows).
EXPORT_CSV_BYTES: bytes = b"sku,price\nP001,100\nP002,200\n"

# Fixed test credentials. These are SYNTHETIC and local-only (loopback server);
# they are not secrets and are intentionally trivial.
PORTAL_USERNAME = "tester"
PORTAL_PASSWORD = "secret"  # noqa: S105 — synthetic local-only test credential
_SESSION_COOKIE = "session=ok-token-123"

_LOGIN_HTML = """<!doctype html>
<html><head><title>Mock Portal — Login</title></head>
<body>
  <h1>Portal Login</h1>
  <form method="POST" action="/login">
    <input id="username" name="username" type="text" aria-label="username" />
    <input id="password" name="password" type="password" aria-label="password" />
    <button id="login-btn" type="submit">Sign in</button>
  </form>
</body></html>"""

_DASHBOARD_HTML = """<!doctype html>
<html><head><title>Mock Portal — Dashboard</title></head>
<body>
  <h1 id="welcome">Dashboard</h1>
  <a id="export-link" href="/export.csv" download="export.csv">Export CSV</a>
</body></html>"""


class _PortalHandler(BaseHTTPRequestHandler):
    # Silence the default per-request stderr logging so the test output stays clean.
    def log_message(self, *_args, **_kwargs):  # noqa: D401
        return

    def _send_html(self, body: str, status: int = 200, headers: dict | None = None) -> None:
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _require_session(self) -> bool:
        return _SESSION_COOKIE in (self.headers.get("Cookie") or "")

    def do_GET(self):  # noqa: N802 — http.server API
        path = urlparse(self.path).path
        if path in ("/", "/login"):
            self._send_html(_LOGIN_HTML)
        elif path == "/dashboard":
            # Real portals redirect unauthenticated dashboard hits back to login;
            # mirror that so the recording must actually log in first.
            if not self._require_session():
                self._send_html("", status=302, headers={"Location": "/login"})
                return
            self._send_html(_DASHBOARD_HTML)
        elif path == "/export.csv":
            if not self._require_session():
                self._send_html("", status=302, headers={"Location": "/login"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header(
                "Content-Disposition", 'attachment; filename="export.csv"'
            )
            self.send_header("Content-Length", str(len(EXPORT_CSV_BYTES)))
            self.end_headers()
            self.wfile.write(EXPORT_CSV_BYTES)
        else:
            self._send_html("not found", status=404)

    def do_POST(self):  # noqa: N802 — http.server API
        path = urlparse(self.path).path
        if path != "/login":
            self._send_html("not found", status=404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        form = parse_qs(body)
        user = (form.get("username") or [""])[0]
        pw = (form.get("password") or [""])[0]
        if user == PORTAL_USERNAME and pw == PORTAL_PASSWORD:
            # Set the session cookie and redirect to the dashboard (302), exactly
            # like a form-login portal does.
            self._send_html(
                "",
                status=302,
                headers={"Set-Cookie": f"{_SESSION_COOKIE}; Path=/", "Location": "/dashboard"},
            )
        else:
            self._send_html("invalid credentials", status=401)


class MockPortal:
    """Running mock-portal handle: ``.base_url`` is the loopback root URL."""

    def __init__(self, server: ThreadingHTTPServer, thread: threading.Thread) -> None:
        self._server = server
        self._thread = thread
        host, port = server.server_address[0], server.server_address[1]
        self.base_url = f"http://{host}:{port}"

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def start_mock_portal() -> MockPortal:
    """Start the mock portal on a free loopback port and return a handle."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _PortalHandler)
    thread = threading.Thread(target=server.serve_forever, name="mock-portal", daemon=True)
    thread.start()
    return MockPortal(server, thread)


@pytest.fixture
def mock_portal():
    """Pytest fixture: yields a running :class:`MockPortal` and tears it down."""
    portal = start_mock_portal()
    try:
        yield portal
    finally:
        portal.stop()
