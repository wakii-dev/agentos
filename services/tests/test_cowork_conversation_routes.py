"""Spec cowork-chat-sessions H1 §2 + §4 over HTTP, on real Postgres.

* the five routes: paths (no ``/api``), permission gate, owner-only 404, cursor errors,
  and every 200 body validated against ``contracts/openapi/agentos-core.yaml``;
* ``GET /cowork/my-work``: runs (scoped like ``GET /runs``) + teach sessions merged,
  filters, paging, human titles (never ids), the conversation that started an item;
* the ``POST /chat`` write path: frames stored as turns + links, ``thinking`` never stored,
  a storage failure does not break the streamed turn.
"""
from __future__ import annotations

import json
import pathlib

import jsonschema
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_chat_gateway as chat_routes
from services.api import routes_cowork_conversations as routes
from services.api.auth import Principal
from services.api.error_handlers import register_error_handlers
from services.runtime import cowork_conversation_store as store
from services.runtime import cowork_my_work
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import surface_cowork

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER = "someone.else"
CID = "conv_0123456789ab"
_SPEC = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2]
                        / "contracts/openapi/agentos-core.yaml").read_text())
_DEFS = json.loads(json.dumps(_SPEC["components"]["schemas"])
                   .replace("#/components/schemas/", "#/$defs/"))


def _valid(body: dict, schema: str) -> dict:
    jsonschema.validate(body, {**_DEFS[schema], "$defs": _DEFS})
    return body


def _principal(username: str = OWNER) -> Principal:
    return Principal(username=username, email="", name="Lead",
                     roles=["finance.operator", "finance.tax_lead"], groups=[],
                     kind="human", tenant_id=TENANT)


def _app(router, who: dict) -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(router)
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            if dependency.call is chat_routes.bearer:
                continue
            app.dependency_overrides[dependency.call] = lambda: _principal(who["user"])
    return app


@pytest.fixture
def who() -> dict:
    return {"user": OWNER}


@pytest.fixture
def client(pg_store, monkeypatch, who) -> TestClient:
    monkeypatch.setattr(routes, "_connection", lambda: pg_store._conn)
    return TestClient(_app(routes.router, who))


def _record(pg_store, cid=CID, owner=OWNER, user="Cập nhật 5 link TikTok", cards_=()):
    with pg_store._conn() as conn:
        return store.record_exchange(conn, tenant_id=TENANT, owner_id=owner,
                                     conversation_id=cid, user_text=user,
                                     assistant_text="Dạ.", cards=cards_)


# ── surface ──────────────────────────────────────────────────────────────────

def test_paths_methods_no_api_prefix_and_a_permission_gate():
    paths = {(r.path, m) for r in routes.router.routes for m in r.methods}
    assert paths == {("/cowork/conversations", "GET"),
                     ("/cowork/conversations/{conversation_id}", "GET"),
                     ("/cowork/conversations/{conversation_id}", "PATCH"),
                     ("/cowork/conversations/{conversation_id}/hide", "POST"),
                     ("/cowork/my-work", "GET")}
    for route in routes.router.routes:
        assert any("permission" in str(d.call).lower() for d in route.dependant.dependencies)
    from services.api.permissions import PERMISSIONS
    assert routes._PERMISSION in PERMISSIONS


def test_every_path_is_declared_in_the_contract():
    for route in routes.router.routes:
        for method in route.methods:
            assert method.lower() in _SPEC["paths"][route.path], (route.path, method)


# ── conversations ────────────────────────────────────────────────────────────

def test_list_get_rename_hide_round_trip(client, pg_store):
    _record(pg_store, cards_=[cards.run_status(run_id="run_1", workflow_id="wf_1",
                                               phase="running", steps_total=1)])
    page = _valid(client.get("/cowork/conversations").json(), "CoworkConversationPage")
    assert [c["conversation_id"] for c in page["conversations"]] == [CID]
    detail = _valid(client.get(f"/cowork/conversations/{CID}").json(),
                    "CoworkConversationDetail")
    assert detail["conversation"]["title"] == "Cập nhật 5 link TikTok"
    assert [(t["role"], t["seq"]) for t in detail["turns"]] == [("user", 1), ("assistant", 2)]
    assert detail["turns"][1]["cards"][0]["card"] == "run_status"
    renamed = client.patch(f"/cowork/conversations/{CID}", json={"title": "Việc TikTok"})
    _valid(renamed.json(), "CoworkConversationRenamed")
    assert renamed.json()["conversation"]["title"] == "Việc TikTok"
    hidden = _valid(client.post(f"/cowork/conversations/{CID}/hide").json(),
                    "CoworkConversationHidden")
    assert hidden["changed"] is True
    assert client.post(f"/cowork/conversations/{CID}/hide").json()["changed"] is False
    assert client.get("/cowork/conversations").json()["conversations"] == []
    assert client.get(f"/cowork/conversations/{CID}").status_code == 404


@pytest.mark.parametrize("call", [
    lambda c: c.get(f"/cowork/conversations/{CID}"),
    lambda c: c.patch(f"/cowork/conversations/{CID}", json={"title": "x"}),
    lambda c: c.post(f"/cowork/conversations/{CID}/hide"),
    lambda c: c.get("/cowork/conversations/conv_ffffffffffff"),
    lambda c: c.get("/cowork/conversations/not-an-id"),
])
def test_someone_elses_or_an_unknown_thread_is_404(client, pg_store, who, call):
    _record(pg_store)
    who["user"] = OTHER
    response = call(client)
    assert response.status_code == 404, response.text
    assert "CONVERSATION_NOT_FOUND" in response.text
    assert client.get("/cowork/conversations").json()["conversations"] == []


def test_rename_validates_the_title(client, pg_store):
    _record(pg_store)
    for title in ("", "   ", "x" * 121):
        assert client.patch(f"/cowork/conversations/{CID}",
                            json={"title": title}).status_code == 422


def test_cursor_and_offset_errors_are_400(client):
    assert client.get("/cowork/conversations?cursor=garbage").status_code == 400
    assert client.get("/cowork/conversations?offset=10").status_code == 400
    assert client.get("/cowork/my-work?cursor=garbage").status_code == 400
    assert client.get("/cowork/my-work?filter=everything").status_code == 422


def test_turn_paging_walks_back_with_before(client, pg_store):
    for i in range(3):
        _record(pg_store, user=f"q{i}")
    first = client.get(f"/cowork/conversations/{CID}?limit=4").json()
    assert [t["seq"] for t in first["turns"]] == [3, 4, 5, 6] and first["has_more"]
    older = client.get(f"/cowork/conversations/{CID}?limit=4&before=3").json()
    assert [t["seq"] for t in older["turns"]] == [1, 2] and not older["has_more"]


# ── my work ──────────────────────────────────────────────────────────────────

def _seed_work(pg_store) -> None:
    with pg_store._conn() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, owner_sub) VALUES "
                    "('wf_named', %s, 'Cập nhật chỉ số – links', %s), "
                    "('wf_eph_1a2b3c', %s, 'wf_eph_1a2b3c', %s), "
                    "('wf_sched', %s, 'Báo cáo tuần', %s)",
                    (TENANT, OWNER, TENANT, OWNER, TENANT, OWNER))
        cur.execute(
            "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, started_at, "
            "finished_at) VALUES "
            "('run_a', %(t)s, 'wf_named', 'running', %(o)s, '2026-10-25T10:00Z', NULL), "
            "('run_b', %(t)s, 'wf_eph_1a2b3c', 'succeeded', %(o)s, '2026-10-25T09:00Z', "
            "  '2026-10-25T09:05Z'), "
            "('run_c', %(t)s, 'wf_named', 'awaiting_approval', %(o)s, '2026-10-25T08:00Z', NULL), "
            "('run_d', %(t)s, 'wf_sched', 'failed', 'scheduler', '2026-10-25T07:00Z', "
            "  '2026-10-25T07:01Z'), "
            "('run_x', %(t)s, 'wf_named', 'running', %(x)s, '2026-10-25T11:00Z', NULL), "
            "('run_y', 'longchau', 'wf_named', 'running', %(o)s, '2026-10-25T11:30Z', NULL)",
            {"t": TENANT, "o": OWNER, "x": OTHER})
        cur.execute(
            "INSERT INTO team_sessions (id, tenant_id, data, created_at, updated_at) VALUES "
            "('ts_1', %(t)s, %(d1)s, '2026-10-25T09:30Z', '2026-10-25T09:40Z'), "
            "('ts_2', %(t)s, %(d2)s, '2026-10-25T06:00Z', '2026-10-25T06:30Z'), "
            "('ts_3', %(t)s, %(d3)s, '2026-10-25T12:00Z', '2026-10-25T12:00Z')",
            {"t": TENANT,
             "d1": json.dumps({"owner": OWNER, "name": "Dạy việc đối soát", "status": "draft"}),
             "d2": json.dumps({"owner": OWNER, "name": "", "status": "activated"}),
             "d3": json.dumps({"owner": OTHER, "name": "Không phải của tôi"})})
        cur.execute("INSERT INTO workflows (id, tenant_id, name, activated_by_session, status) "
                    "VALUES ('wf_from_ts2', %s, 'Quy trình đã kích hoạt', 'ts_2', 'published')",
                    (TENANT,))


def test_my_work_merges_runs_and_teach_newest_first_with_human_titles(client, pg_store):
    _seed_work(pg_store)
    _record(pg_store, cards_=[cards.run_status(run_id="run_a", workflow_id="wf_named",
                                               phase="running", steps_total=1)])
    body = _valid(client.get("/cowork/my-work").json(), "CoworkMyWorkPage")
    items = [(i["kind"], i["id"], i["status"]) for i in body["items"]]
    assert items == [("run", "run_a", "running"), ("teach", "ts_1", "needs_me"),
                     ("run", "run_b", "done"), ("run", "run_c", "needs_me"),
                     ("run", "run_d", "failed"), ("teach", "ts_2", "done")]
    titles = {i["id"]: i["title"] for i in body["items"]}
    assert titles["run_a"] == "Cập nhật chỉ số – links"
    assert titles["run_b"].startswith("Việc đã chạy lúc ")      # the name was an id
    assert titles["ts_1"] == "Dạy việc đối soát"
    assert titles["ts_2"] == "Quy trình đã kích hoạt"
    assert not any(cowork_my_work.looks_like_id(t) for t in titles.values())
    links = {i["id"]: i["conversation_id"] for i in body["items"]}
    assert links["run_a"] == CID and links["run_b"] is None


@pytest.mark.parametrize("filter_,expected", [
    ("running", ["run_a"]), ("needs_me", ["ts_1", "run_c"]),
    ("done", ["run_b", "ts_2"]), ("failed", ["run_d"]),
])
def test_my_work_filters(client, pg_store, filter_, expected):
    _seed_work(pg_store)
    body = client.get(f"/cowork/my-work?filter={filter_}").json()
    assert [i["id"] for i in body["items"]] == expected


def test_my_work_pages_with_a_cursor(client, pg_store):
    _seed_work(pg_store)
    seen, cursor = [], None
    while True:
        body = client.get("/cowork/my-work?limit=4" + (f"&cursor={cursor}" if cursor else ""))
        page = body.json()
        seen += [i["id"] for i in page["items"]]
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    assert seen == ["run_a", "ts_1", "run_b", "run_c", "run_d", "ts_2"]


@pytest.mark.parametrize("name,id_like", [
    ("wf_eph_1a2b3c", True), ("run_d97bb0", True), ("3f2a9c1b7d", True),
    ("123e4567-e89b-12d3-a456-426614174000", True), ("sales_reporting", False),
    ("Báo cáo tuần", False), ("Q3_2024", False),
])
def test_the_id_shape_rule(name, id_like):
    assert cowork_my_work.looks_like_id(name) is id_like


# ── POST /chat write path ────────────────────────────────────────────────────

@pytest.fixture
def chat_client(pg_store, monkeypatch, who) -> TestClient:
    monkeypatch.setattr(chat_routes, "_connection", lambda: pg_store._conn)
    monkeypatch.setattr(chat_routes, "_today",
                        lambda tenant_id: __import__("datetime").date(2026, 10, 25))
    return TestClient(_app(chat_routes.router, who))


def _fake_turn(monkeypatch, seen: list) -> None:
    def run_turn(conn, **kw):
        seen.append(kw.get("conversation_id"))
        teach = cards.next_steps([{"id": "/workflows/new/ts_77", "kind": "link",
                                   "label": "Mở phiên Dạy việc"}])
        return surface_cowork.TurnResult("turn_1", text="Dạ, em đã mở phiên Dạy việc.",
                                         cards=(teach,))
    monkeypatch.setattr(surface_cowork, "run_turn", run_turn)


def _chat(chat_client, text="Dạy em cách đối soát"):
    return chat_client.post("/chat", json={"surface": "cowork", "conversation_id": CID,
                                           "message": {"kind": "text", "text": text}})


def test_a_chat_turn_is_stored_with_its_links_and_never_its_thinking(
        chat_client, pg_store, monkeypatch):
    seen: list = []
    _fake_turn(monkeypatch, seen)
    response = _chat(chat_client)
    assert response.status_code == 200 and "data: [DONE]" in response.text
    assert '"card": "thinking"' in response.text          # streamed …
    assert seen == [CID]                                   # thread id reaches run_turn (KB)
    with pg_store._conn() as conn:
        page = store.turns_page(conn, tenant_id=TENANT, conversation_id=CID)
        with conn.cursor() as cur:
            cur.execute("SELECT kind, ref_id FROM cowork_conversation_links")
            links = [tuple(r.values()) for r in cur.fetchall()]
    turns = page["turns"]
    assert [(t["role"], t["text"]) for t in turns] == [
        ("user", "Dạy em cách đối soát"), ("assistant", "Dạ, em đã mở phiên Dạy việc.")]
    assert [c["card"] for c in turns[1]["cards"]] == ["next_steps"]   # … never stored
    assert links == [("teach", "ts_77")]


def test_a_storage_failure_does_not_break_the_chat_turn(chat_client, monkeypatch):
    _fake_turn(monkeypatch, [])

    def boom(*a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(store, "record_exchange", boom)
    before = store.TRANSCRIPT_WRITES.labels(outcome="failed")._value.get()
    response = _chat(chat_client)
    assert response.status_code == 200
    assert "Dạ, em đã mở phiên Dạy việc." in response.text and "data: [DONE]" in response.text
    assert store.TRANSCRIPT_WRITES.labels(outcome="failed")._value.get() == before + 1


def test_another_owner_cannot_write_into_a_thread(chat_client, pg_store, monkeypatch, who):
    _record(pg_store)
    _fake_turn(monkeypatch, [])
    who["user"] = OTHER
    assert _chat(chat_client, "chen ngang").status_code == 200
    with pg_store._conn() as conn:
        assert len(store.turns_page(conn, tenant_id=TENANT, conversation_id=CID)["turns"]) == 2


def test_a_form_answer_stores_the_card_it_answers_and_get_returns_it(
        chat_client, client, pg_store, monkeypatch):
    """The answer link is data (``answers_turn_id`` = the message's ``of_turn``), never
    guessed from the stored words — a reopened thread re-links it to its task block."""
    _fake_turn(monkeypatch, [])
    _chat(chat_client, "Xin nghỉ phép")
    response = chat_client.post("/chat", json={
        "surface": "cowork", "conversation_id": CID,
        "message": {"kind": "form", "of_turn": "turn_form_1",
                    "form_id": "workflow:wf_leave_request", "values": {"days": 1}}})
    assert response.status_code == 200
    detail = _valid(client.get(f"/cowork/conversations/{CID}").json(),
                    "CoworkConversationDetail")
    assert [(t["role"], t["answers_turn_id"]) for t in detail["turns"]] == [
        ("user", None), ("assistant", None), ("user", "turn_form_1"), ("assistant", None)]


@pytest.mark.parametrize(("decision", "stored"), [("approve", "Đồng ý"), ("cancel", "Thôi")])
def test_an_answered_confirm_card_is_stored_in_the_words_cowork_reads_back(decision, stored):
    """``apps/cowork/src/ui/restoreTurns.ts::STORED_DECISION`` tells from them which answer the
    card got (#3300): another wording would bring its buttons back."""
    from types import SimpleNamespace

    from services.api._cowork_transcript import answers_turn_id, user_text

    message = SimpleNamespace(kind="confirm", decision=decision, of_turn="turn_1")
    assert (user_text(message), answers_turn_id(message)) == (stored, "turn_1")
