"""Portal Tím through the ONE Intent Gateway — ``POST /kb/chat`` + ``/kb/chat/confirm``.

Spec tax-reconciliation-onboarding T-1 / R-1. Before this change ``/kb/chat`` went
straight to the KB cascade, so every test below that expects a card is RED when
``_prepare_turn`` stops calling ``_intent_chat.portal_turn``.

Real app + real per-test PostgreSQL clone + dev tokens (same posture as
``test_kb_routes.py``). Two seams are doubled, both at the boundary the code
already exposes: the decision tier (``intent.decision.choose_label`` /
``wants_action`` — a model endpoint) and the run start
(``start_confirmed_plan`` — Temporal). The KB cascade is replaced by a stub only
where the test's claim is "this turn is handed to the KB", so no LLM is called.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_chat_intent
from services.api._kb_chat_contract import DONE_FIELDS
from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.intent import decision as t1
from services.runtime.intent import stage_b
from services.runtime.intent import examples

USER = "finance.lead"
TENANT = "fptshop"
WF = "wf_bank_recon_portal"
WF_NAME = "Đối soát sao kê ngân hàng"


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_ambient_mock(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)


@pytest.fixture()
def workflow():
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', '{\"inputs\": [], \"steps\": [{\"id\": \"a\"}]}'"
                "::jsonb) ON CONFLICT (id) DO NOTHING",
                (WF, TENANT, WF_NAME, "Đối chiếu sao kê với sổ thu chi.", USER))
        conn.commit()
        examples.refresh_workflow_examples(conn, tenant_id=TENANT, workflow_id=WF)
    return WF


@pytest.fixture()
def decision_tier(monkeypatch):
    """T1 double: picks ``choose`` (or the top option); Noul answers ``noul``."""
    state = {"choose": None, "noul": None, "noul_calls": 0}

    def _choose(**kw):
        options = kw["options"]
        label = state["choose"] or next(iter(options.values()))
        return t1.T1Choice(label=label, probs={label: 0.95}, raw_mass=0.99,
                           calibrated=True, model="double", latency_ms=1.0,
                           symbol_map=dict(options))

    def _noul(**kw):
        state["noul_calls"] += 1
        return state["noul"]

    monkeypatch.setattr(t1, "choose_label", _choose)
    monkeypatch.setattr(t1, "wants_action", _noul)
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: True)  # a deployed tier (R-0)
    # … switched on for the tenant (intent.decision_enabled, T-21; default off)
    from services.runtime.intent import config as intent_config_
    monkeypatch.setattr(intent_config_, "DEFAULT_DECISION_ENABLED", True)
    return state


@pytest.fixture()
def kb_stub(monkeypatch):
    """The unchanged KB cascade, stubbed: records that the turn reached it."""
    from services.runtime.ai import kb_answer

    seen: list[str] = []

    def _run_kb_turn(conn, **kw):
        seen.append(kw["question"])
        yield {"event": "done", "data": {"reply": "kb", "verdict": "answered",
                                         "tier": "T2", "turn_id": kw["turn_id"],
                                         "conversation_id": kw["conversation_id"]}}

    monkeypatch.setattr(kb_answer, "run_kb_turn", _run_kb_turn)
    return seen


def _hdr(username: str = USER) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _done(response) -> dict:
    assert response.status_code == 200, response.text
    frames = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        frames.append((lines.get("event"), json.loads(lines.get("data", "null"))))
    assert frames[-1][0] == "done"
    return frames[-1][1]


def _ask(client, text, **extra):
    return _done(client.post("/kb/chat", headers=_hdr(), json={"message": text, **extra}))


def test_run_command_returns_a_confirm_card_not_a_kb_answer(
        client, workflow, decision_tier, kb_stub):
    """"chạy quy trình <existing workflow>" ⇒ confirm card (R-1). RED when the
    Portal bypasses the gateway (it became a policy lookup — gap G-1)."""
    decision_tier["choose"] = f"workflow:{WF}"
    done = _ask(client, "chạy quy trình đối soát sao kê ngân hàng")
    assert set(done) == set(DONE_FIELDS)
    assert done["tier"] == "intent" and done["verdict"] == "answered"
    assert done["intent"] == f"workflow:{WF}"
    assert done["message_id"] is None
    (card,) = done["cards"]
    assert card["card"] == "confirm" and card["plan_hash"].startswith("sha256:")
    assert kb_stub == []
    assert decision_tier["noul_calls"] == 0


def test_confirm_starts_the_run_once_and_a_retry_replays_it(
        client, workflow, decision_tier, monkeypatch):
    decision_tier["choose"] = f"workflow:{WF}"
    done = _ask(client, "chạy quy trình đối soát sao kê ngân hàng")
    card = done["cards"][0]
    started: list[str] = []

    async def _start(p, tenant_id, prepared, *, principal_token=None):
        started.append(prepared["workflow_id"])
        return {"run_id": "run_portal_1", "store": None, "tenant_id": tenant_id}

    monkeypatch.setattr(routes_kb_chat_intent, "start_confirmed_plan", _start)
    body = {"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
            "decision": "approve"}
    headers = {**_hdr(), "Idempotency-Key": "idem-portal-1"}
    first = client.post("/kb/chat/confirm", headers=headers, json=body)
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["run_id"] == "run_portal_1" and data["run_path"] == "/runs/run_portal_1"
    assert data["card"]["card"] == "run_status" and data["card"]["workflow_id"] == WF
    again = client.post("/kb/chat/confirm", headers=headers, json=body)
    assert again.status_code == 200 and again.json()["data"]["run_id"] == "run_portal_1"
    assert started == [WF]                       # one effect, never two


def test_confirm_with_a_forged_hash_is_refused_and_starts_nothing(
        client, workflow, decision_tier, monkeypatch):
    decision_tier["choose"] = f"workflow:{WF}"
    card = _ask(client, "chạy quy trình đối soát sao kê ngân hàng")["cards"][0]
    monkeypatch.setattr(routes_kb_chat_intent, "start_confirmed_plan",
                        lambda *a, **k: pytest.fail("must not start"))
    response = client.post(
        "/kb/chat/confirm", headers={**_hdr(), "Idempotency-Key": "idem-2"},
        json={"turn_id": card["turn_id"], "plan_hash": "sha256:" + "0" * 64,
              "decision": "approve"})
    assert response.status_code == 409


def test_confirm_requires_an_idempotency_key(client):
    response = client.post("/kb/chat/confirm", headers=_hdr(),
                           json={"turn_id": "turn_x", "plan_hash": "sha256:abcdefgh",
                                 "decision": "approve"})
    assert response.status_code == 422


def test_how_question_about_the_workflow_stays_kb(
        client, workflow, decision_tier, kb_stub):
    """"quy trình <name> làm thế nào" ⇒ the KB cascade (false-run = 0)."""
    from services.runtime.intent import events, router

    question = "quy trình đối soát sao kê ngân hàng làm thế nào"
    with kb_connection() as conn:   # the workflow is the NEAREST neighbour on purpose
        events.upsert_example(conn, tenant_id=TENANT, label=f"workflow:{WF}",
                              text=question, embedding=router.embed(question))
    decision_tier["choose"], decision_tier["noul"] = f"workflow:{WF}", 0.1
    done = _ask(client, question)
    # the run is not separated from the KB reading (intent.effectful_margin), so the
    # KB answer is decided deterministically in Stage B — no mood readout is needed
    assert decision_tier["noul_calls"] == 0
    assert done["tier"] == "T2" and done["cards"] == []
    assert kb_stub == ["quy trình đối soát sao kê ngân hàng làm thế nào"]


def test_teach_phrase_opens_a_teach_session_and_links_it(client, workflow, kb_stub):
    done = _ask(client, "dạy em một quy trình mới")
    assert done["intent"] == "teach" and kb_stub == []
    (card,) = done["cards"]
    assert card["card"] == "next_steps" and card["options"][0]["kind"] == "link"
    path = card["options"][0]["id"]
    assert path.startswith("/workflows/new/ts_")
    from services.api.teams_session_store import get_teams_session_store

    session = get_teams_session_store().get(path.rsplit("/", 1)[1])
    assert session["owner"] == USER and session["tenant_id"] == TENANT
    assert session["typed_description"] == "dạy em một quy trình mới"


def test_progress_question_returns_the_latest_runs(client, workflow, kb_stub):
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status, "
                        "initiator) VALUES ('run_portal_s1', %s, %s, 'running', %s)",
                        (TENANT, WF, USER))
        conn.commit()
    done = _ask(client, "đối soát sao kê ngân hàng chạy tới đâu rồi")
    assert done["intent"] == f"status:{WF}" and kb_stub == []
    assert [c["card"] for c in done["cards"]] == ["run_status"]
    assert done["cards"][0]["run_id"] == "run_portal_s1"


def test_a_kb_question_is_handed_to_the_unchanged_cascade(client, workflow, kb_stub):
    """A turn the router labels ``kb:*`` reaches ``run_kb_turn`` untouched. The
    hash-mock embedder is not semantic, so the KB label is made the exact
    neighbour (the MEANING claim is the golden's, on the production embedder)."""
    from services.runtime.intent import events, router

    question = "nghỉ phép năm được bao nhiêu ngày"
    with kb_connection() as conn:
        events.upsert_example(conn, tenant_id=TENANT, label="kb:default",
                              text=question, embedding=router.embed(question))
    done = _ask(client, question)
    assert kb_stub == ["nghỉ phép năm được bao nhiêu ngày"]
    assert done["tier"] == "T2" and done["cards"] == []


def test_an_invalid_intent_label_is_a_422(client):
    response = client.post("/kb/chat", headers=_hdr(),
                           json={"message": "x", "intent_label": "drop table"})
    assert response.status_code == 422


def test_a_gateway_fault_degrades_to_the_kb_cascade(client, kb_stub, monkeypatch):
    from services.runtime.intent import gateway

    def _boom(*a, **k):
        raise RuntimeError("embedder down")

    monkeypatch.setattr(gateway, "gateway_turn", _boom)
    done = _ask(client, "chạy quy trình gì đó")
    assert done["tier"] == "T2" and kb_stub == ["chạy quy trình gì đó"]


def test_the_persons_bearer_reaches_the_gateway(client, kb_stub, monkeypatch):
    """A slot whose choices come from a read tool is loaded AS the person (R-4): the
    Portal turn must hand its bearer to the gateway. RED when ``/kb/chat`` drops it —
    on CI the leave-type list then failed with ``auth`` and the turn asked for every
    field again."""
    from services.runtime.intent import gateway

    seen: list[str | None] = []

    def _capture(*a, **k):
        seen.append(k.get("principal_token"))
        raise RuntimeError("stop after capture")  # degrades to the KB cascade

    monkeypatch.setattr(gateway, "gateway_turn", _capture)
    headers = _hdr()
    _done(client.post("/kb/chat", headers=headers, json={"message": "cho em xem các loại phép"}))
    assert seen == [headers["Authorization"].split(" ", 1)[1]]


# ── spec access-request-chat-self-service R-1 / R-2 / R-15 ───────────────────

WF_ACCESS = "wf_portal_access_request"
#: Generic definition (no SR-10.1 in code): a code read from the sentence, a username
#: the person must type, a hand-off input chat never shows (R-3).
ACCESS_INPUTS = [
    {"name": "ticket", "type": "string", "label": "Mã ticket", "required": True,
     "pattern": "^[A-Z][A-Z0-9]+-[0-9]+$"},
    {"name": "username", "type": "string", "label": "Tên đăng nhập", "required": True,
     "pattern": "^[A-Za-z][A-Za-z0-9._]{2,31}[0-9]$"},
    {"name": "w1_ticket", "type": "string", "label": "Ticket bàn giao",
     "required": False, "advanced": True, "handoff_only": True},
]
ASK_ACCESS = "chạy quy trình xin quyền cho ticket TADS-65703"


@pytest.fixture()
def no_quota(monkeypatch):
    """These tests post several turns in a row; the per-user quota is not their claim."""
    from services.api import rate_limit_redis

    monkeypatch.setattr(rate_limit_redis, "_quota_enabled", lambda: False)


@pytest.fixture()
def access_workflow(no_quota):
    definition = {"inputs": ACCESS_INPUTS, "steps": [{"id": "a"}]}
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
                (WF_ACCESS, TENANT, "Xin quyền hệ thống", "Xin quyền xem một ticket.",
                 USER, json.dumps(definition)))
        conn.commit()
        examples.refresh_workflow_examples(conn, tenant_id=TENANT, workflow_id=WF_ACCESS)
    return WF_ACCESS


def _submit(client, card, values, username=USER):
    return _done(client.post("/kb/chat", headers=_hdr(username), json={
        "message": card["title"],
        "form": {"of_turn": card["turn_id"], "form_id": card["form_id"],
                 "values": values}}))


def test_missing_inputs_return_the_in_chat_form_with_only_the_missing_field(
        client, access_workflow, decision_tier, kb_stub):
    """R-1 + R-2: the Portal answers a run that lacks inputs with the form card (only
    ``username`` — the ticket was read from the sentence, the hand-off input is never
    shown) plus the full-form link. RED when ``_missing_inputs`` returns only a link."""
    decision_tier["choose"] = f"workflow:{WF_ACCESS}"
    done = _ask(client, ASK_ACCESS)
    form, link = done["cards"]
    assert form["card"] == "form" and form["form_id"] == f"workflow:{WF_ACCESS}"
    assert [f["name"] for f in form["fields"]] == ["username"] and form["advanced"] == []
    assert link["options"] == [{"id": f"/workflows/{WF_ACCESS}", "kind": "link",
                                "label": "Mở biểu mẫu đầy đủ"}]
    assert "Tên đăng nhập" in done["reply"] and kb_stub == []


def test_a_valid_form_reaches_the_confirm_card_with_the_values_read_from_chat(
        client, access_workflow, decision_tier, kb_stub):
    """R-1: the submitted form goes back through the SAME gateway path; the ticket
    read from the first sentence is kept (the form never asked for it) and shown on
    the confirm card as read from the chat."""
    decision_tier["choose"] = f"workflow:{WF_ACCESS}"
    form = _ask(client, ASK_ACCESS)["cards"][0]
    done = _submit(client, form, {"username": "DatNM11"})
    (card,) = done["cards"]
    assert card["card"] == "confirm" and card["plan_hash"].startswith("sha256:")
    rows = {row["label"]: row["value"] for row in card["rows"]}
    assert rows["Tên đăng nhập"] == "DatNM11"
    ticket = next(label for label in rows if label.startswith("Mã ticket"))
    assert rows[ticket] == "TADS-65703" and ticket != "Mã ticket"   # flagged as read
    assert kb_stub == []


def test_a_value_breaking_its_pattern_shows_the_form_again_and_parks_nothing(
        client, access_workflow, decision_tier, kb_stub):
    decision_tier["choose"] = f"workflow:{WF_ACCESS}"
    form = _ask(client, ASK_ACCESS)["cards"][0]
    done = _submit(client, form, {"username": "x y!"})
    (again,) = [c for c in done["cards"] if c["card"] != "next_steps"]
    assert again["card"] == "form"
    (field,) = again["fields"]
    assert field["name"] == "username" and field["value"] == "x y!"
    assert "Tên đăng nhập" in field["note"]
    from services.runtime.ai import chat_confirm

    with kb_connection() as conn:   # nothing parked ⇒ nothing a "Đồng ý" could start
        assert chat_confirm.peek_confirmation(conn, tenant_id=TENANT, turn_id=done["turn_id"],
                                              principal_sub=USER) is None


def test_a_form_body_is_bounded_like_coworks_form_message(client, no_quota):
    response = client.post("/kb/chat", headers=_hdr(), json={
        "message": "x", "form": {"of_turn": "t", "form_id": "workflow:wf_x",
                                 "values": {f"k{i}": "v" for i in range(33)}}})
    assert response.status_code == 422
    bad_label = client.post("/kb/chat", headers=_hdr(), json={
        "message": "x", "form": {"of_turn": "t", "form_id": "not a label",
                                 "values": {}}})
    assert bad_label.status_code == 422


def test_a_person_without_a_run_role_is_not_offered_the_workflow(
        client, workflow, decision_tier, monkeypatch, no_quota):
    """B 2026-12-09 (spec kb-chat-intent-access, #2965) replaces R-15's held card: a
    baseline member (``tenant.member`` only) cannot run workflows, so the workflow is
    not even a candidate (``allowed_labels`` drops it) — no confirm card, nothing
    starts. RED when ``allowed_labels`` offers workflow labels without ``runs.trigger``."""
    from services.api.auth import SEED_USERS

    monkeypatch.setitem(SEED_USERS, "member.only", {
        "password": "demo", "email": "member.only@local", "name": "Member",
        "roles": [], "groups": ["/chains/fptshop"], "chain": "fptshop"})
    decision_tier["choose"] = f"workflow:{WF}"
    monkeypatch.setattr(routes_kb_chat_intent, "start_confirmed_plan",
                        lambda *a, **k: pytest.fail("must not start"))
    done = _done(client.post("/kb/chat", headers=_hdr("member.only"),
                             json={"message": "chạy quy trình đối soát sao kê ngân hàng"}))
    cards = done.get("cards") or []
    assert all(c.get("card") != "confirm" for c in cards), cards
    assert WF not in str(cards)


def _user_rows(conversation_id: str) -> list[str]:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT content FROM kb_message WHERE conversation_id = %s "
                        "AND role = 'user' ORDER BY created_at", (conversation_id,))
            return [r["content"] for r in cur.fetchall()]


def test_a_gateway_handled_turn_keeps_the_persons_message_once(
        client, workflow, decision_tier, kb_stub):
    """#2968 (B14): a turn the gateway answers with a card stored no user row, so the
    reopened conversation showed only the bot. RED when ``_prepare_turn`` does not open
    the conversation and write the person's row on the gateway branch."""
    decision_tier["choose"] = f"workflow:{WF}"
    done = _ask(client, "chạy quy trình đối soát sao kê ngân hàng")
    assert done["tier"] == "intent" and kb_stub == []
    conversation_id = done["conversation_id"]
    assert conversation_id
    assert _user_rows(conversation_id) == ["chạy quy trình đối soát sao kê ngân hàng"]
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT title, user_sub FROM kb_conversation WHERE id = %s",
                        (conversation_id,))
            row = cur.fetchone()
    assert row["title"] == "chạy quy trình đối soát sao kê ngân hàng"
    assert row["user_sub"] == USER
    # a second gateway turn in the same conversation adds exactly one more row
    done = _ask(client, "chạy quy trình đối soát sao kê ngân hàng tháng này",
                conversation_id=conversation_id)
    assert done["conversation_id"] == conversation_id
    assert len(_user_rows(conversation_id)) == 2


def test_a_kb_turn_still_writes_the_persons_message_once(client, workflow, monkeypatch):
    """The KB branch's row stays ``run_kb_turn``'s alone — no second write (#2968)."""
    from services.runtime.ai import kb_answer, kb_answer_store
    from services.runtime.intent import gateway

    def _boom(*a, **k):
        raise RuntimeError("embedder down")  # ⇒ the KB cascade

    def _run_kb_turn(conn, **kw):  # the cascade's own user-row write, nothing else
        kb_answer_store.insert_message(conn, kw["tenant_id"], kw["conversation_id"],
                                       role="user", content=kw["question"])
        yield {"event": "done", "data": {"reply": "kb", "verdict": "answered",
                                         "tier": "T2", "turn_id": kw["turn_id"],
                                         "conversation_id": kw["conversation_id"]}}

    monkeypatch.setattr(gateway, "gateway_turn", _boom)
    monkeypatch.setattr(kb_answer, "run_kb_turn", _run_kb_turn)
    done = _ask(client, "nghỉ phép năm được bao nhiêu ngày")
    assert done["tier"] == "T2"
    assert _user_rows(done["conversation_id"]) == ["nghỉ phép năm được bao nhiêu ngày"]
