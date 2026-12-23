"""Multipart upload through agentos_api.py (spec kb-faq-gen-skill R-2) — no infrastructure.

A local ``http.server`` records the raw body; the script runs as a subprocess with ``HOME``
pointed at a temp dir, so the real profile dir is never read.
"""
from __future__ import annotations

import email.parser
import email.policy
import importlib.util
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
# A copy of the skill: a real .env.<profile> in the checkout's skill folder is never read.
_COPY = Path(tempfile.mkdtemp(prefix="agentos-api-skill-"))
shutil.copytree(SKILL / "scripts", _COPY / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(SKILL / "routes.json", _COPY / "routes.json")
atexit.register(shutil.rmtree, _COPY, True)
SCRIPT = _COPY / "scripts" / "agentos_api.py"
ROUTES = json.loads((SKILL / "routes.json").read_text(encoding="utf-8"))
PASSWORD = "fixture-pass-not-real"     # test fixture, never a real credential

_spec = importlib.util.spec_from_file_location("form_upload_under_test",
                                               SKILL / "scripts" / "form_upload.py")
multipart = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(multipart)


def parts_of(body: bytes, ctype: str) -> dict[str, tuple[str | None, bytes]]:
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        f"Content-Type: {ctype}\r\n\r\n".encode() + body)
    return {p.get_param("name", header="content-disposition"):
            (p.get_filename(), p.get_payload(decode=True)) for p in msg.iter_parts()}


@pytest.fixture()
def fake():
    seen: list[tuple[str, str, str, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _handle(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append((self.command, self.path, self.headers.get("Content-Type", ""), raw))
            out = {"access_token": "access-1", "expires_in": 3600} \
                if self.path == "/api/auth/login" else {"ok": True}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", seen
    server.shutdown()
    server.server_close()


def cli(tmp_path: Path, url: str, *args: str):
    prof = tmp_path / ".config" / "agentos-api"
    prof.mkdir(parents=True, mode=0o700, exist_ok=True)
    env_file = prof / "ci.env"
    env_file.write_text(f"AGENTOS_URL={url}\nAGENTOS_USERNAME=test.user\n"
                        f"AGENTOS_PASSWORD={PASSWORD}\nAGENTOS_TIER=ci\n", encoding="utf-8")
    env_file.chmod(0o600)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                          env={"HOME": str(tmp_path), "PATH": os.environ.get("PATH", "")},
                          timeout=60)


def api_calls(seen):
    return [s for s in seen if s[1] != "/api/auth/login"]


def test_encode_round_trips_fields_and_file(tmp_path):
    f = tmp_path / "import-5.xlsx"
    f.write_bytes(b"\x00binary\r\n--not-a-boundary\x01")
    body, ctype = multipart.encode([("document_id", "5"), ("note", "Chờ duyệt")], [("file", f)])
    parts = parts_of(body, ctype)
    assert parts["document_id"] == (None, b"5")
    assert parts["note"] == (None, "Chờ duyệt".encode())
    assert parts["file"] == ("import-5.xlsx", f.read_bytes())


@pytest.mark.parametrize("bad", ['na"me', "na\r\nme", "", "tên"])
def test_unsafe_field_name_is_refused(bad, tmp_path):
    with pytest.raises(multipart.MultipartError):
        multipart.encode([(bad, "x")], [])


def test_only_the_faq_import_route_takes_multipart_and_it_is_a_write():
    marked = [(r["method"], r["path"]) for r in ROUTES if r.get("multipart")]
    assert marked == [("POST", "/kb/faq/import")]
    assert all(r["write"] for r in ROUTES if r.get("multipart"))


def test_no_kb_route_can_approve_remove_cancel_or_edit_a_faq():
    kb = [(r["method"], r["path"]) for r in ROUTES if r["path"].startswith("/kb/")]
    assert [x for x in kb if x[0] != "GET"] == [("POST", "/kb/faq/import")]
    assert not any(w in p for _, p in kb for w in ("approv", "remove", "cancel", "retract"))


def test_form_on_a_route_not_marked_multipart_is_refused_before_any_request(tmp_path, fake):
    url, seen = fake
    out = cli(tmp_path, url, "POST", "/runs", "--write", "--form", "a=b")
    assert out.returncode == 2 and "multipart" in out.stderr
    assert api_calls(seen) == []


def test_multipart_upload_needs_write(tmp_path, fake):
    url, seen = fake
    (tmp_path / "x.xlsx").write_bytes(b"x")
    out = cli(tmp_path, url, "POST", "/kb/faq/import", "--file", f"file={tmp_path / 'x.xlsx'}",
              "--form", "document_id=5")
    assert out.returncode == 2 and "--write" in out.stderr
    assert seen == []


def test_file_and_data_together_are_refused(tmp_path, fake):
    url, seen = fake
    (tmp_path / "x.xlsx").write_bytes(b"x")
    (tmp_path / "b.json").write_text("{}")
    out = cli(tmp_path, url, "POST", "/kb/faq/import", "--write", "--data",
              str(tmp_path / "b.json"), "--file", f"file={tmp_path / 'x.xlsx'}")
    assert out.returncode == 2
    assert api_calls(seen) == []


def test_missing_file_is_refused(tmp_path, fake):
    url, seen = fake
    out = cli(tmp_path, url, "POST", "/kb/faq/import", "--write", "--file",
              f"file={tmp_path / 'nope.xlsx'}")
    assert out.returncode == 2 and "not a file" in out.stderr
    assert api_calls(seen) == []


def test_multipart_upload_is_sent_with_its_boundary(tmp_path, fake):
    url, seen = fake
    f = tmp_path / "import-7.xlsx"
    f.write_bytes(b"PK\x03\x04 sheet")
    out = cli(tmp_path, url, "POST", "/kb/faq/import", "--write", "--file", f"file={f}",
              "--form", "document_id=7", "--form", "dry_run=true")
    assert out.returncode == 0, out.stderr
    [(method, path, ctype, raw)] = api_calls(seen)
    assert (method, path) == ("POST", "/api/kb/faq/import")
    assert ctype.startswith("multipart/form-data; boundary=")
    parts = parts_of(raw, ctype)
    assert parts["document_id"] == (None, b"7") and parts["dry_run"] == (None, b"true")
    assert parts["file"] == ("import-7.xlsx", b"PK\x03\x04 sheet")
    assert PASSWORD not in out.stdout + out.stderr
