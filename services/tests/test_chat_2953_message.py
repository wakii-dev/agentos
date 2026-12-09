"""#2953 — the names the chat message and the transcript card show (offline, no DB).

Real ``message_for`` / ``_live_status`` / ``relay_run_status`` over plain rows (the harness of
``test_chat_run_chain``). Red when reverted: ``kb_run_message`` (``display_title`` of the run
name, of the chain's names and of the conversation title, the ticket prefix),
``_kb_chat_viewer._live_status`` (``recheck``), the relay's guarded ``read_recheck``.
"""
from __future__ import annotations

import asyncio

import pytest

from services.api import _kb_chat_viewer as viewer
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_run_followup, chat_stream, kb_run_message, surface_cowork
from services.runtime.workflow_versions import runtime_load
from services.tests.test_chat_run_chain import USER, _Conn, _run, _Store

NAME = "INC-12.1 - Xử lý thanh toán"


def _domain_of(name: str, domain: str):
    def context(conn, workflow_id, tenant_id):
        return {"name": name, "domain": domain}
    return context


@pytest.fixture()
def seams(monkeypatch):
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: None)
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, wf, run_id="": ({"steps": [{"id": "s1"}]}, "live"))


def _message(domain: str, *, issue_key: str | None = None):
    inputs = {"issue_key": issue_key} if issue_key else {}
    parent = _run("p", to={"h": "c"}, initiator=USER, workflow_name=NAME, inputs_json=inputs)
    child = _run("c", "failed", parent="p", workflow_name=NAME, error="Lỗi: Jira từ chối.")
    return kb_run_message.message_for(_Conn(), _Store(parent, child), parent, turn_id="t1")


def test_an_ams_chat_message_carries_no_workflow_code(seams, monkeypatch):
    monkeypatch.setattr(surface_cowork, "workflow_context", _domain_of(NAME, "ams"))
    message = _message("ams")
    assert message.title == "Xử lý thanh toán"
    assert "INC-12.1" not in message.text and "Xử lý thanh toán" in message.text
    assert "INC-12.1" not in str(message.cards)


def test_the_conversation_title_names_the_ticket_when_the_request_has_one(seams, monkeypatch):
    monkeypatch.setattr(surface_cowork, "workflow_context", _domain_of(NAME, "ams"))
    assert _message("ams", issue_key="FADS-53419").title == "FADS-53419 · Xử lý thanh toán"


def test_another_domain_keeps_its_names(seams, monkeypatch):
    monkeypatch.setattr(surface_cowork, "workflow_context", _domain_of(NAME, "hr"))
    message = _message("hr")
    assert message.title == NAME and NAME in message.text


# ── the transcript card of a stored «running» run that has since stopped ─────

class _Degraded(_Store):
    pass


def _stored_running() -> dict:
    return cards.run_status(run_id="run_x", workflow_id="wf", phase="running")


def test_the_transcript_card_of_a_business_stop_is_not_midway(monkeypatch):
    monkeypatch.setattr(chat_run_followup, "recheck_of_run", lambda store, run: False)
    live = viewer._live_status(_stored_running(), _Degraded(_run("run_x", "degraded")))
    assert live["status_text"] == cards.DEGRADED_HANDOFF_TEXT


def test_the_transcript_card_keeps_the_plain_text_when_the_stop_is_not_readable(monkeypatch):
    def boom(store, run):
        raise RuntimeError("db down")
    monkeypatch.setattr(chat_run_followup, "recheck_of_run", boom)
    live = viewer._live_status(_stored_running(), _Degraded(_run("run_x", "degraded")))
    assert live["status_text"] == cards._PHASE_TEXT["degraded"]


# ── the relay never ends because the recheck could not be read ───────────────

def test_a_failing_recheck_read_still_gives_the_last_card_with_the_plain_text():
    def boom(run):
        raise RuntimeError("db down")

    async def go():
        return [c async for c in chat_stream.relay_run_status(
            run_id="r", workflow_id="w", steps_total=1, read_run=lambda: {"status": "degraded"},
            read_recheck=boom, poll_seconds=0.01)]
    (card,) = asyncio.run(go())
    assert card["phase"] == "degraded" and card["status_text"] == cards._PHASE_TEXT["degraded"]
