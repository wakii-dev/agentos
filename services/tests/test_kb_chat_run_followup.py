"""Portal Tím follows the run it started (spec access-request-chat-self-service R-8 / R-12).

* ``POST /kb/chat/confirm`` with ``follow: true`` relays the run in the existing relay
  window and ends with ONE message, written into the conversation: a skip the workflow
  DECLARES (``degrade_when_skipped``) that is already certain is said before the
  approver decides (R-8, OQ-1).
* The run's end writes exactly one result message into that conversation, however
  often the end signal fires (R-12, OQ-3).
* ``POST /kb/chat/recheck`` (chip ``recheck:<run_id>``) starts the SAME request for the
  SAME person again, through the canonical confirm door (R-8).
* A value derived from a link is labelled as such on the confirm card (R-4).

Real app + per-test PostgreSQL clone + dev tokens + a real ``Store`` (run rows, step
rows); doubled: the decision tier (a model), the run start (Temporal) and the output
guard (a model) — each at the seam the code already exposes.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import routes_kb_chat_intent
from services.api._kb_db import kb_connection
from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.ai import chat_cards, kb_run_message, surface_cowork
from services.runtime.ai.chat_run_followup import (
    RECHECK_LABEL, recheck_chip_id, recheck_run_of, skip_notice,
)
from services.runtime.intent import decision as t1
from services.runtime.intent import examples, stage_b
from services.runtime.intent.plan import plan_hash

USER = "finance.lead"
TENANT = "fptshop"
WF = "wf_access_follow_portal"
WF_NAME = "Cấp quyền hệ thống nội bộ"
SKIP_REASON = "Confluence: chưa đăng nhập lần đầu — anh chị đăng nhập một lần rồi báo em."
DEFINITION = {
    "inputs": [{"name": "username", "label": "Tài khoản", "required": False}],
    "steps": [
        {"id": "s01_check"},
        {"id": "s02_approval", "type": "approval"},
        {"id": "s03_grant", "guard": "s01_check.found",
         "degrade_when_skipped": {"reason": SKIP_REASON, "recheck": True}},
        # guard waits on a LATER step ⇒ not decidable while the run is parked
        {"id": "s04_comment", "guard": "s03_grant.ok",
         "degrade_when_skipped": {"reason": "WRONG — not decidable yet"}},
    ],
}


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _seams(monkeypatch):
    from services.api import rate_limit_redis

    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.setattr(rate_limit_redis, "_quota_enabled", lambda: False)
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: None)


@pytest.fixture()
def workflow():
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
                (WF, TENANT, WF_NAME, "Cấp quyền vào hệ thống nội bộ cho nhân viên.", USER,
                 json.dumps(DEFINITION)))
        conn.commit()
        examples.refresh_workflow_examples(conn, tenant_id=TENANT, workflow_id=WF)
    return WF


@pytest.fixture()
def decision_tier(monkeypatch):
    def _choose(**kw):
        label = f"workflow:{WF}"
        return t1.T1Choice(label=label, probs={label: 0.95}, raw_mass=0.99,
                           calibrated=True, model="double", latency_ms=1.0,
                           symbol_map=dict(kw["options"]))

    from services.runtime.intent import config as intent_config_

    monkeypatch.setattr(t1, "choose_label", _choose)
    monkeypatch.setattr(t1, "wants_action", lambda **kw: None)
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: True)
    monkeypatch.setattr(intent_config_, "DEFAULT_DECISION_ENABLED", True)


def _hdr(username: str = USER, key: str | None = None) -> dict:
    out = {"Authorization": f"Bearer {make_dev_token(username)}"}
    if key:
        out["Idempotency-Key"] = key
    return out


def _frames(response) -> list[tuple[str, dict]]:
    assert response.status_code == 200, response.text
    out = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines.get("event"), json.loads(lines.get("data", "null"))))
    return out


def _run(status: str, *, found: bool | None = None, inputs: dict | None = None,
         initiator: str = USER, error: str | None = None) -> str:
    store = get_store()
    run_id = store.create_run(WF, "", {"chain": TENANT, "initiator": initiator,
                                       **(inputs or {})}, "", initiator=initiator)
    if found is not None:
        sid = store.step_started(run_id, "s01_check", "ai_generated")
        store.step_finished(sid, "succeeded", outputs={"found": found})
    with store._conn() as c:  # noqa: SLF001 — test: set a parked status verbatim
        store._exec(c, "UPDATE runs SET status = %s, error = %s WHERE run_id = %s",
                    (status, error, run_id))
    return run_id


def _confirm_card(client) -> dict:
    frames = _frames(client.post("/kb/chat", headers=_hdr(),
                                 json={"message": "cấp quyền hệ thống nội bộ cho em",
                                       "intent_label": f"workflow:{WF}"}))
    card = frames[-1][1]["cards"][0]
    assert card["card"] == "confirm", frames[-1][1]
    return card


def _starts(monkeypatch, run_id: str) -> list:
    started: list = []

    async def _start(p, tenant_id, prepared, *, principal_token=None):
        started.append((p.username, prepared["plan"]))
        return {"run_id": run_id, "store": get_store(), "tenant_id": tenant_id}

    monkeypatch.setattr(routes_kb_chat_intent, "start_confirmed_plan", _start)
    return started


def _messages(conversation_id: str) -> list[dict]:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, content, intent, next_step FROM kb_message "
                        "WHERE conversation_id = %s ORDER BY created_at", (conversation_id,))
            return [dict(r) for r in cur.fetchall()]


# ── R-8: the stop before the approval is said in the chat ────────────────────

def test_follow_says_a_declared_skip_before_the_approval(
        client, workflow, decision_tier, monkeypatch):
    """Parked on the approval with ``s01_check.found = false`` ⇒ the declared reason of
    ``s03_grant`` is in the message BEFORE anyone decides. RED when the follow stream
    stops calling ``skip_notice`` (the message only said "đã gửi đi duyệt")."""
    run_id = _run("awaiting_approval", found=False)
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    frames = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-1"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))
    events = [name for name, _ in frames]
    assert events[0] == "card" and events[-1] == "done"
    done = frames[-1][1]
    assert SKIP_REASON in done["reply"]
    assert "WRONG" not in done["reply"]                    # undecidable guard: not claimed
    assert done["intent"] == "run_follow" and done["tier"] == "intent"
    status = done["cards"][0]
    assert status["card"] == "run_status" and status["phase"] == "awaiting_approval"
    # the conversation now holds the message (a reload shows it) — opened for the run
    rows = _messages(done["conversation_id"])
    assert [r["id"] for r in rows] == [done["message_id"]]
    assert rows[0]["next_step"]["run_id"] == run_id
    detail = client.get(f"/kb/conversations/{done['conversation_id']}", headers=_hdr())
    assert detail.status_code == 200
    assert detail.json()["messages"][-1]["next_step"]["cards"][0]["run_id"] == run_id


def test_skip_notice_needs_every_mentioned_step_finished():
    """Pure: a guard whose refs are not all in is never "predicted" skipped (a missing
    ref evaluates falsy). RED when the decidability rule is removed."""
    run = {"inputs_json": {}, "status": "awaiting_approval"}
    assert skip_notice(DEFINITION, run, []) is None        # s01 not run yet
    found = [{"step_id": "s01_check", "status": "succeeded", "outputs_json": {"found": True}}]
    assert skip_notice(DEFINITION, run, found) is None     # the account exists
    missing = [{"step_id": "s01_check", "status": "succeeded",
                "outputs_json": {"found": False}}]
    assert skip_notice(DEFINITION, run, missing) == SKIP_REASON


def test_follow_into_an_existing_conversation_is_checked_for_ownership(
        client, workflow, decision_tier, monkeypatch):
    run_id = _run("awaiting_approval", found=True)
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    response = client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-own"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True, "conversation_id": "kbc_not_mine"})
    assert response.status_code == 404


# ── R-12: one result message per run ────────────────────────────────────────

def test_the_run_end_writes_one_result_message_even_when_signalled_twice(
        client, workflow, decision_tier, monkeypatch):
    """Follow (parked) ⇒ the run ends ``degraded`` ⇒ the run-end hook fires twice ⇒
    exactly ONE row of the run, now ``run_result``, in the same conversation, with the recheck
    chip. RED when ``kb_run_message.write`` stops checking for the existing row (#2985: the
    follow row is taken over, not joined by a second card)."""
    run_id = _run("awaiting_approval", found=False)
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    done = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-2"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))[-1][1]
    store = get_store()
    store.set_run_status(run_id, "degraded", error=SKIP_REASON)
    first = kb_run_message.post_result(run_id, store=store)
    second = kb_run_message.post_result(run_id, store=store)
    assert first is not None and first == second
    rows = _messages(done["conversation_id"])
    results = [r for r in rows if r["intent"] == "run_result"]
    assert len(results) == 1 and len(rows) == 1
    cards = results[0]["next_step"]["cards"]
    assert cards[0]["phase"] == "degraded" and cards[0]["degraded_reason"] == SKIP_REASON
    chip = cards[-1]
    assert chip["card"] == "next_steps"
    assert chip["options"] == [{"id": recheck_chip_id(run_id), "label": RECHECK_LABEL,
                                "kind": "chip"}]


def test_a_run_not_started_from_a_portal_conversation_writes_nothing(workflow, monkeypatch):
    run_id = _run("succeeded")
    assert kb_run_message.post_result(run_id, store=get_store()) is None

    def _boom(run_id):
        raise RuntimeError("db down")

    monkeypatch.setattr(kb_run_message, "post_result", _boom)
    kb_run_message.run_end_hook(run_id)                     # logged + counted, never raised


def test_a_run_ending_inside_the_relay_writes_its_result_once(
        client, workflow, decision_tier, monkeypatch):
    """Already ended when the relay looks ⇒ the follow writes the RESULT; the run-end
    hook afterwards finds it and writes nothing more."""
    run_id = _run("succeeded", found=True, inputs={"username": "90001"})
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    done = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-3"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))[-1][1]
    assert done["intent"] == "run_result" and "Tài khoản: 90001" in done["reply"]
    assert kb_run_message.post_result(run_id, store=get_store()) == done["message_id"]
    assert len(_messages(done["conversation_id"])) == 1


def test_a_held_message_keeps_its_reason_off_the_card(
        client, workflow, decision_tier, monkeypatch):
    """The output guard refuses ⇒ the refusal is the text and the run card loses the
    reason, which carried the same words (rules §4.6)."""
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: "HELD")
    run_id = _run("degraded", found=False, error=SKIP_REASON)
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    frames = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-4"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))
    done = frames[-1][1]
    assert done["reply"] == "HELD" and done["verdict"] == "abstained"
    assert done["cards"][0]["degraded_reason"] is None
    assert all(data.get("degraded_reason") is None for name, data in frames
               if name == "card")


# ── spec chat-run-result-tables R-1 / R-2 / R-10: the result tables in the message ──

RESULT_ROWS = [{"account": "90001", "granted": "yes"}]


def _result_run(monkeypatch, *, guard: str | None) -> str:
    """The workflow declares ``result_steps`` (live definition = the run's, unpinned) and
    the run ended ``succeeded`` with a table output."""
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: guard)
    declared = {**DEFINITION, "result_steps": [{"step": "s01_check",
                                                "columns": ["account", "granted"]}]}
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE workflows SET definition_json = %s::jsonb WHERE id = %s",
                        (json.dumps(declared), WF))
        conn.commit()
    run_id = _run("succeeded", inputs={"username": "90001"})
    store = get_store()
    sid = store.step_started(run_id, "s01_check", "ai_generated")
    store.step_finished(sid, "succeeded", outputs={"found": True, "rows": RESULT_ROWS})
    _starts(monkeypatch, run_id)
    return run_id


def test_a_result_message_carries_the_run_page_tables(
        client, workflow, decision_tier, monkeypatch):
    from services.runtime.run_result_tables import load_results

    run_id = _result_run(monkeypatch, guard=None)
    card = _confirm_card(client)
    done = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-rt1"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))[-1][1]
    assert [c["card"] for c in done["cards"]][:2] == ["run_status", "run_result"]
    (table,) = done["cards"][1]["results"]
    store = get_store()
    (page,) = load_results(run_id, run=store.get_run(run_id), store=store)
    assert table["rows"] == page["rows"] == [["90001", "yes"]]          # one source (R-2)
    stored = _messages(done["conversation_id"])[-1]["next_step"]["cards"]
    assert stored[1]["results"] == done["cards"][1]["results"]          # in the transcript


def test_a_held_result_message_has_no_tables(client, workflow, decision_tier, monkeypatch):
    _result_run(monkeypatch, guard="HELD")
    card = _confirm_card(client)
    done = _frames(client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-rt2"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve", "follow": True}))[-1][1]
    assert done["reply"] == "HELD"
    assert "run_result" not in [c["card"] for c in done["cards"]]


def test_without_follow_the_confirm_answer_is_unchanged(
        client, workflow, decision_tier, monkeypatch):
    run_id = _run("awaiting_approval", found=False)
    _starts(monkeypatch, run_id)
    card = _confirm_card(client)
    response = client.post(
        "/kb/chat/confirm", headers=_hdr(key="idem-follow-5"),
        json={"turn_id": card["turn_id"], "plan_hash": card["plan_hash"],
              "decision": "approve"})
    assert response.status_code == 200
    assert response.json()["data"]["run_id"] == run_id


@pytest.mark.parametrize("status,posted", [
    ("succeeded", True), ("degraded", True), ("failed", True), ("cancelled", True),
    ("awaiting_approval", False), ("running", False)])
def test_the_run_end_status_write_posts_the_chat_result(monkeypatch, status, posted):
    """The worker's ``set_run_status`` activity is the run-end signal: every terminal
    write schedules ``kb_run_message.run_end_hook`` (idempotent), a parked / running
    one does not.
    RED when the hook is unwired from ``worker._with_run_summary``."""
    import asyncio

    from services.runtime import worker

    calls: list[str] = []

    async def base(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async def go():
        out = await worker._with_run_summary(base)("run_h", status)
        await asyncio.gather(*list(worker._SUMMARY_FUTURES))
        return out

    monkeypatch.setattr(worker, "_finalize_run_summary", lambda run_id: None)
    monkeypatch.setattr(kb_run_message, "run_end_hook", calls.append)
    assert asyncio.run(go()) == {"run_id": "run_h", "status": status}
    assert calls == (["run_h"] if posted else [])


# ── R-8: recheck:<run_id> ────────────────────────────────────────────────────

def _source_run(*, initiator: str = USER, status: str = "degraded") -> tuple[str, dict]:
    params = {"username": "90001"}
    inputs = {**params, "plan_hash": plan_hash("run_workflow", f"workflow:{WF}", params)}
    return _run(status, found=False, inputs=inputs, initiator=initiator,
                error=SKIP_REASON), params


def test_recheck_reruns_the_same_request_for_the_same_person(
        client, workflow, monkeypatch):
    """The chip starts the SAME workflow with the SAME inputs as the caller, once per
    Idempotency-Key. RED when the recheck rebuilds anything but the run's own request."""
    source, params = _source_run()
    new_run = _run("awaiting_approval", found=True)
    started = _starts(monkeypatch, new_run)
    body = {"chip_id": recheck_chip_id(source)}
    done = _frames(client.post("/kb/chat/recheck", headers=_hdr(key="idem-rck-1"),
                               json=body))[-1][1]
    assert done["cards"][0]["run_id"] == new_run
    ((who, plan),) = started
    assert who == USER and plan.target == f"workflow:{WF}" and plan.params == params
    again = _frames(client.post("/kb/chat/recheck", headers=_hdr(key="idem-rck-1"),
                                json=body))[-1][1]
    assert again["cards"][0]["run_id"] == new_run and len(started) == 1   # replayed


def test_recheck_of_someone_elses_run_is_not_found(client, workflow, monkeypatch):
    source, _ = _source_run(initiator="finance.approver")
    _starts(monkeypatch, "never")
    response = client.post("/kb/chat/recheck", headers=_hdr(key="idem-rck-2"),
                           json={"chip_id": recheck_chip_id(source)})
    assert response.status_code == 404
    other = client.post("/kb/chat/recheck", headers=_hdr("admin.platform", "idem-rck-3"),
                        json={"chip_id": recheck_chip_id(_source_run()[0])})
    assert other.status_code == 404                        # another tenant's caller


def test_recheck_waits_for_the_first_run_to_end(client, workflow, monkeypatch):
    """Still awaiting approval ⇒ 409: a second run of the same request would put a
    second phiếu in front of the approver."""
    source, _ = _source_run(status="awaiting_approval")
    _starts(monkeypatch, "never")
    response = client.post("/kb/chat/recheck", headers=_hdr(key="idem-rck-4"),
                           json={"chip_id": recheck_chip_id(source)})
    assert response.status_code == 409


def test_recheck_refuses_a_chip_that_is_not_one(client):
    response = client.post("/kb/chat/recheck", headers=_hdr(key="idem-rck-5"),
                           json={"chip_id": "workflow:wf_x"})
    assert response.status_code == 422
    assert recheck_run_of("recheck:run_ab12") == "run_ab12"
    assert recheck_run_of("recheck:../x") is None


# ── R-4: the value derived from a link says so on the confirm card ───────────

def test_a_link_derived_value_is_labelled_on_the_confirm_card():
    from services.runtime.intent.plan import JobPlan

    plan = JobPlan(plan_id="p", turn_id="t", kind="run_workflow", target=f"workflow:{WF}",
                   label_source="t0", confidence=1.0,
                   params={"username": "90001"}, plan_hash="sha256:" + "a" * 64,
                   context_refs={"slot_sources": {"username": "link"}})
    card = chat_cards.confirm_from_plan(plan, definition=DEFINITION)
    assert card["rows"][0]["label"] == "Tài khoản (em suy ra từ link — anh chị kiểm lại)"
