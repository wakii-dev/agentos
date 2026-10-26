"""posts.py — a simulated public "posts" site a page-reader lane reads (lane only).

Spec ``docs/specs/cowork-sheet-row-enrich.html`` Stage 3 (SR-2/SR-3). Generic on purpose
(rules §3.2): the shape is "a public page per item, its numbers in a
``<script type="application/json">`` block, the item's id in ``og:url``" — exactly what the
SYNTHETIC page-reader profile ``services/runtime/page_readers/profiles/sample-post.json``
reads (host ``posts.example.test``, ``/p/<id>``, anchor ``item.id`` + ``stats``). Which
numbers each page carries is fixture data handed in by the lane.

HTTPS on loopback with a throw-away self-signed certificate (generated here, never written
outside a temp dir): the plan's origin is ``https://posts.example.test`` (the reader
profile's host on the default port), so the lane's Chromium maps ``<host>:443`` to this
server's port (``--host-resolver-rules``) and trusts the certificate for this lane only.

Every page also carries a sign-in dialog with a VISIBLE password field — like a public page
asking a logged-out visitor to sign in. A capture-only replay must save the page anyway
(H1); any other replay would stop there (``login.ts``).

Pages (``kind`` of :class:`Item`):

* ``ok`` — ``{"item": {"id"}, "stats": {"likes", "replies": {"total"}}}`` (+ a decoy item
  before it, so a reader not bound to the id would read the wrong numbers);
* ``label`` — replies only as a rounded label (``"1,2K"`` ⇒ approx);
* ``hidden`` — replies hidden by the page owner (``stats.replies_hidden`` ⇒ unverifiable);
* ``nodata`` — the page renders, but carries no JSON block at all (⇒ ``page_no_data``);
* ``checkpoint`` — a "security check" interstitial instead of the post (no JSON block, no
  ``og:url``), like a site that starts blocking a visitor (SR-4: the run's breaker).

:meth:`PostsSite.set_kind` switches pages between kinds while the site runs (SR-4 breaks
three pages, then "heals" them before the retry).

``requests`` records every request (``Host`` header + path, in order) for the lane's
"never navigated" assertions. Stdlib + ``cryptography`` (already a lane dependency).
"""
from __future__ import annotations

import dataclasses
import datetime
import html
import json
import shutil
import ssl
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HOST = "posts.example.test"


@dataclass(frozen=True)
class Item:
    item_id: int
    likes: int = 0
    replies: int = 0
    kind: str = "ok"            # ok | label | hidden | nodata | checkpoint
    label: str = ""             # the rounded replies label of a ``label`` page


def _stats(item: Item) -> dict[str, Any]:
    if item.kind == "label":
        return {"likes": item.likes, "replies_label": item.label}
    if item.kind == "hidden":
        return {"likes": item.likes, "replies_hidden": True}
    return {"likes": item.likes, "replies": {"total": item.replies}}


def page_html(item: Item, host: str = HOST) -> bytes:
    """One item's public page (see the module doc)."""
    if item.kind == "checkpoint":
        return ('<!doctype html><html lang="vi"><head><meta charset="utf-8">'
                "<title>Kiểm tra bảo mật</title></head><body>"
                '<div role="dialog" id="checkpoint"><h1>Kiểm tra bảo mật</h1>'
                "<p>Chúng tôi cần xác nhận anh chị không phải máy trước khi tiếp tục.</p>"
                '<label for="pw">Mật khẩu</label><input id="pw" type="password"></div>'
                "</body></html>").encode()
    data = ""
    if item.kind != "nodata":
        blocks = [{"item": {"id": item.item_id + 100000}, "stats": {"likes": 1, "replies": {
            "total": 1}}}, {"item": {"id": item.item_id}, "stats": _stats(item)}]
        data = f'<script type="application/json">{json.dumps(blocks)}</script>'
    url = f"https://{host}/p/{item.item_id}"
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f'<meta property="og:url" content="{html.escape(url)}">'
            f"<title>Bài {item.item_id}</title></head><body>"
            f"<h1>Bài {item.item_id}</h1>"
            f'<div role="dialog" id="signin"><p>Đăng nhập để xem thêm</p>'
            f'<label for="pw">Mật khẩu</label><input id="pw" type="password"></div>'
            f"{data}</body></html>").encode()


def _self_signed(directory: Path, hosts: list[str]) -> tuple[Path, Path]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hosts[0])])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(h) for h in hosts]),
                           critical=False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = directory / "cert.pem", directory / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    key_path.chmod(0o600)
    return cert_path, key_path


@dataclass
class PostsSite:
    """The site, on ``127.0.0.1:<port>`` in a daemon thread; ``stop()`` closes it."""

    port: int
    items: dict[int, Item] = field(default_factory=dict)
    hosts: tuple[str, ...] = (HOST,)
    requests: list[dict[str, str]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self) -> "PostsSite":
        self._dir = Path(tempfile.mkdtemp(prefix="e2e-posts-tls-"))
        cert, key = _self_signed(self._dir, list(self.hosts))
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), _handler(self))
        self._server.socket = tls.wrap_socket(self._server.socket, server_side=True)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        shutil.rmtree(self._dir, ignore_errors=True)

    def set_kind(self, item_ids: list[int], kind: str) -> None:
        """Serve these items' pages as ``kind`` from now on (numbers kept)."""
        with self.lock:
            for item_id in item_ids:
                self.items[item_id] = dataclasses.replace(self.items[item_id], kind=kind)

    def host_rules(self) -> str:
        """Chromium ``--host-resolver-rules`` sending every site host's :443 here."""
        return ", ".join(f"MAP {h}:443 127.0.0.1:{self.port}" for h in self.hosts)

    def seen(self, *, host: str | None = None, path_prefix: str = "/p/") -> list[dict]:
        with self.lock:
            return [r for r in self.requests if r["path"].startswith(path_prefix)
                    and (host is None or r["host"] == host)]


def _handler(site: PostsSite) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "mock-posts/1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 — http.server API
            host = (self.headers.get("Host") or "").split(":", 1)[0].lower()
            path = self.path.split("?", 1)[0]
            with site.lock:
                site.requests.append({"host": host, "path": path})
            if path == "/healthz":
                return self._send(200, b'{"status":"ok"}', "application/json")
            if path.startswith("/p/") and path[3:].isdigit():
                item = site.items.get(int(path[3:]))
                if item is not None:
                    return self._send(200, page_html(item, host or HOST))
            return self._send(404, b"not found", "text/plain")

    return Handler
