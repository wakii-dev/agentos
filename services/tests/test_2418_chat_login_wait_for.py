"""#2418 — a chat card of a run waiting on a CHOSEN MONITOR's lapsed sign-in (``item_actor_sso``,
``mcp-session:actor:<person>``) showed the «register a PAT» guide to the person chatting.

Evidence 2026-11-23: kb-chat kbc_41ac18ef2a40 (INC-19.1 run_3ff60817d1fe4a2e, Monitor ngannn10) and the
INC-06.1 recording (run_a94b771aeb6f4755): the live relay card said «Phiên đăng nhập đã hết hạn» (wait_kind
session), 0.5 s later the transcript's rebuilt card (``_kb_chat_viewer._live_status``) had no wait_kind ⇒
the PAT guide. Red when reverted: each test below.
"""
from __future__ import annotations

import asyncio

from services.api import _kb_chat_viewer as viewer
from services.runtime import session_resume
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_stream as stream
from services.runtime.tools import mcp_person_session as mps

PERSON = "ngannn10"


def test_the_actor_of_a_session_wait_is_read_from_its_source():
    assert mps.session_wait_actor(mps.wait_source(item_actor=PERSON)) == PERSON
    assert mps.session_wait_actor(mps.wait_source("apr_1")) is None
    assert mps.session_wait_actor(mps.WAIT_SOURCE) is None
    assert mps.session_wait_actor("portal:jira") is None and mps.session_wait_actor(None) is None


def test_a_wait_on_another_persons_session_names_that_person():
    card = cards.run_status(run_id="r", workflow_id="w", phase="awaiting_login",
                            wait_kind="session", wait_for=PERSON)
    assert card["wait_kind"] == "session" and card["wait_for"] == PERSON
    assert PERSON in card["status_text"] and "không cần đăng ký kết nối" in card["status_text"]
    own = cards.run_status(run_id="r", workflow_id="w", phase="awaiting_login", wait_kind="session")
    assert "wait_for" not in own and own["status_text"] == cards.SESSION_WAIT_TEXT
    # a connection wait never names a person (the reader registers their own connection)
    conn = cards.run_status(run_id="r", workflow_id="w", phase="awaiting_login",
                            wait_kind="connection", wait_for=PERSON)
    assert "wait_for" not in conn


def test_the_relay_passes_who_must_sign_in_and_still_takes_a_bare_kind():
    async def go(reader):
        return [c async for c in stream.relay_run_status(
            run_id="r", workflow_id="w", steps_total=1,
            read_run=lambda: {"status": "awaiting_login"}, read_wait_kind=reader)]
    (card,) = asyncio.run(go(lambda: ("session", PERSON)))
    assert (card["wait_kind"], card["wait_for"]) == ("session", PERSON)
    (card,) = asyncio.run(go(lambda: "session"))
    assert card["wait_kind"] == "session" and "wait_for" not in card


class _Store:
    def __init__(self, status: str):
        self.status = status

    def get_run(self, run_id):
        return {"run_id": run_id, "status": self.status}


def _stored(phase: str, **extra) -> dict:
    return cards.run_status(run_id="run_x", workflow_id="wf_ams_inc_19_1", phase=phase, **extra)


def test_the_transcript_card_keeps_the_session_wait_and_its_person(monkeypatch):
    monkeypatch.setattr(session_resume, "login_wait", lambda store, run_id: ("session", PERSON))
    live = viewer._live_status(_stored("running"), _Store("awaiting_login"))
    assert (live["phase"], live["wait_kind"], live["wait_for"]) == ("awaiting_login", "session", PERSON)
    # a card STORED already parked but without the kind (the reported transcript) is rebuilt too
    live = viewer._live_status(_stored("awaiting_login"), _Store("awaiting_login"))
    assert (live["wait_kind"], live["wait_for"]) == ("session", PERSON)
    # nothing changed ⇒ the stored card as is
    same = _stored("awaiting_login", wait_kind="session", wait_for=PERSON)
    assert viewer._live_status(same, _Store("awaiting_login")) is same


def test_an_unreadable_wait_keeps_the_generic_card(monkeypatch):
    def boom(store, run_id):
        raise RuntimeError("db down")
    monkeypatch.setattr(session_resume, "login_wait", boom)
    live = viewer._live_status(_stored("running"), _Store("awaiting_login"))
    assert live["phase"] == "awaiting_login" and "wait_kind" not in live
