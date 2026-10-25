"""Chat attachments (spec cowork-sheet-row-enrich H8): the ownership record, the
``POST /uploads`` ``conversation_id`` branch and the ``/chat`` ``attachment`` turn.

Boundary (rules §8.5): the Cowork host posts the multipart form asserted here and
gets back ``attachment_id``; the webview posts ``{kind: "attachment", attachment_id,
text?}`` and parses the frames asserted here. The DB is REAL Postgres throughout;
the only doubles are the object-store client (MinIO is not reachable from the unit
lane — same seam as ``test_upload_data``) and the guard verdict (no model here).
"""
from __future__ import annotations

import io
import json
import re
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_chat_gateway as routes
from services.api.auth import Principal
from services.api.error_handlers import register_error_handlers
from services.runtime import chat_attachments_store as store_mod
from services.runtime.ai import surface_cowork

from ._kb_doc_fixtures import ADMIN, hdr
from ._object_store_fixture import InMemoryS3

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER_USER = "finance.auditor"
CONV = "conv_8f21ac9b"


def _create(conn, *, tenant=TENANT, user=OWNER, conversation=CONV,
            filename="danh-sach-link.xlsx") -> str:
    return store_mod.create(
        conn, tenant_id=tenant, user_sub=user, conversation_id=conversation,
        object_key=f"tenants/{tenant}/uploads/up_1/{filename}", filename=filename,
        size_bytes=1234, sha256="ab" * 32)


# ── store ────────────────────────────────────────────────────────────────────

def test_create_mints_an_opaque_id_and_get_owned_reads_the_row(pg_conn):
    attachment_id = _create(pg_conn)
    assert re.fullmatch(store_mod.ATTACHMENT_ID_PATTERN, attachment_id)
    row = store_mod.get_owned(pg_conn, tenant_id=TENANT, user_sub=OWNER,
                              conversation_id=CONV, attachment_id=attachment_id)
    assert row is not None
    assert {k: row[k] for k in ("attachment_id", "tenant_id", "user_sub",
                                "conversation_id", "filename", "bytes", "status")} == {
        "attachment_id": attachment_id, "tenant_id": TENANT, "user_sub": OWNER,
        "conversation_id": CONV, "filename": "danh-sach-link.xlsx", "bytes": 1234,
        "status": "active"}
    assert row["sha256"] == "ab" * 32


@pytest.mark.parametrize("override", [
    {"tenant_id": "long_chau"}, {"user_sub": OTHER_USER},
    {"conversation_id": "conv_other"}, {"attachment_id": "att_0000000000000000"},
])
def test_get_owned_is_one_none_for_every_refusal(pg_conn, override):
    attachment_id = _create(pg_conn)
    probe = {"tenant_id": TENANT, "user_sub": OWNER, "conversation_id": CONV,
             "attachment_id": attachment_id, **override}
    assert store_mod.get_owned(pg_conn, **probe) is None


def test_a_removed_attachment_is_not_owned_any_more(pg_conn):
    attachment_id = _create(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE chat_attachments SET status = 'removed' "
                    "WHERE attachment_id = %s", (attachment_id,))
    assert store_mod.get_owned(pg_conn, tenant_id=TENANT, user_sub=OWNER,
                               conversation_id=CONV, attachment_id=attachment_id) is None


@pytest.mark.parametrize("field", ["tenant_id", "user_sub", "conversation_id",
                                   "object_key", "filename", "sha256"])
def test_create_refuses_an_empty_identity_field(pg_conn, field):
    kwargs = {"tenant_id": TENANT, "user_sub": OWNER, "conversation_id": CONV,
              "object_key": "k", "filename": "f.csv", "size_bytes": 1, "sha256": "x"}
    kwargs[field] = "  "
    with pytest.raises(ValueError, match=field):
        store_mod.create(pg_conn, **kwargs)


# ── POST /uploads (conversation_id branch) ───────────────────────────────────

@pytest.fixture
def app_client():
    from services.api.app import app

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def minio(monkeypatch) -> dict[str, bytes]:
    """Only the S3 client + bucket are doubled (``routes_uploads`` imports both
    lazily from these modules inside ``_store_upload_to_object_store``)."""
    objects: dict[str, bytes] = {}
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set",
                        lambda: "test-bucket")
    monkeypatch.setattr("services.infra.s3_client.get_s3_client",
                        lambda: InMemoryS3(objects))
    return objects


@pytest.fixture
def no_local_writes(monkeypatch, tmp_path):
    from services.api import routes_uploads

    monkeypatch.setattr(routes_uploads, "UPLOAD_DIR", tmp_path)
    return tmp_path


def _rows_for(conversation_id: str) -> list[dict]:
    from services.api.app import get_store

    with get_store()._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM chat_attachments WHERE conversation_id = %s",
                        (conversation_id,))
            return [dict(r) for r in cur.fetchall()]


def _upload(client, name: str, body: bytes, **form):
    return client.post("/uploads", headers=hdr(ADMIN), data=form,
                       files={"file": (name, io.BytesIO(body), "application/octet-stream")})


def test_upload_with_conversation_id_stores_minio_only_and_records_ownership(
        app_client, minio, no_local_writes):
    import hashlib

    conversation = f"conv_{uuid4().hex[:12]}"
    body = b"link,ten\nhttps://example.test/p/1,A\n"
    res = _upload(app_client, "danh sach.csv", body, conversation_id=conversation)
    assert res.status_code == 200, res.text
    out = res.json()
    assert set(out) == {"upload_id", "filename", "path", "key", "size", "attachment_id"}
    assert out["filename"] == "danh sach.csv" and out["size"] == len(body)
    assert out["path"] == ""
    assert re.fullmatch(store_mod.ATTACHMENT_ID_PATTERN, out["attachment_id"])
    assert out["key"] == f"tenants/{TENANT}/uploads/{out['upload_id']}/danh sach.csv"
    assert minio == {f"test-bucket/{out['key']}": body}
    assert not any(no_local_writes.rglob("*")), "the chat branch never writes UPLOAD_DIR"

    (row,) = _rows_for(conversation)
    assert row["attachment_id"] == out["attachment_id"]
    assert (row["tenant_id"], row["user_sub"]) == (TENANT, ADMIN)
    assert row["object_key"] == out["key"] and row["bytes"] == len(body)
    assert row["sha256"] == hashlib.sha256(body).hexdigest()
    assert row["status"] == "active"


@pytest.mark.parametrize("name", ["quy-dinh.pdf", "anh.png", "bang.xlsm", "noext"])
def test_upload_with_conversation_id_refuses_a_non_spreadsheet(
        app_client, minio, no_local_writes, name):
    conversation = f"conv_{uuid4().hex[:12]}"
    res = _upload(app_client, name, b"x", conversation_id=conversation)
    assert res.status_code == 400, res.text
    assert "SAMPLE_UNSUPPORTED_FORMAT" in res.text
    assert minio == {} and _rows_for(conversation) == []


@pytest.mark.parametrize("name", ["a.xlsx", "B.XLS", "c.csv"])
def test_every_spreadsheet_suffix_is_accepted(app_client, minio, no_local_writes, name):
    res = _upload(app_client, name, b"a,b\n", conversation_id=f"conv_{uuid4().hex[:8]}")
    assert res.status_code == 200, res.text


def test_a_failed_object_write_is_a_502_and_leaves_no_record(
        app_client, monkeypatch, no_local_writes):
    class _Down:
        def put_object(self, **_kw):
            raise RuntimeError("minio down")

    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: "b")
    monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: _Down())
    conversation = f"conv_{uuid4().hex[:12]}"
    res = _upload(app_client, "a.csv", b"a,b\n", conversation_id=conversation)
    assert res.status_code == 502, res.text
    assert "OBJECT_STORE_UNAVAILABLE" in res.text
    assert _rows_for(conversation) == []
    assert not any(no_local_writes.rglob("*"))


def test_object_storage_not_configured_is_a_502_not_a_local_fallback(
        app_client, monkeypatch, no_local_writes):
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: None)
    conversation = f"conv_{uuid4().hex[:12]}"
    res = _upload(app_client, "a.csv", b"a,b\n", conversation_id=conversation)
    assert res.status_code == 502, res.text
    assert "OBJECT_STORE_UNAVAILABLE" in res.text
    assert _rows_for(conversation) == [] and not any(no_local_writes.rglob("*"))


@pytest.mark.parametrize("form", [
    {"conversation_id": "  "}, {"conversation_id": "c" * 65},
    {"conversation_id": "conv_1", "session_id": "sess_1"},
])
def test_a_bad_conversation_id_or_a_mixed_branch_is_a_400(
        app_client, minio, no_local_writes, form):
    res = _upload(app_client, "a.csv", b"a,b\n", **form)
    assert res.status_code == 400, res.text
    assert minio == {}


def test_an_upload_without_conversation_id_keeps_its_old_shape(
        app_client, minio, no_local_writes):
    res = _upload(app_client, "ok.csv", b"a,b\n1,2\n")
    assert res.status_code == 200, res.text
    assert set(res.json()) == {"upload_id", "filename", "path", "key", "size"}
    assert any(no_local_writes.rglob("ok.csv")), "the plain branch still writes locally"


# ── POST /chat {kind: "attachment"} ──────────────────────────────────────────

def _principal(username: str = OWNER) -> Principal:
    return Principal(username=username, email="", name=username,
                     roles=["finance.operator", "finance.tax_lead"], groups=[],
                     kind="human", tenant_id=TENANT)


@pytest.fixture
def caller():
    return {"username": OWNER}


@pytest.fixture
def chat_client(monkeypatch, pg_conn, caller) -> TestClient:
    """The gateway router alone (same harness as ``test_chat_gateway_routes``), its
    connection seam pointed at the REAL cloned PG connection."""
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router)
    for route in routes.router.routes:
        for dependency in route.dependant.dependencies:
            if dependency.call is routes.bearer:
                continue
            app.dependency_overrides[dependency.call] = (
                lambda: _principal(caller["username"]))

    @contextmanager
    def _cm():
        yield pg_conn

    monkeypatch.setattr(routes, "_connection", lambda: _cm)
    return TestClient(app)


@pytest.fixture
def guard(monkeypatch) -> SimpleNamespace:
    """Records every Cowork input-guard call; ``guard.action`` sets the verdict
    (``"raise"`` = the guard layer itself faults)."""
    state = SimpleNamespace(calls=[], action="allow")

    def _check_input(text, **kw):
        state.calls.append({"text": text, **kw})
        if state.action == "raise":
            raise RuntimeError("guard pool down")
        return SimpleNamespace(action=state.action, category="x")

    monkeypatch.setattr(surface_cowork, "check_input", _check_input)
    return state


def _post(client, attachment_id: str, *, text: str | None = None,
          conversation: str = CONV):
    message: dict = {"kind": "attachment", "attachment_id": attachment_id}
    if text is not None:
        message["text"] = text
    return client.post("/chat", json={"surface": "cowork", "conversation_id": conversation,
                                      "turn_id": "turn_a1", "message": message})


def _parts(response) -> list[dict]:
    out = []
    for line in response.text.splitlines():
        if line.startswith("data: "):
            body = line[len("data: "):]
            out.append({"type": "__done__"} if body == "[DONE]" else json.loads(body))
    return out


def _text(response) -> str:
    return "".join(p["delta"] for p in _parts(response) if p["type"] == "text-delta")


def test_an_owned_attachment_streams_the_turn_after_the_guard(
        chat_client, pg_conn, guard, monkeypatch):
    """Stage 2 (H2) replaced the stub reply with the gateway turn — routing itself is
    pinned in ``test_chat_page_read_turn.py``; here only guard → stream order."""
    from services.runtime.ai import chat_attachment_turn

    seen: dict = {}

    def _route(principal, tenant_id, **kw):
        seen.update(kw)
        return surface_cowork.TurnResult(kw["turn_id"], text="Dạ, em đã xem file.")

    monkeypatch.setattr(chat_attachment_turn, "_route", _route)
    attachment_id = _create(pg_conn)
    res = _post(chat_client, attachment_id, text="Cập nhật lượt thích giúp em")
    assert res.status_code == 200, res.text
    types = [p["type"] for p in _parts(res)]
    assert types[0] == "start" and types[-2:] == ["finish", "__done__"]
    assert "error" not in types
    assert _text(res) == "Dạ, em đã xem file."
    assert seen["sentence"] == "Cập nhật lượt thích giúp em"
    assert seen["row"]["attachment_id"] == attachment_id
    (call,) = guard.calls
    assert seen["judged"] == call["text"]   # the gateway's S0 judges the SAME string
    assert "danh-sach-link.xlsx" in call["text"]
    assert "Cập nhật lượt thích giúp em" in call["text"]
    assert call["surface"] == "cowork" and call["tenant_id"] == TENANT
    assert call["turn_id"] == "turn_a1"


def test_the_filename_is_guarded_even_without_a_sentence(chat_client, pg_conn, guard):
    attachment_id = _create(pg_conn)
    assert _post(chat_client, attachment_id).status_code == 200
    (call,) = guard.calls
    assert call["text"] == "danh-sach-link.xlsx"


@pytest.mark.parametrize("action", ["block", "raise"])
def test_a_guard_refusal_or_fault_holds_the_turn(chat_client, pg_conn, guard, action):
    """Fail-closed (R-11): a block AND a guard fault both end in a ``held`` card."""
    guard.action = action
    res = _post(chat_client, _create(pg_conn), text="x")
    assert res.status_code == 200
    held = [p["data"] for p in _parts(res) if p["type"] == "data-chat_card"]
    assert [c["card"] for c in held] == ["held"]
    assert held[0]["reason"] == "guard_blocked"
    assert _text(res) == ""


def _assert_not_found(res) -> None:
    assert res.status_code == 404, res.text
    assert res.headers["content-type"].startswith("application/problem+json")
    body = res.json()
    assert body["type"] == "/problems/attachment-not-found"
    assert body["reason"] == "attachment_not_found"
    assert "data:" not in res.text


def test_another_users_attachment_is_404_before_any_frame(
        chat_client, pg_conn, guard, caller):
    attachment_id = _create(pg_conn, user=OWNER)
    caller["username"] = OTHER_USER
    _assert_not_found(_post(chat_client, attachment_id))
    assert guard.calls == []


def test_an_attachment_of_another_conversation_is_404(chat_client, pg_conn, guard):
    attachment_id = _create(pg_conn, conversation="conv_elsewhere")
    _assert_not_found(_post(chat_client, attachment_id))
    assert guard.calls == []


def test_an_unknown_attachment_is_the_same_404(chat_client, guard):
    _assert_not_found(_post(chat_client, "att_0123456789abcdef"))


@pytest.mark.parametrize("message", [
    {"kind": "attachment", "attachment_id": "../etc/passwd"},
    {"kind": "attachment", "attachment_id": "att_XYZ"},
    {"kind": "attachment"},
    {"kind": "attachment", "attachment_id": "att_0123456789abcdef", "text": "x" * 4001},
    {"kind": "attachment", "attachment_id": "att_0123456789abcdef", "extra": 1},
])
def test_a_malformed_attachment_message_is_refused_by_the_body(chat_client, message):
    res = chat_client.post("/chat", json={"surface": "cowork", "conversation_id": CONV,
                                          "message": message})
    assert res.status_code == 422, res.text


def test_portal_v2_upload_never_takes_the_chat_branch(app_client, minio, no_local_writes):
    """``routes_v2_setup.v2_upload`` calls ``upload`` as a plain function, where an
    omitted ``conversation_id`` is the ``Form(...)`` default object, not ``None``. The
    Portal "Dạy việc" upload then fell into the chat branch and answered 500
    (2026-10-25, real-app test). A plain upload must keep its old shape."""
    body = b"link,ten\nhttps://example.test/p/1,A\n"
    res = app_client.post("/v2/setup/uploads", headers=hdr(ADMIN),
                          files={"file": ("mau.csv", io.BytesIO(body), "text/csv")})
    assert res.status_code == 200, res.text
    out = res.json()
    assert "attachment_id" not in out
    assert out["filename"] == "mau.csv" and out["size"] == len(body)
