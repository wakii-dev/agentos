"""#2521 (vận hành 26/11 «hỏi đáp ra sai quy trình», playbook «dán ticket ⇒ W1-01 phân tích ⇒ MỘT phiếu») — a chat
turn whose plan is the ticket intake workflow, reached through a ticket context, returns its confirm card with
``auto_confirm``: the client sends the same ``/kb/chat/confirm`` at once and draws no card, so the only card the
person sees is the intake workflow's own Monitor / PL card (titled with the use case).

Red when reverted: the flag is set ONLY for the intake workflow with a ticket context; any other plan (another
workflow, the intake without a ticket) keeps its card to click; the schema accepts the flag.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai.chat_card_schema import validate_card
from services.runtime.intent import ticket_ref
from services.runtime.intent.turn_context import ContextCandidate

INTAKE = "workflow:wf_ams_w1_01.t1"
FOUND = ContextCandidate(INTAKE, INTAKE, {"ticket": {"key": "TADS-1"}})
CARD = {"card": "confirm", "turn_id": "turn_1", "plan_hash": "sha256:x", "title": "Xác nhận wf-w1-01",
        "effects": "read", "delegation_level": "L0", "rows": [], "confirm_label": "Đồng ý",
        "cancel_label": "Thôi"}


def _route(monkeypatch, *, target: str, ticket: ContextCandidate | None):
    from services.api import _intent_chat
    from services.runtime.ai import chat_confirm, surface_cowork
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    plan = SimpleNamespace(kind="run_workflow", target=target)
    monkeypatch.setattr(intent_gateway, "gateway_turn", lambda conn, **kw: intent_gateway.GatewayOutcome(
        intent_gateway.OUTCOME_PLAN, plan=plan, label=target))
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: ticket)
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target: None)
    monkeypatch.setattr(ticket_ref, "intake", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(chat_confirm, "is_startable", lambda kind, target: True)
    monkeypatch.setattr(surface_cowork, "park_confirmation",
                        lambda conn, plan, principal, tenant_id: ("task_1", dict(CARD)))
    out = _intent_chat._route(None, SimpleNamespace(username="u1"), "t1", text="TADS-1", turn_id="turn_1",
                              conversation_id=None, chosen_label=None)
    return out[0]["data"]["cards"][0], out[0]["data"]["reply"]


def test_the_intake_with_a_ticket_is_confirmed_by_the_client(monkeypatch):
    card, reply = _route(monkeypatch, target=INTAKE, ticket=FOUND)
    assert card["auto_confirm"] is True and "bấm Đồng ý" not in reply


@pytest.mark.parametrize(("target", "ticket"), [
    ("workflow:wf_ams_inc_13_1.t1", FOUND),   # another workflow
    (INTAKE, None),                            # the intake reached without a ticket context
])
def test_every_other_plan_keeps_its_card(monkeypatch, target, ticket):
    card, reply = _route(monkeypatch, target=target, ticket=ticket)
    assert "auto_confirm" not in card and "bấm Đồng ý" in reply


def test_the_schema_accepts_the_flag():
    assert validate_card({**CARD, "auto_confirm": True})["auto_confirm"] is True
