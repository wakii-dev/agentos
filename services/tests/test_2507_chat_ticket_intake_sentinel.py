"""#2507 (vận hành 26/11, INC-13.1 TADS-67679 / 67681 / 67683) — chat with a ticket key after #2492.

Red when reverted:
  * ``slot_model.validate`` refuses a value that is a redaction sentinel of the (redacted) turn —
    ``monitor = "NAME_1"`` reached the W1-01 card (run_8f5e18d433484697), the Monitor card then
    auto-approved and W1-01 handed the ticket to W1-02 as «chưa có Monitor»;
  * ``ticket_ref.intake`` offers the intake workflow for a turn naming exactly one ticket;
  * ``_intent_chat._route`` asks the gateway again with that context when Stage A could not settle
    the work (a clarify card SR-02.1 / INC-12.1 / W1-02 for «TADS-67681 Compare Báo Cáo Quỹ …»),
    never when the person picked a chip or the turn only lacks inputs.
Synthetic hosts, keys and workflow ids only.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import slot_model, ticket_ref
from services.runtime.intent.turn_context import ContextCandidate

INTAKE = "wf_intake.t1"
D_TICKET = {"into": "key", "projects": "TADS",
            "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
            "from_tool": [{"server": "jira", "tool": "jira_get_issue",
                           "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}
REDACTED = "TADS-1 Compare Báo Cáo Quỹ «NAME_1» Ngày 2026-11-22 có giao dịch lệch nhờ team kiểm tra giúp"


def _spec(name):
    return SimpleNamespace(name=name, description=name, type="string", enum=None, pattern=None,
                           max_length=None, json_type="string")


@pytest.mark.parametrize("value", ["NAME_1", "NAME_1 ", "name_1", "Name_1", "NAME_1»", "anh NAME_1"])
def test_a_sentinel_of_the_redacted_turn_is_never_a_value(value, monkeypatch):
    monkeypatch.setattr(slot_model, "_property", lambda spec: {"type": "string"})
    accepted, refused = slot_model.validate([_spec("monitor")], {"monitor": value}, REDACTED)
    assert accepted == {} and refused == ["monitor"]


def test_a_written_value_and_an_upper_case_code_the_turn_wrote_are_kept(monkeypatch):
    monkeypatch.setattr(slot_model, "_property", lambda spec: {"type": "string"})
    text = "mã SR_10 của TADS-1, monitor longlh75"
    accepted, _ = slot_model.validate([_spec("code"), _spec("monitor")],
                                      {"code": "SR_10", "monitor": "longlh75"}, text)
    assert accepted == {"code": "SR_10", "monitor": "longlh75"}  # no «SR_10» in the text


@pytest.fixture
def intake(monkeypatch):
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: INTAKE)
    monkeypatch.setattr(intent_config, "derive_hosts", lambda tenant, name: frozenset())
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: {"ticket": D_TICKET}
                        if label == f"workflow:{INTAKE}" else {})


def test_intake_offers_the_intake_workflow_for_one_ticket(intake):
    got = ticket_ref.intake(object(), tenant_id="t1", text=REDACTED)
    assert isinstance(got, ContextCandidate) and got.label == f"workflow:{INTAKE}"
    assert got.inputs == {"ticket": {"key": "TADS-1"}}


@pytest.mark.parametrize("text", ["Compare Báo Cáo Quỹ lệch", "TADS-1 và TADS-2 lệch", "OTHER-1 lệch"])
def test_intake_offers_nothing_without_exactly_one_ticket(intake, text):
    assert ticket_ref.intake(object(), tenant_id="t1", text=text) is None


def test_intake_is_off_without_the_setting(intake, monkeypatch):
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: None)
    assert ticket_ref.intake(object(), tenant_id="t1", text=REDACTED) is None


# ── _route ────────────────────────────────────────────────────────────────────

FOUND = ContextCandidate(f"workflow:{INTAKE}", INTAKE, {"ticket": {"key": "TADS-1"}})


def _wire(monkeypatch, first, second=None):
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    seen: list = []

    def fake_turn(conn, **kw):
        seen.append(kw)
        return first if kw["context"] is None else (second or first)

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: None)
    monkeypatch.setattr(ticket_ref, "reroute", lambda conn, tenant_id, text, target: None)
    monkeypatch.setattr(ticket_ref, "intake", lambda conn, tenant_id, text: FOUND)
    return seen


def _route(text, chosen=None):
    from services.api import _intent_chat

    return _intent_chat._route(None, SimpleNamespace(username="u1"), "t1", text=text,
                               turn_id="turn_1", conversation_id=None, chosen_label=chosen)


def _outcome(kind, reason, plan=None):
    from services.runtime.intent import gateway as intent_gateway

    return intent_gateway.GatewayOutcome(getattr(intent_gateway, kind), reason=reason, plan=plan)


def test_an_unsettled_turn_with_a_ticket_goes_through_the_intake(monkeypatch):
    seen = _wire(monkeypatch, _outcome("OUTCOME_CLARIFY", "ambiguous"),
                 _outcome("OUTCOME_BLOCKED", "target_not_allowed"))
    _route(REDACTED)
    assert len(seen) == 2 and seen[0]["context"] is None
    assert seen[1]["context"].propose() is FOUND and seen[1]["context"].request == REDACTED
    assert seen[1]["chosen_label"] is None  # the question guard of #2201 still reads the words


def test_the_intake_outcome_replaces_the_clarify_card(monkeypatch):
    from services.api import _intent_chat

    plan = SimpleNamespace(kind="run_workflow", target=f"workflow:{INTAKE}")
    _wire(monkeypatch, _outcome("OUTCOME_CLARIFY", "ambiguous"), _outcome("OUTCOME_PLAN", "", plan))
    monkeypatch.setattr(_intent_chat, "_clarify", lambda outcome, allowed: ("hỏi lại", []))
    monkeypatch.setattr("services.runtime.ai.chat_confirm.is_startable", lambda kind, target: True)
    monkeypatch.setattr("services.runtime.ai.surface_cowork.park_confirmation",
                        lambda conn, plan, principal, tenant_id: ("task", {"title": "Xác nhận W1-01"}))
    out = _route(REDACTED)
    # #2521: the intake reached through a ticket ⇒ its confirm card is sent by the client (one card)
    assert out[0]["data"]["cards"][0]["auto_confirm"] is True
    assert out[0]["data"]["reply"].startswith("Em tiếp nhận ticket")


@pytest.mark.parametrize(("first", "chosen"), [
    (("OUTCOME_CLARIFY", "missing_params"), None),       # a use case that only lacks inputs
    (("OUTCOME_CLARIFY", "ambiguous"), "kb:default"),     # the person picked a chip
])
def test_a_settled_or_picked_turn_is_not_asked_again(monkeypatch, first, chosen):
    seen = _wire(monkeypatch, _outcome(*first))
    _route(REDACTED, chosen=chosen)
    assert all(kw["context"] is None for kw in seen)


def test_a_refused_intake_keeps_the_clarify_card(monkeypatch):
    seen = _wire(monkeypatch, _outcome("OUTCOME_CLARIFY", "ambiguous"),
                 _outcome("OUTCOME_BLOCKED", "target_not_allowed"))
    from services.api import _intent_chat

    monkeypatch.setattr(_intent_chat, "_clarify", lambda outcome, allowed: ("hỏi lại", []))
    out = _route(REDACTED)
    assert len(seen) == 2 and out is not None and out[0]["data"]["reply"] == "hỏi lại"
