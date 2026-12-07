"""R-4 / R-5 (spec kb-audience-directory-picker): every door that stores a document's
audience checks it against the identity directory, through ONE function.

Doors: ``POST /kb/documents`` (upload), ``POST /kb/documents/link``, ``PATCH
/kb/documents/{id}``. Per door: a group / role that is not in the directory ⇒ 422
``fields.audience`` and NOTHING stored (no object, no ingest job, no workflow / no audience
row change); the directory down + a restricted audience ⇒ 503 and nothing stored; ``all``
never calls the directory, so it works while the directory is down.

RED when removed: drop ``assert_audience_known`` from a door ⇒ that door's "unknown group"
test gets a 200; call the directory for ``all`` ⇒ ``…all_does_not_need_the_directory`` fails;
add a fourth ``normalize_audience`` caller in ``services/api`` ⇒ ``TestOneCheck`` is red.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import _kb_upload as kbup
from services.api import routes_kb_admin, routes_kb_doc_link
from services.api._kb_audience_directory import BAD_ROW
from services.api._kb_db import kb_connection
from services.api.app import app

from ._isolated_app import isolated_app
from ._kb_directory import FakeDirectory, install
from ._kb_doc_fixtures import ADMIN, TENANT, UPLOADER, doc, hdr, scope, upload, upload_category

GROUP, ROLE = "/kb/hr/lead", "hr.lead"
UNKNOWN = "Nhóm «ECOM» không có trong danh bạ"
QMS_URL = "https://qms.example.invalid/documents/QD-2026-015.pdf"


@pytest.fixture()
def directory(monkeypatch) -> FakeDirectory:
    return install(monkeypatch)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


class FakeTemporal:
    def __init__(self) -> None:
        self.started: list[dict] = []

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        self.started.append({"name": name, "payload": payload, "id": id})
        return SimpleNamespace(id=id)


@pytest.fixture()
def env(monkeypatch):
    """Fake MinIO + Temporal at the seams both doors import (as the upload / link suites)."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "upload_to_s3", lambda key, data: stored.__setitem__(key, data))
    monkeypatch.setattr(_s3, "_s3_object_exists", lambda key: key in stored)
    temporal = FakeTemporal()

    async def fake_client():
        return temporal

    async def fake_fetch(url):
        return b"%PDF-1.4 noi dung quy dinh", "application/pdf"

    monkeypatch.setattr(routes_kb_admin, "_get_temporal_client", fake_client)
    monkeypatch.setattr(routes_kb_doc_link, "_temporal_client", fake_client)
    monkeypatch.setattr(kbup, "fetch_link_document", fake_fetch)
    return SimpleNamespace(stored=stored, temporal=temporal)


def _jobs() -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_ingest_job WHERE tenant_id = %s", (TENANT,))
        return int(cur.fetchone()["n"])


def _audience(document_id: int) -> list[tuple[str, str]]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT kind, value FROM kb_document_audience WHERE document_id = %s "
                    "ORDER BY kind, value", (document_id,))
        return [(r["kind"], r["value"]) for r in cur.fetchall()]


def _nothing_stored(env) -> None:
    assert env.stored == {} and env.temporal.started == [] and _jobs() == 0


def _post_upload(client, audience=None):
    form = {} if audience is None else {"audience": json.dumps(audience)}
    return upload(client, scope_id=scope(), **form)


def _post_link(audience=None):
    body = {"url": QMS_URL, "effective_from": "2026-01-01", "doc_code": "QĐ-2026-015",
            "category_id": upload_category(), "scope_ids": [scope()]}
    if audience is not None:
        body["audience"] = audience
    link = TestClient(isolated_app(routes_kb_doc_link.router), raise_server_exceptions=False)
    return link.post("/kb/documents/link", json=body, headers=hdr(UPLOADER))


def _patch(client, document_id: int, **body):
    return client.patch(f"/kb/documents/{document_id}", json=body, headers=hdr(ADMIN))


def _group(value=GROUP) -> dict:
    return {"kind": "group", "value": value}


def _role(value=ROLE) -> dict:
    return {"kind": "role", "value": value}


def _assert_unknown(res, message: str = UNKNOWN) -> None:
    assert res.status_code == 422, res.text
    body = res.json()["detail"]  # legacy HTTPException handler: {"detail": <the dict>}
    assert body["error"] == "VALIDATION_ERROR"
    assert body["fields"] == {"audience": message}
    assert body["detail"] == message


def _assert_unavailable(res) -> None:
    assert res.status_code == 503, res.text
    assert res.json()["code"] == "KEYCLOAK_UNAVAILABLE"


# ── POST /kb/documents ───────────────────────────────────────────────────────


class TestUpload:
    def test_an_unknown_group_is_422_and_nothing_is_stored(self, client, directory, env):
        _assert_unknown(_post_upload(client, [_group("ECOM")]))
        _nothing_stored(env)

    def test_an_unknown_role_and_several_unknowns_are_named(self, client, directory, env):
        _assert_unknown(_post_upload(client, [_role("ghost.role")]),
                        "Vai trò «ghost.role» không có trong danh bạ")
        _assert_unknown(_post_upload(client, [_group("ECOM"), _role("ghost.role"), _group()]),
                        f"{UNKNOWN}; Vai trò «ghost.role» không có trong danh bạ")
        _nothing_stored(env)

    def test_a_group_of_another_tenant_is_not_in_the_directory_for_this_one(
            self, client, directory, env):
        _assert_unknown(_post_upload(client, [_group("/chains/long_chau")]),
                        "Nhóm «/chains/long_chau» không có trong danh bạ")
        _nothing_stored(env)

    def test_a_malformed_row_is_a_plain_sentence_not_the_technical_message(
            self, client, directory, env):
        for bad in ([{"kind": "group", "value": ""}], [{"kind": "team", "value": "x"}], ["hr"]):
            res = _post_upload(client, bad)
            _assert_unknown(res, BAD_ROW)
            assert "audience.kind" not in res.text
        assert directory.calls == []  # shape is checked before the directory is asked
        _nothing_stored(env)

    def test_known_group_and_role_are_stored_in_the_ingest_payload(self, client, directory, env):
        res = _post_upload(client, [_group(), _role()])
        assert res.status_code == 200, res.text
        assert env.temporal.started[0]["payload"]["audience"] == [
            {"kind": "group", "value": GROUP}, {"kind": "role", "value": ROLE}]

    def test_a_directory_that_cannot_answer_blocks_a_restricted_audience(
            self, client, directory, env):
        directory.fail = True
        _assert_unavailable(_post_upload(client, [_group()]))
        _nothing_stored(env)

    def test_all_does_not_need_the_directory(self, client, directory, env):
        directory.fail = True
        assert _post_upload(client, [{"kind": "all"}]).status_code == 200
        assert _post_upload(client).status_code == 200  # default audience = all
        assert directory.calls == []


# ── POST /kb/documents/link ──────────────────────────────────────────────────


class TestLink:
    def test_an_unknown_group_is_422_and_nothing_is_stored(self, directory, env):
        _assert_unknown(_post_link([_group("ECOM")]))
        _nothing_stored(env)

    def test_a_known_group_is_ingested(self, directory, env):
        res = _post_link([_group()])
        assert res.status_code == 200, res.text
        assert env.temporal.started[0]["payload"]["audience"] == [
            {"kind": "group", "value": GROUP}]

    def test_a_malformed_row_is_a_plain_sentence(self, directory, env):
        _assert_unknown(_post_link([{"kind": "role", "value": "  "}]), BAD_ROW)
        _nothing_stored(env)

    def test_a_directory_that_cannot_answer_blocks_a_restricted_audience(self, directory, env):
        directory.fail = True
        _assert_unavailable(_post_link([_role()]))
        _nothing_stored(env)

    def test_all_does_not_need_the_directory(self, directory, env):
        directory.fail = True
        assert _post_link([{"kind": "all"}]).status_code == 200
        assert _post_link().status_code == 200
        assert directory.calls == []


# ── PATCH /kb/documents/{id} ─────────────────────────────────────────────────


class TestPatch:
    def test_an_unknown_group_is_422_and_the_audience_rows_do_not_change(
            self, client, directory):
        document_id = doc(audience=[{"kind": "role", "value": "hr.operator"}])
        _assert_unknown(_patch(client, document_id, audience=[_group("ECOM")]))
        assert _audience(document_id) == [("role", "hr.operator")]

    def test_a_known_group_replaces_the_rows(self, client, directory):
        document_id = doc()
        res = _patch(client, document_id, audience=[_group(), _role()])
        assert res.status_code == 200, res.text
        assert _audience(document_id) == [("group", GROUP), ("role", ROLE)]
        assert res.json()["audience"] == [{"kind": "group", "value": GROUP},
                                          {"kind": "role", "value": ROLE}]

    def test_a_directory_that_cannot_answer_blocks_a_restricted_audience(
            self, client, directory):
        document_id = doc()
        directory.fail = True
        _assert_unavailable(_patch(client, document_id, audience=[_group()]))
        assert _audience(document_id) == [("all", "")]

    def test_all_and_an_absent_audience_do_not_need_the_directory(self, client, directory):
        document_id = doc(audience=[{"kind": "role", "value": "hr.operator"}])
        directory.fail = True
        assert _patch(client, document_id, title="Tên mới").status_code == 200
        assert _audience(document_id) == [("role", "hr.operator")]  # untouched
        assert _patch(client, document_id, audience=[{"kind": "all"}]).status_code == 200
        assert _audience(document_id) == [("all", "")]
        assert directory.calls == []


# ── R-5: ONE check, pinned by reading the code ───────────────────────────────

API = Path(__file__).resolve().parents[1] / "api"


def _callers(name: str) -> list[tuple[str, str, ast.Call]]:
    """``(file, enclosing function, call)`` for every call of ``name`` in ``services/api``."""
    found = []
    for path in sorted(API.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                target = node.func if isinstance(node, ast.Call) else None
                called = getattr(target, "attr", getattr(target, "id", None))
                if called == name:
                    found.append((path.name, fn.name, node))
    return found


class TestOneCheck:
    def test_only_the_check_and_the_db_writer_normalize_an_audience(self):
        files = {f for f, _, _ in _callers("normalize_audience")}
        assert files == {"_kb_audience_directory.py", "_kb_db.py"}, (
            "a new caller of normalize_audience in services/api bypasses "
            "assert_audience_known — route it through that function (R-5)")

    def test_the_write_doors_call_assert_audience_known(self):
        doors = {(f, fn) for f, fn, _ in _callers("assert_audience_known")}
        assert {("routes_kb_admin.py", "upload_document"),
                ("routes_kb_doc_link.py", "_targeting")} <= doors
        assert {f for f, _ in doors} <= {
            "routes_kb_admin.py", "routes_kb_doc_link.py", "_kb_audience_directory.py"}

    def test_update_document_is_called_only_by_patch_with_a_checked_audience(self):
        calls = _callers("update_document")
        assert [(f, fn) for f, fn, _ in calls] == [("routes_kb_admin.py", "patch_document")]
        call = calls[0][2]
        audience = next(k.value for k in call.keywords if k.arg == "audience")
        assert isinstance(audience, ast.Name), "audience must come from known_entries()"
        source = (API / "routes_kb_admin.py").read_text(encoding="utf-8")
        patch_fn = next(n for n in ast.walk(ast.parse(source))
                        if isinstance(n, ast.AsyncFunctionDef) and n.name == "patch_document")
        checked = [n for n in ast.walk(patch_fn)
                   if isinstance(n, ast.Assign)
                   and [t.id for t in n.targets if isinstance(t, ast.Name)] == [audience.id]
                   and isinstance(n.value, ast.Await)
                   and getattr(n.value.value.func, "attr", "") == "known_entries"]
        assert len(checked) == 1, "PATCH's audience must be assigned from known_entries()"
