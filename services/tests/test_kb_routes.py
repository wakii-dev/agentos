"""T-6 — KB API surface: SSE chat route + admin routes (spec §API, D-10).

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture
rebinds ``app._store``), so routes, seeding and assertions all share one real DB.
The LLM is mocked at ``LLMService.complete_stream``; MinIO and Temporal are faked
at the same seams the production code imports them through.

Covered: deny-by-default (401 without a token, 403 without the permission),
SSE event order + the exact ``done.data`` field set, conversation/feedback
ownership, upload validation (extension, traversal filename, missing
``scope_ids``), ingest dispatch, job status read-back, and the audience gate on
the document-source download.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_admin
from services.api import _kb_jobs_db as kbjobs
from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai.llm_service import LLMService
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.object_keys import kb_object_key

from . import _kb_doc_fixtures
from ._kb_directory import install as install_directory

#: finance.lead → roles finance.tax_lead + finance.operator ⇒ kb.admin (authoring).
ADMIN = "finance.lead"
#: v2 R-26: scope writes are configuration (``kb.config``) — the test-only holder.
CONFIG = _kb_doc_fixtures.CONFIG
#: finance.approver → kb.read only (not in the authoring group) ⇒ 403 on kb.admin.
READER = "finance.approver"
#: Second kb.read identity in the SAME tenant — for ownership assertions.
OTHER_READER = "finance.auditor"
TENANT = "fptshop"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── seeding (through the same pooled door the routes use) ────────────────────


def _seed_scope(label="FPTShop", business_unit=None, tenant=TENANT) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (tenant, business_unit, label),
            )
            return int(cur.fetchone()["id"])


def _seed_document(scope_id: int, *, audience=None, object_key=None, tenant=TENANT) -> dict:
    with kb_connection() as conn:
        return KnowledgeIngestor(conn, tenant).ingest_document(
            collection_name="policy", markdown=LEAVE_DOC, title="Nghỉ phép",
            scope_ids=[scope_id], audience=audience or [{"kind": "all"}],
            doc_code="QĐ-2026-015", object_key=object_key,
            owner_contact="nhansu@example.com",
        )


def _fact_chunk(document_id: int, needle="12 ngày") -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM kb_chunk WHERE document_id=%s AND text LIKE %s ORDER BY ord",
                (document_id, f"%{needle}%"),
            )
            return int(cur.fetchone()["id"])


class ScriptedLLM:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict] = []

    def install(self, monkeypatch) -> "ScriptedLLM":
        outer = self

        def fake(self, **kwargs):  # noqa: ANN001 — bound to LLMService
            outer.calls.append(kwargs)
            return iter([
                {"type": "text", "text": outer.text},
                {"type": "final", "message": SimpleNamespace(content=[], stop_reason="end_turn"),
                 "mock": False, "model": "m", "usage": {}, "latency_ms": 1.0,
                 "cost_usd": 0.0, "text": outer.text, "stop_reason": "end_turn"},
            ])

        monkeypatch.setattr(LLMService, "complete_stream", fake)
        return self


def _frames(body: str) -> list[tuple[str, dict]]:
    """Parse an SSE body into ``[(event, data), …]``."""
    out: list[tuple[str, dict]] = []
    for block in body.strip().split("\n\n"):
        name, payload = "", "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                payload = line[6:]
        if name:
            out.append((name, json.loads(payload)))
    return out


# ── auth: deny by default ────────────────────────────────────────────────────

_KB_READ_GETS = ("/kb/conversations", "/kb/scopes/mine")
_KB_ADMIN_GETS = ("/kb/collections", "/kb/documents", "/kb/scopes", "/kb/unanswered")


@pytest.mark.parametrize("path", _KB_READ_GETS + _KB_ADMIN_GETS)
def test_routes_require_a_token(client, path):
    assert client.get(path).status_code == 401


def test_chat_requires_a_token(client):
    assert client.post("/kb/chat", json={"message": "x"}).status_code == 401


@pytest.mark.parametrize("path", _KB_ADMIN_GETS)
def test_admin_routes_reject_a_plain_reader(client, path):
    assert client.get(path, headers=_hdr(READER)).status_code == 403


@pytest.mark.parametrize("path", _KB_READ_GETS)
def test_read_routes_allow_any_authenticated_employee(client, path):
    assert client.get(path, headers=_hdr(READER)).status_code == 200


def test_upload_rejects_a_plain_reader(client):
    resp = client.post(
        "/kb/documents", headers=_hdr(READER),
        files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")},
        data={"scope_ids": "[1]"},
    )
    assert resp.status_code == 403


# ── SSE chat ─────────────────────────────────────────────────────────────────

DONE_FIELDS = {
    "reply", "verdict", "tier", "intent", "scope", "scope_options", "citations",
    "contact", "turn_id", "conversation_id", "message_id", "standalone_question",
    "clarify_options", "cards", "calc_runs",
}

#: The FE's own copy of that contract (``KbDone``), read from its file rather than
#: transcribed here — a drift on either side must fail a test, not a user.
_KB_TYPES_TS = Path(__file__).resolve().parents[2] / "services/ui-v2/src/lib/kbTypes.ts"
_TS_FIELD_RE = re.compile(r"^ {2}(\w+)\??:\s*([^;]+);")


def _ts_interface_fields(name: str) -> dict[str, str]:
    """``{field: declared TypeScript type}`` for one exported interface."""
    source = _KB_TYPES_TS.read_text(encoding="utf-8")
    marker = f"export interface {name} {{"
    assert marker in source, f"không thấy {name} trong {_KB_TYPES_TS.name}"
    body = source.split(marker, 1)[1].split("\n}", 1)[0]
    matched = (_TS_FIELD_RE.match(line) for line in body.splitlines())
    return {m.group(1): m.group(2).strip() for m in matched if m}


def test_chat_stream_event_order_and_done_shape(client, monkeypatch):
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    chunk_id = _fact_chunk(doc["document_id"])
    ScriptedLLM(f"Bạn được nghỉ 12 ngày phép mỗi năm [c:{chunk_id}].").install(monkeypatch)

    resp = client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "nghỉ phép hằng năm bao nhiêu ngày"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    frames = _frames(resp.text)
    kinds = [name for name, _ in frames]
    # T-14 progressive contract: tool_call (searching) → progress* → verified
    # delta(s) → done. Exact counts depend on batching, so pin the SHAPE.
    assert kinds[0] == "tool_call"
    assert frames[0][1]["name"] == "knowledge.search"
    assert kinds[-1] == "done"
    stages = [d.get("stage") for n, d in frames if n == "progress"]
    assert "found" in stages and "composing" in stages
    deltas = [d["text"] for n, d in frames if n == "delta"]
    assert deltas and any("12 ngày" in t for t in deltas)
    assert all("[c:" not in t for t in deltas)  # a marker never leaks into a delta

    data = next(d for n, d in frames if n == "done")
    assert set(data) == DONE_FIELDS  # exact contract field set, no extras
    assert data["verdict"] == "answered"
    assert data["tier"] == "T2"
    assert data["intent"] == "policy_question"
    assert data["scope"] == {"id": scope_id, "label": "FPTShop"}
    assert data["contact"] == "nhansu@example.com"
    # T-23: the FE needs no transcript round-trip to attach feedback / keep the URL.
    assert data["conversation_id"].startswith("kbc_")
    assert data["message_id"].startswith("kbm_")
    assert data["standalone_question"] is None  # first turn ⇒ no rewrite (R-29)
    assert data["clarify_options"] == []
    citation = data["citations"][0]
    # R-4 (kb-feedback-wave): ``section_label`` ADDED; every pre-R-4 field stays,
    # because the FE reads one shape and the answer cache replays stored rows.
    assert set(citation) == {
        "chunk_id", "document_id", "doc_code", "title", "section_path",
        "section_label", "page_from", "effective_from", "snippet",
    }
    assert citation["chunk_id"] == chunk_id
    assert len(citation["snippet"]) <= 220  # compact excerpt, not the whole chunk


def test_chat_done_ids_match_the_persisted_rows(client, monkeypatch):
    """Boundary shape (T-23): ``done.data.message_id`` must address the assistant
    row the feedback endpoint writes to — otherwise 👍/👎 would 404."""
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    chunk_id = _fact_chunk(doc["document_id"])
    ScriptedLLM(f"Nghỉ 12 ngày phép mỗi năm [c:{chunk_id}].").install(monkeypatch)

    resp = client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "nghỉ phép bao nhiêu ngày"})
    data = _frames(resp.text)[-1][1]
    with kb_connection() as conn:
        messages = kbstore.list_messages(conn, TENANT, data["conversation_id"])
    assert [m["id"] for m in messages if m["role"] == "assistant"] == [data["message_id"]]
    ok = client.post(f"/kb/messages/{data['message_id']}/feedback",
                     headers=_hdr(READER), json={"value": 1})
    assert ok.status_code == 200


def test_chat_rejects_an_invalid_section_id(client):
    """``section_id`` is the R-31 answer; it must be a positive int (fail-closed)."""
    assert client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "x", "section_id": 0}).status_code == 422
    assert client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "x", "section_id": "abc"}).status_code == 422


def test_chat_creates_a_conversation_the_caller_owns(client, monkeypatch):
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    chunk_id = _fact_chunk(doc["document_id"])
    ScriptedLLM(f"Nghỉ 12 ngày phép mỗi năm [c:{chunk_id}].").install(monkeypatch)

    client.post("/kb/chat", headers=_hdr(READER), json={"message": "nghỉ phép bao nhiêu ngày"})
    listed = client.get("/kb/conversations", headers=_hdr(READER)).json()["conversations"]
    assert len(listed) == 1
    conversation_id = listed[0]["id"]

    detail = client.get(f"/kb/conversations/{conversation_id}", headers=_hdr(READER))
    assert detail.status_code == 200
    assert [m["role"] for m in detail.json()["messages"]] == ["user", "assistant"]

    # Another employee in the same tenant must not see it (R-09) — 404, not 403,
    # so the endpoint cannot be used to prove the conversation exists.
    assert client.get(f"/kb/conversations/{conversation_id}",
                      headers=_hdr(OTHER_READER)).status_code == 404
    assert client.get("/kb/conversations", headers=_hdr(OTHER_READER)
                      ).json()["conversations"] == []


def test_chat_rejects_continuing_someone_elses_conversation(client, monkeypatch):
    ScriptedLLM("x").install(monkeypatch)
    with kb_connection() as conn:
        conversation_id = kbstore.create_conversation(conn, TENANT, READER, title="t")
    resp = client.post("/kb/chat", headers=_hdr(OTHER_READER),
                       json={"conversation_id": conversation_id, "message": "hỏi gì"})
    assert resp.status_code == 404


def test_chat_validates_the_message(client):
    assert client.post("/kb/chat", headers=_hdr(READER), json={"message": ""}
                       ).status_code == 422


def test_chat_busy_frame_when_admission_rejects(client, monkeypatch):
    """R-13 backpressure (T-7): a turn rejected at the admission door is a polite
    'busy' ``done`` frame on a 200 SSE stream — NEVER a 503. The copy is the
    surface's (``kb_persona.GUARD_BUSY_REPLY``), the shape is the pinned DONE_FIELDS
    contract (verdict ``abstained``, tier ``busy``)."""
    from services.api import admission
    from services.runtime.ai import kb_persona

    async def _reject(surface):  # stand in for a full admission queue
        raise admission.TurnRejected(surface, admission.queue_wait_s())

    monkeypatch.setattr(admission, "acquire_admission", _reject)
    resp = client.post("/kb/chat", headers=_hdr(READER), json={"message": "câu bất kỳ"})

    assert resp.status_code == 200  # degrade-to-resolvable, not 503
    assert resp.headers["content-type"].startswith("text/event-stream")
    frames = _frames(resp.text)
    assert [name for name, _ in frames] == ["done"]  # just the terminal busy frame
    data = frames[-1][1]
    assert set(data) == DONE_FIELDS  # exact contract field set (no extras / no leaks)
    assert data["verdict"] == "abstained"
    assert data["tier"] == "busy"
    assert data["reply"] == kb_persona.GUARD_BUSY_REPLY
    # TD-0347: a busy turn ran nothing, so the collections are EMPTY — not null,
    # which is what the FE type declares them to be (see the contract test below).
    assert data["citations"] == [] and data["scope_options"] == []
    assert data["clarify_options"] == [] and data["contact"] == ""
    # Genuinely absent, and nullable on both sides: no conversation was opened.
    assert data["conversation_id"] is None and data["message_id"] is None


def test_busy_frame_fills_every_field_the_fe_type_declares_non_null():
    """Boundary shape, BOTH sides (TD-0347): the busy frame is a ``done`` frame, so
    the FE parses it as ``KbDone``. Every key that type declares non-null must
    therefore carry a typed value; ``null`` there was a type lie that only stayed
    invisible because each read site happened to write ``?? []``.

    The FE type is parsed from its own file instead of being copied here, so the
    two sides cannot drift apart silently. Red when ``DONE_DEFAULTS`` is reverted
    to a bare ``.get(k)`` (4 fields turn null), and red if either side adds,
    removes or re-nulls a field without the other.
    """
    from services.api import admission
    from services.api._kb_chat_contract import done_payload
    from services.runtime.ai import kb_persona

    fe_fields = _ts_interface_fields("KbDone")
    assert set(fe_fields) == DONE_FIELDS, "KbDone và DONE_FIELDS đã lệch nhau"

    frame = admission.busy_event(kb_persona.GUARD_BUSY_REPLY, turn_id="kbt_busy")
    data = json.loads(json.dumps(done_payload(frame["data"]), default=str))
    nulled = [f for f, ts_type in fe_fields.items()
              if "null" not in ts_type and data[f] is None]
    assert not nulled, f"frame busy gửi null cho field FE khai non-null: {nulled}"
    # …and an empty collection must reach the wire as an array, not as a string
    # or an object (tuples are an implementation detail of the default table).
    for field in ("citations", "scope_options", "clarify_options"):
        assert data[field] == [], field


def test_chat_records_the_slo_turn_timer(client, monkeypatch):
    """T-8 SLO wiring: a completed turn observes the per-tenant full-turn histogram
    (``agentos_kb_turn_seconds``) at the HTTP/SSE boundary (R-2)."""
    from prometheus_client import REGISTRY

    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    chunk_id = _fact_chunk(doc["document_id"])
    ScriptedLLM(f"Nghỉ 12 ngày phép mỗi năm [c:{chunk_id}].").install(monkeypatch)

    before = REGISTRY.get_sample_value(
        "agentos_kb_turn_seconds_count", {"tenant": "fptshop", "tier": "T2"}) or 0.0
    resp = client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "nghỉ phép bao nhiêu ngày"})
    assert resp.status_code == 200
    assert _frames(resp.text)[-1][1]["verdict"] == "answered"
    after = REGISTRY.get_sample_value(
        "agentos_kb_turn_seconds_count", {"tenant": "fptshop", "tier": "T2"}) or 0.0
    assert after == before + 1  # exactly one turn recorded for this tenant+tier


def test_chat_with_no_evidence_abstains_and_fills_the_backlog(client, monkeypatch):
    _seed_scope()
    resp = client.post("/kb/chat", headers=_hdr(READER),
                       json={"message": "quy trình hoàn ứng công tác phí ra sao"})
    data = _frames(resp.text)[-1][1]
    assert data["verdict"] == "abstained"
    assert data["tier"] == "T1_gate"
    assert data["citations"] == []
    backlog = client.get("/kb/unanswered", headers=_hdr(ADMIN)).json()["unanswered"]
    assert len(backlog) == 1


# ── feedback ownership ───────────────────────────────────────────────────────


def test_feedback_is_owner_only_and_assistant_only(client, monkeypatch):
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    chunk_id = _fact_chunk(doc["document_id"])
    ScriptedLLM(f"Nghỉ 12 ngày phép mỗi năm [c:{chunk_id}].").install(monkeypatch)
    client.post("/kb/chat", headers=_hdr(READER), json={"message": "nghỉ phép bao nhiêu ngày"})
    conversation_id = client.get("/kb/conversations", headers=_hdr(READER)
                                 ).json()["conversations"][0]["id"]
    with kb_connection() as conn:
        messages = kbstore.list_messages(conn, TENANT, conversation_id)
    user_msg, assistant_msg = messages[0]["id"], messages[1]["id"]

    # R-9: a 👎 carries a quick reason (the review screen groups by it), so the
    # bodies below include one. Body validation runs BEFORE the ownership lookup,
    # which is why the non-owner probe also sends a well-formed body — otherwise it
    # would be refused as invalid and prove nothing about ownership.
    assert client.post(f"/kb/messages/{assistant_msg}/feedback", headers=_hdr(OTHER_READER),
                       json={"value": -1, "reason": "wrong_info"}).status_code == 404
    assert client.post(f"/kb/messages/{user_msg}/feedback", headers=_hdr(READER),
                       json={"value": 1}).status_code == 422
    assert client.post(f"/kb/messages/{assistant_msg}/feedback", headers=_hdr(READER),
                       json={"value": 0}).status_code == 422
    # A 👎 with no reason is refused (R-9) — see test_kb_feedback_admin.py.
    assert client.post(f"/kb/messages/{assistant_msg}/feedback", headers=_hdr(READER),
                       json={"value": -1}).status_code == 422

    ok = client.post(f"/kb/messages/{assistant_msg}/feedback", headers=_hdr(READER),
                     json={"value": -1, "reason": "wrong_info", "note": "sai số ngày"})
    assert ok.status_code == 200 and ok.json()["value"] == -1
    with kb_connection() as conn:
        rows = kbstore.list_messages(conn, TENANT, conversation_id)
    assert rows[1]["feedback"] == -1 and rows[1]["feedback_note"] == "sai số ngày"


# ── admin: collections + scopes ──────────────────────────────────────────────


def test_collection_and_scope_crud(client):
    created = client.post("/kb/collections", headers=_hdr(ADMIN),
                          json={"name": "policy"})
    assert created.status_code == 200 and created.json()["name"] == "policy"
    assert any(c["name"] == "policy" for c in
               client.get("/kb/collections", headers=_hdr(ADMIN)).json()["collections"])

    scope = client.post("/kb/scopes", headers=_hdr(CONFIG), json={
        "label": "FPTShop · ICT", "business_unit": "ict",
        "aliases": ["ICT", "điện thoại"], "source_department_codes": ["FS-ICT"]})
    assert scope.status_code == 200
    scope_id = scope.json()["id"]

    patched = client.patch(f"/kb/scopes/{scope_id}", headers=_hdr(CONFIG),
                           json={"aliases": ["ICT"], "status": "archived"})
    assert patched.status_code == 200
    assert patched.json()["aliases"] == ["ICT"]
    assert patched.json()["status"] == "archived"
    # Archived scopes are hidden by default and from the employee picker.
    assert all(s["id"] != scope_id for s in
               client.get("/kb/scopes", headers=_hdr(ADMIN)).json()["scopes"])
    assert all(s["id"] != scope_id for s in
               client.get("/kb/scopes/mine", headers=_hdr(READER)).json()["scopes"])
    assert client.patch("/kb/scopes/999999", headers=_hdr(CONFIG),
                        json={"label": "x"}).status_code == 404


# ── admin: upload ────────────────────────────────────────────────────────────


class FakeTemporal:
    def __init__(self) -> None:
        self.started: list[dict] = []

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        self.started.append({"name": name, "payload": payload, "id": id,
                             "task_queue": task_queue})
        return SimpleNamespace(id=id)


@pytest.fixture()
def upload_env(monkeypatch):
    """Fake MinIO + Temporal at the seams the production code imports."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "upload_to_s3",
                        lambda key, data: stored.__setitem__(key, data))
    monkeypatch.setattr(_s3, "_s3_object_exists", lambda key: key in stored)
    temporal = FakeTemporal()

    async def fake_client():
        return temporal

    monkeypatch.setattr(routes_kb_admin, "_get_temporal_client", fake_client)
    return SimpleNamespace(stored=stored, temporal=temporal)


#: spec kb-doc-faq-lifecycle v2 R-28: every upload carries an effective date + a code.
_REQUIRED = {"effective_from": "2026-01-01", "doc_code": "QĐ-2026-001"}


def _upload(client, *, filename="quydinh.pdf", content=b"%PDF-1.4 x", data=None):
    """As a Cấp 1 of ``hr`` into an ``hr`` category (v2 R-4 / D-15: ``ADMIN`` holds
    ``kb.admin`` by RBAC but no KB level, so the door would refuse it)."""
    return client.post(
        "/kb/documents", headers=_hdr(_kb_doc_fixtures.UPLOADER),
        files={"file": (filename, io.BytesIO(content), "application/pdf")},
        data={**_REQUIRED, "category_id": str(_kb_doc_fixtures.upload_category()),
              **(data or {})},
    )


def test_upload_dispatches_the_ingest_job(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, data={
        "title": "Quy định nghỉ phép", "doc_code": "QĐ-2026-015",
        "scope_ids": json.dumps([scope_id]), "effective_from": "2026-01-01",
        "owner_contact": "nhansu@example.com",
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["document_id"] is None and body["status"] == "processing"
    job_id = body["job_id"]

    assert len(upload_env.stored) == 1
    key = next(iter(upload_env.stored))
    assert key.startswith(f"kb/{TENANT}/") and key.endswith("/quydinh.pdf")

    started = upload_env.temporal.started[0]
    assert started["name"] == "KbIngestWorkflow"
    assert started["id"] == job_id
    assert started["task_queue"] == "agentos-default"
    payload = started["payload"]
    assert payload["tenant_id"] == TENANT
    assert payload["object_key"] == key
    assert payload["scope_ids"] == [scope_id]
    assert payload["audience"] == [{"kind": "all", "value": ""}]
    assert payload["effective_from"] == "2026-01-01"

    # The job is readable and still processing (no kb_document row yet).
    job = client.get(f"/kb/jobs/{job_id}", headers=_hdr(ADMIN))
    assert job.status_code == 200
    assert job.json()["status"] == "processing"
    assert job.json()["document_id"] is None
    assert client.get("/kb/jobs/kb-ingest-nope", headers=_hdr(ADMIN)).status_code == 404


def _job_row(job_id: str, object_key: str, status: str = "processing") -> None:
    with kb_connection() as conn:
        kbjobs.create_ingest_job(
            conn, TENANT, job_id, object_key=object_key, filename="q.pdf",
            title="Quy định", collection_name="policy", created_by=ADMIN)
        if status != "processing":
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_ingest_job SET status=%s WHERE id=%s",
                            (status, job_id))
            conn.commit()


def _set_document_status(document_id: int, status: str, error_code=None) -> None:
    # ``link_only`` carries a paired CHECK (``kb_document_link_only_url_chk``): a
    # link-only row without a link is impossible by construction, so the fixture
    # supplies one rather than working around the constraint.
    url = "https://qms.example.invalid/doc.pdf" if status == "link_only" else None
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_document SET status=%s, error_code=%s, "
                "external_url=COALESCE(%s, external_url) WHERE id=%s",
                (status, error_code, url, document_id))
        conn.commit()


@pytest.mark.parametrize("doc_status,error_code", [
    ("incomplete", "incomplete_broken_text"),
    ("incomplete", "incomplete_attachment_missing"),
    ("link_only", "link_fetch_auth_required"),
])
def test_a_held_document_never_reports_a_finished_upload(client, doc_status, error_code):
    """TD-0402: a HELD document used to report ``ready`` ⇒ the screen said "nạp xong".

    The job vocabulary has no word for "held", so the response carries the
    document's OWN status/error verbatim and the job status reports the only
    terminal value that is not "finished". Held is TERMINAL: ``processing`` would
    spin the upload screen forever on a document nothing will move.
    """
    scope_id = _seed_scope()
    key = kb_object_key(TENANT, "u-held", "held.pdf")
    doc = _seed_document(scope_id, object_key=key)
    _set_document_status(int(doc["document_id"]), doc_status, error_code)
    _job_row("kb-ingest-held", key)

    body = client.get("/kb/jobs/kb-ingest-held", headers=_hdr(ADMIN)).json()
    assert body["status"] != "ready", "a held document must not report nạp xong"
    assert body["status"] == "failed"          # terminal, not processing
    assert body["document_status"] == doc_status
    assert body["document_error_code"] == error_code
    assert body["document_id"] == int(doc["document_id"])


def test_a_ready_document_still_reports_ready_with_its_document_status(client):
    """The healthy path is unchanged — and now says WHICH document it finished."""
    scope_id = _seed_scope()
    key = kb_object_key(TENANT, "u-ok", "ok.pdf")
    doc = _seed_document(scope_id, object_key=key)
    _job_row("kb-ingest-ok", key)

    body = client.get("/kb/jobs/kb-ingest-ok", headers=_hdr(ADMIN)).json()
    assert body["status"] == "ready"
    assert body["document_status"] == "ready"
    assert body["document_error_code"] is None


def test_a_stale_ready_job_is_healed_when_its_document_turns_out_held(client):
    """Rows written BEFORE the fix must stop reporting a finished upload.

    The activity used to write ``status='ready'`` for a held document, and the read
    path trusted a terminal job row without looking. Those rows exist; the document
    is the authoritative lifecycle, so the reconcile corrects them.
    """
    scope_id = _seed_scope()
    key = kb_object_key(TENANT, "u-stale", "stale.pdf")
    doc = _seed_document(scope_id, object_key=key)
    _set_document_status(int(doc["document_id"]), "incomplete", "incomplete_broken_text")
    _job_row("kb-ingest-stale", key, status="ready")

    body = client.get("/kb/jobs/kb-ingest-stale", headers=_hdr(ADMIN)).json()
    assert body["status"] == "failed"
    assert body["document_status"] == "incomplete"


def test_a_duplicate_job_keeps_its_own_outcome(client):
    """``duplicate`` exists ONLY on the job row (the ingest created no document)."""
    _job_row("kb-ingest-dup", kb_object_key(TENANT, "u-dup", "dup.pdf"), status="duplicate")
    body = client.get("/kb/jobs/kb-ingest-dup", headers=_hdr(ADMIN)).json()
    assert body["status"] == "duplicate"
    assert body["document_status"] is None and body["document_error_code"] is None


def test_upload_rejects_an_unsupported_extension(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, filename="data.xls", content=b"\xd0\xcf\x11\xe0",
                   data={"scope_ids": json.dumps([scope_id])})
    assert resp.status_code == 422
    assert "định dạng" in json.dumps(resp.json(), ensure_ascii=False)
    assert upload_env.temporal.started == []


def test_upload_rejects_a_traversal_filename(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, filename="../../etc/passwd.pdf",
                   data={"scope_ids": json.dumps([scope_id])})
    assert resp.status_code == 422
    assert upload_env.stored == {}


def test_upload_requires_scope_ids(client, upload_env):
    _seed_scope()
    assert _upload(client, data={}).status_code == 422
    assert _upload(client, data={"scope_ids": "[]"}).status_code == 422
    assert upload_env.temporal.started == []


def test_upload_rejects_a_scope_from_another_tenant(client, upload_env):
    other = _seed_scope(label="LC", tenant="long_chau")
    resp = _upload(client, data={"scope_ids": json.dumps([other])})
    assert resp.status_code == 422
    assert upload_env.temporal.started == []


def test_upload_rejects_an_empty_file(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, content=b"", data={"scope_ids": json.dumps([scope_id])})
    assert resp.status_code == 422


def test_upload_rejects_a_reversed_effective_window(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, data={
        "scope_ids": json.dumps([scope_id]),
        "effective_from": "2026-05-01", "effective_to": "2026-01-01"})
    assert resp.status_code == 422


# ── admin: document lifecycle + source download ──────────────────────────────


def test_document_list_detail_and_patch(client, monkeypatch):
    install_directory(monkeypatch)  # a group audience is checked against the directory (R-4)
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    listed = client.get("/kb/documents", headers=_hdr(ADMIN)).json()["documents"]
    assert len(listed) == 1
    row = listed[0]
    assert row["status"] == "ready"
    assert row["chunk_count"] >= 1
    assert [s["id"] for s in row["scopes"]] == [scope_id]

    detail = client.get(f"/kb/documents/{doc['document_id']}", headers=_hdr(ADMIN))
    assert detail.status_code == 200 and detail.json()["doc_code"] == "QĐ-2026-015"
    assert client.get("/kb/documents/999999", headers=_hdr(ADMIN)).status_code == 404

    patched = client.patch(f"/kb/documents/{doc['document_id']}", headers=_hdr(ADMIN),
                           json={"title": "Nghỉ phép (bản 2)", "status": "archived",
                                 "audience": [{"kind": "group", "value": "/kb/hr/lead"}]})
    assert patched.status_code == 200
    assert patched.json()["title"] == "Nghỉ phép (bản 2)"
    assert patched.json()["status"] == "archived"
    assert patched.json()["audience"] == [{"kind": "group", "value": "/kb/hr/lead"}]

    # Only the two admin-settable statuses are accepted.
    assert client.patch(f"/kb/documents/{doc['document_id']}", headers=_hdr(ADMIN),
                        json={"status": "ready_now"}).status_code == 422


def test_patch_rejects_a_scope_from_another_tenant(client):
    scope_id = _seed_scope()
    other = _seed_scope(label="LC", tenant="long_chau")
    doc = _seed_document(scope_id)
    resp = client.patch(f"/kb/documents/{doc['document_id']}", headers=_hdr(ADMIN),
                        json={"scope_ids": [other]})
    assert resp.status_code == 422


def test_document_source_requires_audience(client, monkeypatch):
    presigned = "https://minio.example/kb/signed"
    monkeypatch.setattr(
        "services.infra.s3_client.get_s3_presign_client",
        lambda: SimpleNamespace(generate_presigned_url=lambda *a, **k: presigned),
    )
    scope_id = _seed_scope()
    key = kb_object_key(TENANT, "docuid01", "quydinh.pdf")
    doc = _seed_document(scope_id, audience=[{"kind": "group", "value": "finance.approver"}],
                         object_key=key)

    allowed = client.get(f"/kb/documents/{doc['document_id']}/source", headers=_hdr(READER))
    assert allowed.status_code == 200
    assert allowed.json()["url"] == presigned
    assert allowed.json()["expires_in"] > 0

    # Outside the audience ⇒ 404 (not 403): the endpoint must not confirm the
    # document exists to someone who may not read it (R-03 fail-closed).
    denied = client.get(f"/kb/documents/{doc['document_id']}/source",
                        headers=_hdr(OTHER_READER))
    assert denied.status_code == 404


def test_document_source_404_without_an_object_key(client):
    scope_id = _seed_scope()
    doc = _seed_document(scope_id)
    assert client.get(f"/kb/documents/{doc['document_id']}/source",
                      headers=_hdr(READER)).status_code == 404


# ── ingest workflow wiring ───────────────────────────────────────────────────


def test_workflow_activity_name_matches_the_registered_activity():
    from services.runtime.activities.kb_ingest import KB_INGEST_ACTIVITY
    from services.runtime.kb_ingest_workflow import (
        KB_INGEST_ACTIVITY_NAME,
        KB_INGEST_WORKFLOWS,
        KbIngestWorkflow,
    )

    assert KB_INGEST_ACTIVITY_NAME == KB_INGEST_ACTIVITY
    assert KB_INGEST_WORKFLOWS == [KbIngestWorkflow]


def test_workflow_is_registered_in_the_worker():
    from pathlib import Path

    source = Path("services/runtime/worker.py").read_text(encoding="utf-8")
    assert "from .kb_ingest_workflow import KB_INGEST_WORKFLOWS" in source
    assert "*KB_INGEST_WORKFLOWS" in source


def test_kb_permissions_are_declared():
    from services.api.permissions import PERMISSIONS

    assert "kb.read" in PERMISSIONS and "kb.admin" in PERMISSIONS
    assert PERMISSIONS["kb.read"].default_roles  # non-empty ⇒ not a dead gate
    assert "platform.admin" in PERMISSIONS["kb.admin"].default_roles


def test_upload_accepts_a_vietnamese_file_name_and_keeps_it_as_title(client, upload_env):
    """Real HR files are named "Quy định (đã ký số).pdf" — that is not an attack."""
    scope_id = _seed_scope()
    resp = _upload(client, filename="Quy định ứng xử_final(đã ký số).pdf",
                   data={"scope_ids": json.dumps([scope_id])})
    assert resp.status_code in (200, 201, 202), resp.text
    assert upload_env.temporal.started


def test_upload_rejects_a_hidden_file_name(client, upload_env):
    scope_id = _seed_scope()
    resp = _upload(client, filename=".env.pdf", data={"scope_ids": json.dumps([scope_id])})
    assert resp.status_code == 422
