"""TD-0721 (upload subset): an upload is read with a bound, never whole-then-checked.

Red-when-removed:
* drop the chunk/limit logic in ``_upload_read.read_bounded`` (e.g. ``return await
  file.read()``) → ``test_oversize_stops_after_limit_plus_one_bytes`` sees the whole
  stream consumed;
* put a bare ``await file.read()`` back in any of the three routes →
  ``test_no_unbounded_upload_read_in_services_api`` names the file and function, and
  the route's 413 test reads past the patched limit;
* put a byte count back in the 413 ``detail`` → ``test_oversize_message_is_a_size_the_user_reads``
  (MR !1089) goes red.
"""
from __future__ import annotations

import ast
import asyncio
import io
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.api._upload_read import READ_CHUNK_BYTES, read_bounded, size_text
from services.api.app import app

from . import _kb_shorthand_fixtures as dictionary
from ._kb_doc_fixtures import ADMIN, hdr, scope

API_DIR = Path(__file__).resolve().parents[1] / "api"

#: (path relative to services/api, enclosing function) → why it may stay unbounded.
#: Every entry must still match a real call (a stale entry fails the guard).
ALLOWLIST: dict[tuple[str, str], str] = {
    ("routes_teams.py", "create_from_requirement"): (
        "Dạy việc requirement upload (10 MB _MAX_FILE_SIZE check right after the read); "
        "the Dạy việc area is excluded from the 2026-10-22 overnight batch — move it to "
        "read_bounded with the teach-area owner"),
}


class _CountingStream:
    """An async ``read(size)`` source that records how many bytes were handed out."""

    def __init__(self, total: int) -> None:
        self._left = total
        self.consumed = 0
        self.calls: list[int] = []

    async def read(self, size: int = -1) -> bytes:
        self.calls.append(size)
        n = self._left if size is None or size < 0 else min(size, self._left)
        self._left -= n
        self.consumed += n
        return b"x" * n


class TestReadBounded:
    def test_oversize_stops_after_limit_plus_one_bytes(self):
        limit = 3 * READ_CHUNK_BYTES + 17
        stream = _CountingStream(total=50 * READ_CHUNK_BYTES)
        with pytest.raises(HTTPException) as exc:
            asyncio.run(read_bounded(stream, limit))
        assert exc.value.status_code == 413
        assert exc.value.detail["error"] == "FILE_TOO_LARGE"
        assert stream.consumed == limit + 1, "must stop as soon as the cap is passed"
        assert all(0 < s <= READ_CHUNK_BYTES for s in stream.calls), stream.calls

    def test_exactly_at_limit_is_accepted(self):
        stream = _CountingStream(total=READ_CHUNK_BYTES + 5)
        data = asyncio.run(read_bounded(stream, READ_CHUNK_BYTES + 5))
        assert len(data) == READ_CHUNK_BYTES + 5

    def test_small_upload_unchanged(self):
        data = asyncio.run(read_bounded(_CountingStream(total=10), 64))
        assert data == b"x" * 10

    def test_negative_limit_is_a_programming_error(self):
        with pytest.raises(ValueError):
            asyncio.run(read_bounded(_CountingStream(total=1), -1))

    def test_oversize_message_is_a_size_the_user_reads(self):
        """MR !1089 (KB upload, HR feedback 1.1): the Portal shows ``detail`` verbatim,
        so it names the limit in MB — never a raw byte count."""
        with pytest.raises(HTTPException) as exc:
            asyncio.run(read_bounded(_CountingStream(total=26 * 1024 * 1024), 25 * 1024 * 1024))
        assert exc.value.detail["detail"] == "Tệp vượt giới hạn 25 MB."


@pytest.mark.parametrize("n,up,want", [
    (25 * 1024 * 1024, False, "25 MB"),
    (64 * 1024 * 1024, False, "64 MB"),
    (2 * 1024 * 1024, False, "2 MB"),
    (5 * 1024 * 1024 + 512 * 1024, False, "5,5 MB"),
    (10 * 1024 * 1024 + 1, True, "10,1 MB"),   # a file one byte over 10 MB
    (10 * 1024 * 1024 + 1, False, "10 MB"),    # the same number as a limit
    (300 * 1024, False, "300 KB"),
    (16, False, "1 KB"),                       # never "0 KB"
])
def test_size_text(n, up, want):
    assert size_text(n, up=up) == want


# ── guard: no unbounded upload read in services/api ──────────────────────────


def _unbounded_reads(tree: ast.AST) -> list[tuple[int, str]]:
    """``await <x>.read()`` or ``<x>.file.read()`` with no size argument."""
    hits: list[tuple[int, str]] = []

    def visit(node: ast.AST, func: str) -> None:
        for child in ast.iter_child_nodes(node):
            name = func
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = child.name
            if isinstance(child, ast.Call) and _is_bare_read(child, node):
                hits.append((child.lineno, name))
            visit(child, name)

    visit(tree, "<module>")
    return hits


def _is_bare_read(call: ast.Call, parent: ast.AST) -> bool:
    f = call.func
    if not (isinstance(f, ast.Attribute) and f.attr == "read"):
        return False
    if call.args or call.keywords:
        return False
    awaited = isinstance(parent, ast.Await)
    spooled = isinstance(f.value, ast.Attribute) and f.value.attr == "file"
    return awaited or spooled


def test_no_unbounded_upload_read_in_services_api():
    found: set[tuple[str, str]] = set()
    offenders: list[str] = []
    for path in sorted(API_DIR.rglob("*.py")):
        rel = path.relative_to(API_DIR).as_posix()
        for line, func in _unbounded_reads(ast.parse(path.read_text(encoding="utf-8"))):
            found.add((rel, func))
            if (rel, func) not in ALLOWLIST:
                offenders.append(f"services/api/{rel}:{line} in {func}()")
    assert not offenders, (
        "unbounded upload read — use services/api/_upload_read.read_bounded(file, "
        f"<owning module's cap>): {offenders}")
    stale = sorted(set(ALLOWLIST) - found)
    assert not stale, f"allowlist entries no longer match any call — remove them: {stale}"


def test_guard_detects_a_reintroduced_bare_read():
    src = "async def h(file):\n    data = await file.read()\n    x = file.file.read()\n"
    assert _unbounded_reads(ast.parse(src)) == [(2, "h"), (3, "h")]
    ok = "async def h(file):\n    return await file.read(10)\n"
    assert _unbounded_reads(ast.parse(ok)) == []


# ── the three routes answer 413 FILE_TOO_LARGE past their cap ────────────────


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _assert_413(res) -> None:
    assert res.status_code == 413, res.text
    assert "FILE_TOO_LARGE" in res.text


def test_kb_document_upload_oversize_is_413(client, monkeypatch):
    from services.api import _kb_upload

    monkeypatch.setattr(_kb_upload, "FALLBACK_MAX_BYTES", 16)
    res = client.post(
        "/kb/documents",
        files={"file": ("quydinh.pdf", io.BytesIO(b"%PDF-1.4 " + b"a" * 64),
                        "application/pdf")},
        data={"scope_ids": json.dumps([scope()])}, headers=hdr(ADMIN))
    _assert_413(res)


def test_kb_shorthand_import_oversize_is_413(client, monkeypatch):
    from services.api import _kb_shorthand_import

    monkeypatch.setattr(_kb_shorthand_import, "MAX_IMPORT_BYTES", 16)
    body = "Thuật ngữ,Nghĩa đầy đủ,Loại\nctv,cộng tác viên,viết tắt\n".encode()
    res = client.post(
        "/kb/shorthand/import", headers=dictionary._hdr(dictionary.ADMIN),  # Cấp 2 (R-47)
        files={"file": ("tu-dien.csv", io.BytesIO(body), "text/csv")})
    _assert_413(res)


def test_uploads_oversize_is_413_and_normal_upload_unchanged(client, monkeypatch, tmp_path):
    from services.api import routes_uploads

    monkeypatch.setattr(routes_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(routes_uploads, "SAMPLE_MAX_FILE_SIZE", 16)
    monkeypatch.setattr(routes_uploads, "_store_upload_to_object_store",
                        lambda **_kw: None)
    headers = hdr("finance.lead")

    res = client.post("/uploads", headers=headers,
                      files={"file": ("big.csv", io.BytesIO(b"a,b\n" * 20), "text/csv")})
    _assert_413(res)
    assert not any(tmp_path.rglob("*")), "nothing is created on disk for an oversize upload"

    res = client.post("/uploads", headers=headers,
                      files={"file": ("ok.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")})
    assert res.status_code == 200, res.text
    assert res.json()["size"] == 8
