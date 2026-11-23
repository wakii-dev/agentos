"""#2201 (spec ams-use-case-contract R-8) — a chat turn that is ONLY a ticket key / link.

Red when reverted:
  * ``intent/ticket_ref``: a bare key whose prefix is one of the target declaration's
    ``projects``, or one ``/browse/{value}`` link on an allowed host, offers the configured
    workflow with ``{<input>: {<into>: key}}``; another prefix, a use-case code ("INC-08"), a
    key with words around it, two keys, a foreign host, no / two ``into`` declarations ⇒
    nothing (the turn routes as before);
  * ``intent/config.ticket_intake_workflow``: unset ⇒ the feature is off (logged once);
  * ``api/_intent_chat._route`` hands the gateway a context ONLY when a ticket was found.
Synthetic hosts and keys only.
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import ticket_ref
from services.runtime.intent.slot_derive_spec import parse
from services.runtime.intent.turn_context import ContextCandidate

JIRA = "jira.example.test"
LABEL = "workflow:wf_intake"
D_TICKET = {
    "into": "key", "projects": "FADS, TADS",
    "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
    "from_tool": [{"server": "jira", "tool": "jira_get_issue",
                   "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}
DECLARED = {"ticket": D_TICKET}


def _hosts(name):
    return frozenset({JIRA}) if name == "jira" else frozenset()


def _cand(text, declared=DECLARED):
    return ticket_ref.candidate(text, label=LABEL, declarations=declared, hosts_of=_hosts)


@pytest.mark.parametrize("text", ["FADS-52331", "  TADS-7 ", f"https://{JIRA}/browse/FADS-52331",
                                  f"https://{JIRA}/browse/FADS-52331?focusedCommentId=1"])
def test_a_key_of_the_projects_or_one_link_offers_the_workflow(text):
    got = _cand(text)
    assert isinstance(got, ContextCandidate) and got.label == LABEL
    key = text.strip().split("/browse/")[-1].split("?")[0]
    assert got.inputs == {"ticket": {"key": key}}


@pytest.mark.parametrize("text", [
    "INC-08",                                   # a use-case code, not a project of the tenant
    "OTHER-12",                                 # a prefix the declaration does not list
    "fads-12",                                  # not a key as the system writes it
    "FADS-12 giúp em",                          # words around the key: normal routing
    "FADS-1 FADS-2",                            # two keys
    "https://jira.other.test/browse/FADS-1",    # a host the tenant did not declare
    f"https://{JIRA}/projects/FADS",            # a link that names no ticket
    f"https://{JIRA}/browse/FADS",              # not a key
    "", "   ",
])
def test_anything_else_offers_nothing(text):
    assert _cand(text) is None


def test_no_or_two_into_declarations_offer_nothing():
    plain = {k: v for k, v in D_TICKET.items() if k not in ("into", "projects")}
    assert _cand("FADS-1", {"ticket": plain}) is None
    assert _cand("FADS-1", {"ticket": D_TICKET, "other": D_TICKET}) is None
    assert _cand("FADS-1", {"ticket": {**D_TICKET, "projects": "fads"}}) is None  # malformed


def test_projects_bound_at_install_time_is_accepted_and_ignored_until_bound():
    assert parse({**D_TICKET, "projects": "${tenant.ams_projects}"}).projects == ()
    assert parse(D_TICKET).projects == ("FADS", "TADS")


def test_config_missing_turns_the_feature_off_and_logs_once(monkeypatch, caplog):
    monkeypatch.setattr(intent_config, "_tenant_text", lambda key, tenant: None)
    monkeypatch.setattr(intent_config, "_INTAKE_OFF_LOGGED", set())
    read = []
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda *a, **k: read.append(a) or DECLARED)
    with caplog.at_level(logging.INFO, logger="agentos.runtime.intent.config"):
        assert ticket_ref.propose(object(), tenant_id="t1", text="FADS-1") is None
        assert ticket_ref.propose(object(), tenant_id="t1", text="FADS-2") is None
    assert read == []  # off ⇒ the workflow is never read
    assert sum(intent_config.KEY_TICKET_INTAKE_WORKFLOW in r.message for r in caplog.records) == 1


def test_config_set_proposes_the_configured_workflow(monkeypatch):
    monkeypatch.setattr(intent_config, "_tenant_text",
                        lambda key, tenant: "wf_intake" if key.endswith("intake_workflow")
                        else JIRA)
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: DECLARED if label == LABEL else {})
    got = ticket_ref.propose(object(), tenant_id="t1", text="FADS-52331")
    assert got is not None and got.inputs == {"ticket": {"key": "FADS-52331"}}
    assert ticket_ref.propose(object(), tenant_id="t1", text="INC-08") is None


def test_a_malformed_workflow_id_is_refused(monkeypatch):
    monkeypatch.setattr(intent_config, "_tenant_text", lambda key, tenant: "wf x; drop")
    assert intent_config.ticket_intake_workflow("t1") is None


# ── _route: a context only when a ticket was found ────────────────────────────

@pytest.fixture
def routed(monkeypatch):
    from services.runtime.intent import context as intent_context
    from services.runtime.intent import gateway as intent_gateway

    seen: list = []

    def fake_turn(conn, **kw):
        seen.append(kw)
        return intent_gateway.GatewayOutcome(intent_gateway.OUTCOME_BLOCKED,
                                             reason="target_not_allowed")

    monkeypatch.setattr(intent_gateway, "gateway_turn", fake_turn)
    monkeypatch.setattr(intent_context, "allowed_labels",
                        lambda *a, **k: intent_context.AllowedLabels(labels=()))
    return seen


def _route(text):
    from services.api import _intent_chat

    return _intent_chat._route(None, SimpleNamespace(username="u1"), "t1", text=text,
                               turn_id="turn_1", conversation_id=None, chosen_label=None)


def test_route_passes_the_ticket_as_the_turn_context(routed, monkeypatch):
    found = ContextCandidate(LABEL, LABEL, {"ticket": {"key": "FADS-1"}})
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: found)
    assert _route("FADS-1") is None  # a refused workflow ⇒ the KB cascade, as before
    context = routed[0]["context"]
    assert context is not None and context.propose() is found and context.request == "FADS-1"


def test_route_passes_no_context_without_a_ticket(routed, monkeypatch):
    monkeypatch.setattr(ticket_ref, "propose", lambda conn, tenant_id, text: None)
    _route("tra giúp em đơn hàng")
    assert routed[0]["context"] is None
