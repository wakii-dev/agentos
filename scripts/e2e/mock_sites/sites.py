"""sites.py — two simulated web systems a recorded step downloads from (lane only).

Spec ``docs/specs/teach-recorded-workflow-e2e.html`` §Verification: "cổng có N tài khoản,
trang đăng nhập + captcha stub (mã cố định trong fixture), trang hiện tài khoản đang đăng
nhập, form từ–đến ngày, nút tải file theo tài khoản + khoảng ngày; hệ thống báo cáo: đăng
nhập một lần, tải báo cáo csv". Generic on purpose (rules §3.2): the *shape* is "a portal
with one account per row of a list" and "a report site signed in once"; which files they
hand over is fixture data (e-invoice branches, or warehouse stock exports).

Both sites run on 127.0.0.1 next to the lane's Chromium (as ``device_browser_e2e.sh``
does); the browser maps ``portal.mock.test`` / ``report.mock.test`` there, so origins look
like real systems and each keeps its own cookies.

What the lane asserts through the debug routes (never through the product):

* ``GET /__debug/jars`` — every cookie jar (= browser profile) that ever talked to the site:
  its own ``jar`` id (a cookie the site sets on first contact), the accounts it signed in
  with, the account its session holds now, and every file it downloaded (account + range).
  Separate isolated profiles ⇒ separate jars; a jar never sees another jar's session.
* ``POST /__control/expire`` ``{"account": "<code>"}`` (or ``{}`` = all) — sessions lapse,
  exactly like a portal timing out overnight.
* ``POST /__control/break`` ``{"on": true|false}`` — the download control changes its id
  (a site redesign): a replay of the old recording must fail AT that step.
* ``POST /__control/reset`` — forget everything (start of a lane).

Passwords and captcha codes come from the fixture and are typed by the lane acting as the
PERSON in the right profile; the site never echoes them back. Stdlib only.
"""
from __future__ import annotations

import html
import json
import secrets
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

JAR_COOKIE = "mock_jar"
_MAX_FORM = 16 * 1024
_CONTENT_TYPES = {".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                  ".csv": "text/csv"}


@dataclass
class Account:
    """One sign-in of a site: the code shown on the page once signed in, and the file it
    may download. ``password`` / ``captcha`` are typed by the person, never stored here
    beyond the comparison."""

    code: str
    password: str
    file: Path


@dataclass
class SiteState:
    name: str
    title: str
    captcha: str
    accounts: dict[str, Account]
    #: Page the download form lives on, and the download route.
    work_path: str
    export_path: str
    sessions: dict[str, str] = field(default_factory=dict)        # sid → account code
    jars: dict[str, dict] = field(default_factory=dict)
    broken: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def jar(self, jar_id: str) -> dict:
        return self.jars.setdefault(jar_id, {"jar": jar_id, "signed_in_as": [],
                                             "downloads": [], "login_pages": 0})

    def debug(self) -> dict:
        with self.lock:
            out = []
            for jar_id, data in self.jars.items():
                current = sorted({acc for sid, acc in self.sessions.items()
                                  if sid.startswith(jar_id + ".")})
                out.append({**json.loads(json.dumps(data)), "current": current})
            return {"site": self.name, "broken": self.broken, "jars": out}


def _cookies(header: str | None) -> dict[str, str]:
    jar: dict[str, str] = {}
    for part in (header or "").split(";"):
        if "=" in part:
            key, value = part.strip().split("=", 1)
            jar[key] = value
    return jar


def _page(title: str, body: str) -> bytes:
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f"<title>{html.escape(title)}</title></head><body>{body}</body></html>").encode()


def _login_form(state: SiteState, error: str = "") -> bytes:
    # The captcha "image" is a fixed code from the fixture (a stub): the person reads it and
    # types it, the replay never does (sign-in happens before `__login_phase_end`).
    notice = f'<p role="alert" id="login-error">{html.escape(error)}</p>' if error else ""
    return _page(f"{state.title} — Đăng nhập", f"""
<h1>Đăng nhập {html.escape(state.title)}</h1>{notice}
<form method="POST" action="/login">
  <label for="username">Tài khoản</label><input id="username" name="username">
  <label for="password">Mật khẩu</label><input id="password" name="password" type="password">
  <p>Mã xác nhận: <span id="captcha-code">{html.escape(state.captcha)}</span></p>
  <label for="captcha">Nhập mã xác nhận</label><input id="captcha" name="captcha">
  <button id="login-submit" type="submit">Đăng nhập</button>
</form>""")


def _work_page(state: SiteState, account: str, query: dict[str, str]) -> bytes:
    start, end = query.get("from", ""), query.get("to", "")
    link = ""
    if start and end:
        target = (f"{state.export_path}?" + urllib.parse.urlencode({"from": start, "to": end}))
        ident = "export-file-v2" if state.broken else "download-file"
        link = (f'<p><a id="{ident}" href="{html.escape(target)}" download>'
                f"Tải file ({html.escape(start)} – {html.escape(end)})</a></p>")
    return _page(state.title, f"""
<header><span id="help-tip" title="Trợ giúp">?</span>
<div>Tài khoản đang đăng nhập: <strong id="current-account">{html.escape(account)}</strong></div>
<a id="logout" href="/logout">Đăng xuất</a></header>
<form method="GET" action="{html.escape(state.work_path)}">
  <label for="date-from">Từ ngày</label><input id="date-from" name="from" value="{html.escape(start)}">
  <label for="date-to">Đến ngày</label><input id="date-to" name="to" value="{html.escape(end)}">
  <button id="search" type="submit">Tìm kiếm</button>
</form>{link}
<div id="banner">Thông báo <button id="close-banner" type="button">Đóng</button></div>""")


def make_handler(state: SiteState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"mock-{state.name}/1"

        def log_message(self, fmt: str, *args: Any) -> None:  # form bodies carry passwords
            return

        # ── plumbing ────────────────────────────────────────────────────────
        def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8",
                  extra: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            if self._new_jar:
                self.send_header("Set-Cookie", f"{JAR_COOKIE}={self._jar}; Path=/; HttpOnly")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, body: dict) -> None:
            self._send(code, json.dumps(body, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")

        def _begin(self) -> tuple[urllib.parse.SplitResult, dict[str, str]]:
            url = urllib.parse.urlsplit(self.path)
            cookies = _cookies(self.headers.get("Cookie"))
            self._new_jar = JAR_COOKIE not in cookies
            self._jar = cookies.get(JAR_COOKIE) or f"jar{secrets.token_hex(6)}"
            self._sid_cookie = f"{state.name}_sid"
            sid = cookies.get(self._sid_cookie, "")
            if sid and "." in sid:
                # The session names the jar it was opened in: a jar cookie re-set by a
                # concurrent first request (favicon, prefetch) must not orphan it.
                self._jar = sid.split(".", 1)[0]
            with state.lock:
                state.jar(self._jar)
                self._account = state.sessions.get(sid)
            return url, dict(urllib.parse.parse_qsl(url.query))

        def _body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(min(max(length, 0), _MAX_FORM))

        # ── routes ──────────────────────────────────────────────────────────
        def do_GET(self) -> None:  # noqa: N802 — http.server API
            if self.path.startswith("/favicon"):
                self._new_jar = False             # never mint a jar for a favicon
                return self._send(404, b"", "text/plain")
            url, query = self._begin()
            if url.path == "/__debug/jars":
                return self._json(200, state.debug())
            if url.path == "/healthz":
                return self._json(200, {"status": "ok"})
            if url.path == "/logout":
                with state.lock:
                    for sid in [s for s in state.sessions if s.startswith(self._jar + ".")]:
                        state.sessions.pop(sid)
                return self._send(302, b"", extra={"Location": "/login"})
            if url.path in ("/", "/login") or self._account is None:
                with state.lock:
                    state.jar(self._jar)["login_pages"] += 1
                return self._send(200, _login_form(state))
            if url.path == state.work_path:
                return self._send(200, _work_page(state, self._account, query))
            if url.path == state.export_path:
                start, end = query.get("from", ""), query.get("to", "")
                if not start or not end:
                    return self._send(400, b"from/to required", "text/plain")
                account = state.accounts[self._account]
                with state.lock:
                    state.jar(self._jar)["downloads"].append(
                        {"account": self._account, "from": start, "to": end})
                suffix = account.file.suffix
                name = f"{state.name}-{self._account}-{start}-{end}{suffix}".replace("/", "")
                return self._send(200, account.file.read_bytes(),
                                  _CONTENT_TYPES.get(suffix, "application/octet-stream"),
                                  {"Content-Disposition": f'attachment; filename="{name}"'})
            return self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802 — http.server API
            url, _query = self._begin()
            raw = self._body()
            if url.path.startswith("/__control/"):
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._json(400, {"error": "bad_json"})
                return self._json(200, control(state, url.path.rsplit("/", 1)[-1], body))
            if url.path != "/login":
                return self._send(404, b"not found", "text/plain")
            form = dict(urllib.parse.parse_qsl(raw.decode("utf-8", "replace")))
            account = state.accounts.get(form.get("username", ""))
            if account is None or not secrets.compare_digest(
                    form.get("password", ""), account.password) \
                    or not secrets.compare_digest(form.get("captcha", ""), state.captcha):
                return self._send(200, _login_form(state, "Sai tài khoản, mật khẩu hoặc mã."))
            sid = f"{self._jar}.{secrets.token_hex(8)}"
            with state.lock:
                for old in [s for s in state.sessions if s.startswith(self._jar + ".")]:
                    state.sessions.pop(old)          # one session per jar, like a real site
                state.sessions[sid] = account.code
                state.jar(self._jar)["signed_in_as"].append(account.code)
            return self._send(302, b"", extra={
                "Location": state.work_path,
                "Set-Cookie": f"{self._sid_cookie}={sid}; Path=/; HttpOnly"})

    return Handler


def control(state: SiteState, action: str, body: dict) -> dict:
    with state.lock:
        if action == "expire":
            account = body.get("account")
            gone = [s for s, acc in state.sessions.items() if account in (None, acc)]
            for sid in gone:
                state.sessions.pop(sid)
            return {"expired": len(gone)}
        if action == "break":
            state.broken = bool(body.get("on"))
            return {"broken": state.broken}
        if action == "reset":
            state.sessions.clear()
            state.jars.clear()
            state.broken = False
            return {"reset": True}
    return {"error": f"unknown control {action!r}"}


class Sites:
    """Both sites, started on loopback in daemon threads; ``stop()`` closes them."""

    def __init__(self, portal: SiteState, report: SiteState, *, portal_port: int,
                 report_port: int) -> None:
        self.portal, self.report = portal, report
        self._servers = [ThreadingHTTPServer(("127.0.0.1", portal_port), make_handler(portal)),
                         ThreadingHTTPServer(("127.0.0.1", report_port), make_handler(report))]
        self.ports = {"portal": portal_port, "report": report_port}
        for server in self._servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()


def build(variant: dict, root: Path, *, portal_port: int, report_port: int) -> Sites:
    """Start both sites from a variant of ``sites_config.json`` (see that file)."""
    portal = variant["portal"]
    report = variant["report"]
    return Sites(
        SiteState(name="portal", title=portal["title"], captcha=portal["captcha"],
                  accounts={a["code"]: Account(a["code"], a["password"], root / a["file"])
                            for a in portal["accounts"]},
                  work_path="/documents", export_path="/export"),
        SiteState(name="report", title=report["title"], captcha=report["captcha"],
                  accounts={report["account"]["code"]: Account(
                      report["account"]["code"], report["account"]["password"],
                      root / report["account"]["file"])},
                  work_path="/report", export_path="/export"),
        portal_port=portal_port, report_port=report_port)
