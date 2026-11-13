"""Spec kb-doc-faq-lifecycle v2 R-40 / D-18 (T-15): ONE enforcement point, every channel.

Two halves, like ``test_guard_surfaces`` does for the content guard:

* **Static contract.** Every module (``services/`` + ``apps/``, tests excluded) that
  calls a KB-answering primitive is enumerated and must be DECLARED: a channel that
  reaches the gateway (``kb_chat_switch.KB_ANSWER_CHANNELS`` — the only modules allowed
  to call ``run_kb_turn``), a stage INSIDE the gateway, or a named non-chat use. A new
  module that answers KB questions some other way turns this red.
* **Dynamic.** Each declared channel is driven with the switch OFF and must stop at the
  gate: the pause notice + contact, verdict ``paused``, no guard / composer call, no
  backlog row, ``kb_message.outcome='paused'``. Plus fail-closed (unreadable / missing
  state ⇒ paused, metered — red when turned fail-open) and no caching (off → on ⇒ the
  very next turn answers).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_answer
from services.runtime.ai import kb_answer_store as store
from services.runtime.ai import metrics as ai_metrics
from services.runtime.knowledge import kb_chat_switch as switch

ROOT = Path(__file__).resolve().parents[2]
TENANT = "fptshop"
READER = "finance.approver"  # kb.read only (test_kb_routes)
NOTICE = "Chatbot tạm dừng để cập nhật quy định."
CONTACT = "Phòng Nhân sự — máy lẻ 1234"

#: A call to one of these is "answering a KB question" (or a step of doing so).
PRIMITIVES = re.compile(
    r"\b(run_kb_turn|knowledge_search|KnowledgeRetriever|find_faq|find_faq_for_turn)\(")

#: Stages INSIDE the gateway: only ever reached from ``run_kb_turn`` (after the gate).
GATEWAY_INTERNAL = {
    "services.runtime.ai.kb_answer",           # defines run_kb_turn (the gate's caller)
    "services.runtime.ai.kb_answer_stages",    # retrieve / t1_faq / kill_switch_gate
    "services.runtime.ai.kb_answer_router",    # find_faq (T1 SQL)
    "services.runtime.ai.kb_formulations",     # second formulation search (T2 pool)
    "services.runtime.ai.kb_faq_grounding",    # FAQ as T2 evidence
}

#: Primitive users that do NOT answer an employee's chat — each with WHY.
NOT_A_CHAT_ANSWER = {
    # The knowledge.search TOOL itself (its handler is the primitive). Exposed to
    # workers / MCP as a retrieval tool returning passages, not as the chatbot.
    "services.runtime.knowledge.search_tool",
    # Workflow builder grounding (builder_v3.assist): citations for a builder drafting
    # a workflow, not a KB answer to an employee.
    "services.api._builder_v3_helpers",
    # Offline retrieval recall eval on a seeded test DB.
    "services.runtime.ai.eval.run_retrieval_eval",
}


def _module(path: Path) -> str:
    return ".".join(path.relative_to(ROOT).with_suffix("").parts)


def _primitive_users() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for base in (ROOT / "services", ROOT / "apps"):
        for path in base.rglob("*.py"):
            rel = path.relative_to(ROOT).parts
            if "tests" in rel or "node_modules" in rel or "__pycache__" in rel:
                continue
            names = set(PRIMITIVES.findall(path.read_text(encoding="utf-8")))
            if names:
                found[_module(path)] = names
    return found


# ── static contract ──────────────────────────────────────────────────────────


def test_only_declared_channels_call_the_gateway():
    callers = {m for m, names in _primitive_users().items() if "run_kb_turn" in names}
    assert callers - {"services.runtime.ai.kb_answer"} == set(
        switch.KB_ANSWER_CHANNELS.values()), (
        "a module calls run_kb_turn without being a declared KB channel (or a declared "
        "channel stopped calling it) — add it to kb_chat_switch.KB_ANSWER_CHANNELS")


def test_every_kb_answering_module_is_declared():
    declared = GATEWAY_INTERNAL | NOT_A_CHAT_ANSWER | set(switch.KB_ANSWER_CHANNELS.values())
    undeclared = sorted(set(_primitive_users()) - declared)
    assert not undeclared, (
        f"{undeclared} answer from the KB outside the gateway — route them through "
        "run_kb_turn (the kill switch's one enforcement point) or declare why not")


def test_every_channel_has_a_driver_below():
    assert set(DRIVERS) == set(switch.KB_ANSWER_CHANNELS)
    assert set(switch.KB_ANSWER_CHANNELS) == set(switch.SURFACES)


# ── helpers ──────────────────────────────────────────────────────────────────


def _set_off(tenant: str = TENANT) -> None:
    with kb_connection() as conn:
        state = switch.read_state(conn, tenant)
        state = switch.update_message(conn, tenant, actor="quan.tri", message=NOTICE,
                                      contact=CONTACT, row_version=state.row_version)
        switch.turn_off(conn, tenant, actor="quan.tri", reason="Bảo trì", confirm=True,
                        row_version=state["row_version"])


def _set_on(tenant: str = TENANT) -> None:
    with kb_connection() as conn:
        state = switch.read_state(conn, tenant)
        switch.turn_on(conn, tenant, actor="quan.tri", note=None,
                       row_version=state.row_version)


def _count(metric, **labels) -> float:
    return metric.labels(**labels)._value.get()


@pytest.fixture()
def conn():
    """The SAME per-test clone the routes use (``kb_connection`` → ``app._store``).
    Deliberately not ``pg_conn``: that fixture opts out of the app-store rebinding, so
    the routes and the assertions would read two different databases."""
    with kb_connection() as c:
        yield c


@pytest.fixture()
def no_model(monkeypatch):
    """The cascade must not run at all: guard, composer and the body are tripwires."""
    from services.runtime.ai.llm_service import LLMService

    def _boom(*_a, **_k):
        raise AssertionError("the KB cascade ran while the chatbot is paused")

    monkeypatch.setattr(kb_answer, "_guard_input", _boom)
    monkeypatch.setattr(LLMService, "complete_stream", _boom)
    monkeypatch.setattr(LLMService, "complete", _boom)


def _turn(conn, question: str = "Nghỉ phép năm bao nhiêu ngày?", **kw) -> dict:
    conversation_id = store.create_conversation(conn, TENANT, READER, title="")
    events = list(kb_answer.run_kb_turn(
        conn, tenant_id=TENANT, user_sub=READER, conversation_id=conversation_id,
        question=question, **kw))
    done = next(e["data"] for e in events if e["event"] == "done")
    return {**done, "_events": events}


def _assert_paused(done: dict) -> None:
    assert done["verdict"] == "paused" and done["tier"] == "paused"
    assert NOTICE in done["reply"]
    assert done["message_id"] is None and done["citations"] == []


# ── dynamic: each channel stops at the gate ──────────────────────────────────


def _drive_portal(conn) -> dict:
    from fastapi.testclient import TestClient

    from services.api.app import app
    from services.api.auth import make_dev_token

    client = TestClient(app, raise_server_exceptions=False)
    res = client.post("/kb/chat", json={"message": "Nghỉ phép năm bao nhiêu ngày?"},
                      headers={"Authorization": f"Bearer {make_dev_token(READER)}"})
    assert res.status_code == 200, res.text
    frames = []
    for block in res.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        frames.append((lines.get("event"), json.loads(lines.get("data", "null"))))
    assert [name for name, _ in frames] == ["done"]  # no delta / tool_call before it
    done = frames[-1][1]
    from services.api._kb_chat_contract import DONE_FIELDS

    assert set(done) == set(DONE_FIELDS)
    assert done["contact"] == CONTACT
    return done


def _drive_cowork(conn) -> dict:
    from services.runtime.ai import surface_cowork

    class _P:
        username = READER
        groups: list = []
        roles: list = []
        departments: list = []

    reply, verdict, citations = surface_cowork._kb_answer(
        conn, principal=_P(), tenant_id=TENANT, question="Nghỉ phép năm?",
        turn_id="t_cowork")
    assert CONTACT in reply  # Cowork has no contact field: the notice carries it
    return {"verdict": verdict, "tier": "paused", "reply": reply, "message_id": None,
            "citations": citations}


def _drive_eval(conn) -> dict:
    from services.runtime.ai.eval import kb_golden_synth as synth
    from services.runtime.ai.eval.kb_golden_synth_pack import (
        CaseSpec, DeterministicComposer, Seeded, TurnSpec)

    case = CaseSpec(id="paused", kind="direct", tenant=TENANT, user=READER,
                    turns=(TurnSpec("Nghỉ phép năm?", expect={"verdict": "paused"}),))
    rows = synth.run_case(conn, case, seeded=Seeded(), composer=DeterministicComposer())
    assert rows and rows[0]["llm_called"] is False
    return {"verdict": rows[0]["verdict"], "tier": rows[0]["tier"], "reply": rows[0]["reply"],
            "message_id": None, "citations": []}


DRIVERS = {
    switch.SURFACE_PORTAL: _drive_portal,
    switch.SURFACE_COWORK: _drive_cowork,
    switch.SURFACE_EVAL: _drive_eval,
}


@pytest.mark.parametrize("surface", sorted(DRIVERS))
def test_every_channel_gets_the_notice_when_off(conn, no_model, surface):
    _set_off()
    paused_before = _count(ai_metrics.KB_CHAT_PAUSED_TURNS, surface=surface)
    unanswered_before = len(store.list_unanswered(conn, TENANT))

    _assert_paused(DRIVERS[surface](conn))

    assert _count(ai_metrics.KB_CHAT_PAUSED_TURNS, surface=surface) == paused_before + 1
    assert len(store.list_unanswered(conn, TENANT)) == unanswered_before
    with conn.cursor() as cur:
        cur.execute("SELECT role, outcome, verdict, tier, content FROM kb_message "
                    "WHERE tenant_id = %s ORDER BY created_at DESC, id DESC LIMIT 2",
                    (TENANT,))
        assistant, user = cur.fetchall()
    assert user["role"] == "user" and user["outcome"] == "paused"
    assert assistant["role"] == "assistant" and assistant["verdict"] is None
    assert assistant["tier"] == "paused" and assistant["content"] == NOTICE


# ── fail-closed ──────────────────────────────────────────────────────────────


def test_an_unreadable_switch_pauses_the_turn_and_is_metered(conn, no_model, monkeypatch):
    def _broken(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(switch, "read_state", _broken)
    before = _count(ai_metrics.KB_CHAT_SWITCH_ERRORS, reason=switch.ERROR_READ_FAILED)
    done = _turn(conn)
    assert done["verdict"] == "paused"
    assert _count(ai_metrics.KB_CHAT_SWITCH_ERRORS,
                  reason=switch.ERROR_READ_FAILED) == before + 1


def test_a_tenant_without_a_switch_row_is_paused_and_metered(conn, no_model):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM kb_chat_switch WHERE tenant_id = %s", (TENANT,))
    conn.commit()
    before = _count(ai_metrics.KB_CHAT_SWITCH_ERRORS, reason=switch.ERROR_MISSING_ROW)
    done = _turn(conn)
    assert done["verdict"] == "paused"
    assert _count(ai_metrics.KB_CHAT_SWITCH_ERRORS,
                  reason=switch.ERROR_MISSING_ROW) == before + 1
    assert _count(ai_metrics.KB_CHAT_SWITCH_STATE, tenant=TENANT) == 0


# ── no cache: turning it back on takes effect on the very next turn ─────────


def test_off_then_on_the_next_turn_reaches_the_cascade(conn, monkeypatch):
    reached: list[str] = []

    def _body(turn, **_kw):
        reached.append(turn.turn_id)
        yield {"event": "done", "data": {"reply": "ok", "verdict": "answered",
                                         "tier": "T2", "turn_id": turn.turn_id}}

    monkeypatch.setattr(kb_answer, "_turn_body", _body)
    _set_off()
    assert _turn(conn)["verdict"] == "paused" and reached == []
    _set_on()
    assert _turn(conn)["verdict"] == "answered" and len(reached) == 1
    assert _count(ai_metrics.KB_CHAT_SWITCH_STATE, tenant=TENANT) == 1


def test_the_gate_runs_before_the_guard_even_in_mock_mode(conn, no_model):
    """``mock`` skips the guard; it must not skip the switch."""
    _set_off()
    assert _turn(conn, mock=True)["verdict"] == "paused"
