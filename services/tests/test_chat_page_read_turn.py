"""The Cowork ``attachment`` turn through the Intent Gateway (spec
cowork-sheet-row-enrich, Stage 2b H2): which plan the gateway picks for an attached
sheet, and the cards the turn streams.

REAL: Postgres (confirmation rows, intent audit, site grants), the gateway S0–S7, the
card validator, ``sheet_profile``. Doubles: the H1 planner (``ai/page_read_plan`` —
written in parallel; the fake honours its published contract), the object-store
client, the guard verdict and the KB cascade (no model in this lane).
"""
from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from types import ModuleType, SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_chat_gateway as routes
from services.api.auth import Principal
from services.api.error_handlers import register_error_handlers
from services.runtime import chat_attachments_store as store_mod
from services.runtime.ai import chat_card_schema, surface_cowork
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent import sheet_page_read

from ._object_store_fixture import InMemoryS3

TENANT = "fptshop"
OWNER = "finance.lead"
CONV = "conv_5e1a0c77"
ORIGIN = "https://news.example.com"
CSV = (b"Link,Reaction,Comment\n"
       b"https://news.example.com/p/1,10,2\n"
       b"https://news.example.com/p/2,,\n"
       b"https://news.example.com/p/3,7,1\n")


# ── doubles ──────────────────────────────────────────────────────────────────

class PermissionRequired(Exception):
    def __init__(self, origin: str):
        super().__init__(origin)
        self.origin = origin


def _proposal(attachment_id: str, filename: str) -> SimpleNamespace:
    return SimpleNamespace(
        proposal_id="prp_0123456789abcdef", profile_id="news-post", origin=ORIGIN,
        link_column="Link", sheet=None, row_count=3,
        targets=[{"field": "reactions", "header": "Reaction", "label": "Lượt reaction"},
                 {"field": "comments", "header": "Comment", "label": "Lượt comment"}],
        sheet_preview={
            "card": "sheet_preview", "attachment_id": attachment_id, "filename": filename,
            "sheet": None, "sheets": [], "row_count": 3,
            "columns": [{"name": "Link", "kind": "url", "filled": 3},
                        {"name": "Reaction", "kind": "number", "filled": 2}],
            "link_column": "Link", "sample_rows": [["https://news.example.com/p/1", "10"]]},
        work_plan={
            "card": "work_plan", "plan_id": "prp_0123456789abcdef",
            "file": {"attachment_id": attachment_id, "filename": filename, "sheet": None,
                     "rows": 3, "link_column": "Link",
                     "hosts": [{"host": "news.example.com", "count": 3}]},
            "steps": [{"step_key": "read_file", "text": "Em đọc file", "badge": "self",
                       "permission_level": "Q0"},
                      {"step_key": "read_pages", "text": "Mở từng link và đọc 2 số",
                       "badge": "permission", "permission_level": "Q1", "origin": ORIGIN}],
            "readiness": {"ok": True, "missing": []}},
        plan_hash="sha256:proposal-a")


@pytest.fixture
def planner(monkeypatch) -> SimpleNamespace:
    """The H1 module double: ``propose`` / ``start`` / ``PermissionRequired``."""
    state = SimpleNamespace(propose_calls=[], start_calls=[], proposal="auto",
                            propose_error=None, grant=True)
    fake = ModuleType(sheet_page_read.PLANNER_MODULE)

    def propose(conn, *, tenant_id, user_sub, attachment, text):
        state.propose_calls.append({"tenant_id": tenant_id, "user_sub": user_sub,
                                    "attachment": attachment, "text": text})
        if state.propose_error is not None:
            raise state.propose_error
        if state.proposal == "auto":
            return _proposal(attachment["attachment_id"], attachment["filename"])
        return state.proposal

    def start(conn, *, principal, tenant_id, proposal_id):
        state.start_calls.append(proposal_id)
        if not state.grant:
            raise PermissionRequired(ORIGIN)
        return {"run_id": f"run_{len(state.start_calls)}", "workflow_id": "wf_pr_1"}

    fake.propose, fake.start, fake.PermissionRequired = propose, start, PermissionRequired
    monkeypatch.setitem(sys.modules, sheet_page_read.PLANNER_MODULE, fake)
    return state


@pytest.fixture
def guard(monkeypatch) -> SimpleNamespace:
    """Every input-guard call (surface door AND gateway S0) + every output-guard call."""
    from services.runtime.ai import guard as ai_guard

    state = SimpleNamespace(calls=[], action="allow")

    def _check_input(text, **kw):
        state.calls.append(text)
        return SimpleNamespace(action=state.action, category="x")

    monkeypatch.setattr(surface_cowork, "check_input", _check_input)
    monkeypatch.setattr(ai_guard, "check_input", _check_input)
    monkeypatch.setattr(surface_cowork, "check_output",
                        lambda *a, **k: SimpleNamespace(action="allow", category=""))
    return state


@pytest.fixture
def objects(monkeypatch) -> dict[str, bytes]:
    store: dict[str, bytes] = {}
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: "b")
    monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: InMemoryS3(store))
    return store


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


def _principal() -> Principal:
    return Principal(username=OWNER, email="", name=OWNER,
                     roles=["finance.operator", "finance.tax_lead"], groups=[],
                     kind="human", tenant_id=TENANT)


@pytest.fixture
def client(monkeypatch, intent_db) -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router)
    for route in routes.router.routes:
        for dependency in route.dependant.dependencies:
            if dependency.call is not routes.bearer:
                app.dependency_overrides[dependency.call] = _principal

    @contextmanager
    def _cm():
        yield intent_db

    monkeypatch.setattr(routes, "_connection", lambda: _cm)
    monkeypatch.setattr("services.api._kb_db.kb_connection", _cm)
    return TestClient(app)


def _attach(conn, objects, *, filename="links.csv", body=CSV) -> str:
    key = f"tenants/{TENANT}/uploads/up_1/{filename}"
    objects[f"b/{key}"] = body
    return store_mod.create(conn, tenant_id=TENANT, user_sub=OWNER, conversation_id=CONV,
                            object_key=key, filename=filename, size_bytes=len(body),
                            sha256="ab" * 32)


def _post(client, attachment_id, *, text=None, turn="turn_s1"):
    message = {"kind": "attachment", "attachment_id": attachment_id}
    if text is not None:
        message["text"] = text
    return client.post("/chat", json={"surface": "cowork", "conversation_id": CONV,
                                      "turn_id": turn, "message": message})


def _parts(res) -> list[dict]:
    return [json.loads(line[6:]) for line in res.text.splitlines()
            if line.startswith("data: ") and line[6:] != "[DONE]"]


def _cards(res) -> list[dict]:
    return [p["data"] for p in _parts(res) if p["type"] == "data-chat_card"]


def _text(res) -> str:
    return "".join(p["delta"] for p in _parts(res) if p["type"] == "text-delta")


def _grant(conn, origin=ORIGIN) -> None:
    from services.runtime.devices import site_grants

    site_grants.grant(sheet_page_read._conn_door(), conn, tenant_id=TENANT,
                      user_sub=OWNER, origin=origin)


def _pending(conn, turn="turn_s1") -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, input_fields FROM human_tasks WHERE task_type='chat_confirm' "
                    "AND status='pending' AND input_fields @> %s::jsonb",
                    (json.dumps([{"turn_id": turn}]),))
        return [dict(r) for r in cur.fetchall()]


# ── applicable attachment ────────────────────────────────────────────────────

def test_an_applicable_sheet_streams_preview_plan_confirm_and_asks_for_the_site(
        client, intent_db, planner, guard, objects):
    attachment_id = _attach(intent_db, objects)
    res = _post(client, attachment_id, text="cập nhật số reaction, comment cho các link")
    assert res.status_code == 200, res.text
    assert "error" not in [p["type"] for p in _parts(res)]
    cards = _cards(res)
    assert [c["card"] for c in cards] == [
        "thinking", "sheet_preview", "work_plan", "confirm", "permission_request"]
    for card in cards:
        chat_card_schema.validate_card(card)
    plan, confirm, ask = cards[2], cards[3], cards[4]
    # The Run click is a normal confirm: of_turn = work_plan.plan_id, same plan_hash.
    assert plan["plan_id"] == confirm["turn_id"] == "turn_s1"
    assert plan["plan_hash"] == confirm["plan_hash"]
    assert confirm["effects"] == "write" and confirm["confirm_label"] == "Chạy"
    assert {r["label"]: r["value"] for r in confirm["rows"]}["Số dòng"] == "3"
    assert (ask["level"], ask["scope"], ask["origin"]) == ("Q1", "read", ORIGIN)
    assert "news.example.com" in _text(res) and "dòng" in _text(res)
    (parked,) = _pending(intent_db)
    entry = parked["input_fields"][0]
    assert entry["kind"] == "sheet_page_read"
    assert entry["target"] == "sheet_read:prp_0123456789abcdef"
    assert entry["params"] == {"attachment_id": attachment_id,
                               "proposal_hash": "sha256:proposal-a"}
    assert entry["plan_hash"] == plan["plan_hash"]
    (call,) = planner.propose_calls
    assert call["text"] == "cập nhật số reaction, comment cho các link"
    assert call["attachment"]["attachment_id"] == attachment_id
    with intent_db.cursor() as cur:      # S7: the gateway audited the turn
        cur.execute("SELECT kind, target, decision FROM intent_event WHERE turn_id=%s",
                    ("turn_s1",))
        assert dict(cur.fetchone()) == {"kind": "sheet_page_read",
                                        "target": "sheet_read:prp_0123456789abcdef",
                                        "decision": "route"}


def test_a_person_who_already_allowed_the_site_is_not_asked_again(
        client, intent_db, planner, guard, objects):
    """RED when the permission branch asks regardless of the grant (or never asks —
    see the test above)."""
    _grant(intent_db)
    res = _post(client, _attach(intent_db, objects))
    kinds = [c["card"] for c in _cards(res)]
    assert kinds == ["thinking", "sheet_preview", "work_plan", "confirm"]
    assert "cho phép" not in _text(res)


def test_a_file_only_turn_is_offered_the_plan_too(client, intent_db, planner, guard, objects):
    res = _post(client, _attach(intent_db, objects))
    assert "work_plan" in [c["card"] for c in _cards(res)]
    assert planner.propose_calls[0]["text"] is None


# ── not applicable ───────────────────────────────────────────────────────────

def test_a_file_with_nothing_to_propose_gets_a_preview_and_a_suggestion(
        client, intent_db, planner, guard, objects):
    planner.proposal = None
    res = _post(client, _attach(intent_db, objects))
    cards = _cards(res)
    assert [c["card"] for c in cards] == ["thinking", "sheet_preview", "next_steps"]
    preview, chips = cards[1], cards[2]
    assert (preview["row_count"], preview["link_column"]) == (3, "Link")
    assert [c["kind"] for c in preview["columns"]] == ["url", "number", "number"]
    assert chips["turn_id"] == "turn_s1" and chips["options"][0]["id"] == "teach"
    assert _text(res).startswith("Dạ, em đã xem file links.csv: 3 dòng")
    assert _pending(intent_db) == []
    with intent_db.cursor() as cur:
        cur.execute("SELECT decision FROM intent_event WHERE turn_id=%s", ("turn_s1",))
        assert cur.fetchone()["decision"] == "clarify"


def test_a_question_about_the_file_keeps_normal_routing(
        client, intent_db, planner, guard, objects, monkeypatch):
    """No proposal is even attempted; the gateway routes the question (here: the KB
    fallback) and the turn shows the file's preview first."""
    monkeypatch.setattr(surface_cowork, "_kb_answer",
                        lambda conn, **kw: ("Dạ, theo quy định …", "answered", []))
    res = _post(client, _attach(intent_db, objects), text="File này có bao nhiêu dòng?")
    assert planner.propose_calls == []
    kinds = [c["card"] for c in _cards(res)]
    assert kinds[:2] == ["thinking", "sheet_preview"] and "work_plan" not in kinds
    assert _text(res) == "Dạ, theo quy định …"


def test_an_unreadable_file_is_said_in_plain_words(client, intent_db, planner, guard, objects):
    from services.runtime.sheet_profile import WorkbookUnsupportedError

    planner.propose_error = WorkbookUnsupportedError("file có macro (.xlsm) — chỉ hỗ trợ .xlsx")
    res = _post(client, _attach(intent_db, objects, filename="links.xlsx", body=b"zz"))
    assert [c["card"] for c in _cards(res)] == ["thinking"]
    assert _text(res) == ("Em chưa đọc được file links.xlsx: file có macro (.xlsm) — "
                          "chỉ hỗ trợ .xlsx.")
    assert "error" not in [p["type"] for p in _parts(res)]


def test_a_broken_file_with_nothing_proposed_is_plain_words_too(
        client, intent_db, planner, guard, objects):
    planner.proposal = None
    res = _post(client, _attach(intent_db, objects, filename="links.xlsx", body=b"not a zip"))
    text = _text(res)
    assert text.startswith("Em chưa đọc được file links.xlsx")
    assert "workbook_unsupported" not in text and "Error" not in text


# ── guard ────────────────────────────────────────────────────────────────────

def test_a_refused_turn_never_reaches_the_proposal(client, intent_db, planner, guard, objects):
    guard.action = "block"
    res = _post(client, _attach(intent_db, objects), text="x")
    assert [c["card"] for c in _cards(res)] == ["held"]
    assert planner.propose_calls == [] and _pending(intent_db) == []


def test_the_gateway_judges_the_same_string_as_the_surface_door(
        client, intent_db, planner, guard, objects):
    _post(client, _attach(intent_db, objects), text="cập nhật số")
    assert guard.calls == ["links.csv\ncập nhật số", "links.csv\ncập nhật số"]


# ── gateway unit ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("request_text, other", [
    ("", False),
    ("cập nhật lượt reaction cho các link", False),
    ("cập nhật giúp em được không?", False),
    ("file này có bao nhiêu dòng?", True),
    ("làm thế nào để đọc file này", True),
])
def test_what_counts_as_asking_something_else(request_text, other):
    assert intent_gateway._asks_something_else(request_text) is other


def test_a_pinned_label_ignores_the_context(intent_db):
    called = []
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=_principal(), surface="cowork", text="x", tenant_id=TENANT,
        chosen_label="teach", context=intent_gateway.TurnContext(
            propose=lambda: called.append(1), request=""))
    assert called == [] and outcome.plan.kind == "teach"


def test_a_sheet_label_cannot_be_forged_through_a_chip(intent_db):
    """The label is allowed only for the turn whose context offered it."""
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=_principal(), surface="cowork", text="x", tenant_id=TENANT,
        chosen_label="sheet_read:prp_0123456789abcdef")
    assert outcome.outcome == intent_gateway.OUTCOME_BLOCKED
    assert outcome.reason == "target_not_allowed"
