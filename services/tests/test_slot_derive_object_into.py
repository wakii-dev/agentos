"""#2201 (spec ams-use-case-contract R-8) — ``x-agentos-derive.into``: an OBJECT input.

S4 never fills an object input from text. With ``into`` the field is read from the turn's
context (``given[<input>][<into>]``) or from a link, verified by the declared link steps as
the requester through the one read door, and set as ``{<into>: value}``. Red when reverted:
  * grammar: ``into`` / ``projects`` parse; ``into`` needs ``from_url`` and is never read
    from another input; a malformed prefix is refused;
  * a given key is verified (the system's spelling kept) — a read that does not find it, an
    account refusal or a fault DROPS the input and leaves the reason (verbatim) to ask;
  * a link fills ``{<into>: key}``;
  * a tool the tenant's policy does not call a no-approval read is refused BEFORE any call.
Synthetic hosts and keys only.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from services.runtime.intent import slot_derive
from services.runtime.intent.slot_derive_spec import DeriveSpecError, parse
from services.runtime.intent.slots import spec_from_input
from services.runtime.tools.mcp_client_hub import McpCallError

JIRA = "jira.example.test"
D_TICKET = {
    "into": "key", "projects": "FADS",
    "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
    "from_tool": [{"server": "jira", "tool": "jira_get_issue",
                   "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}
SPECS = (spec_from_input({"name": "ticket", "type": "object", "label": "Ticket Jira",
                          "required": True}),)
ISSUES = {"FADS-1234": {"key": "FADS-1234", "summary": "Tra đơn"}}


@pytest.fixture
def calls(monkeypatch):
    seen: list = []

    async def fake(conn, step, args, **kw):
        seen.append((step.tool, dict(args), kw.get("principal_sub")))
        key = args["issue_key"]
        if key.startswith("DENY-"):
            raise McpCallError("Không có quyền đọc ticket.", reason="auth")
        if key.startswith("BOOM-"):
            raise RuntimeError("vault not set up")
        hit = [v for k, v in ISSUES.items() if k.casefold() == key.casefold()]
        if not hit:
            raise McpCallError("Issue does not exist", reason="http")
        return hit[0]

    monkeypatch.setattr(slot_derive, "call_read_tool", fake)
    monkeypatch.setattr(slot_derive, "tenant_today", lambda tenant_id: date(2026, 11, 19))
    return seen


def _derive(text="", given=None):
    return slot_derive.prepare(
        None, SPECS, label="workflow:wf", tenant_id="t1", text=text, given=given,
        principal_token="tok", principal_sub="asker", declarations={"ticket": D_TICKET},
        hosts_of=lambda tenant, name: frozenset({JIRA}) if name == "jira" else frozenset())


# ── grammar ───────────────────────────────────────────────────────────────────

def test_into_and_projects_parse():
    derive = parse(D_TICKET)
    assert derive.into == "key" and derive.projects == ("FADS",)
    assert parse({k: v for k, v in D_TICKET.items() if k != "projects"}).projects == ()


@pytest.mark.parametrize("raw", [
    {**D_TICKET, "into": "not a name"},
    {**D_TICKET, "into": 3},
    {"into": "key", "from_slot": {"slot": "x", "pattern": "^(?P<value>.+)$"}},  # one tier
    {**D_TICKET, "projects": "fads"},
    {**D_TICKET, "projects": ""},
    {k: v for k, v in D_TICKET.items() if k != "into"},  # projects without into
    {k: v for k, v in D_TICKET.items() if k != "from_tool"},  # review P1-2: never unread
    {**D_TICKET, "from_tool": [{**D_TICKET["from_tool"][0], "verify": False}]},
    {**D_TICKET, "from_tool": [{**D_TICKET["from_tool"][0],
                                "args": {"issue_key": "{value}", "p": "{query.x}"}}]},
])
def test_malformed_into_declarations_are_refused(raw):
    with pytest.raises(DeriveSpecError):
        parse(raw)


# ── the given value is verified as the requester ─────────────────────────────

def test_a_given_key_is_verified_and_kept_in_the_systems_spelling(calls):
    derived = _derive(given={"ticket": {"key": "fads-1234", "other": 1}})
    assert derived.given == {"ticket": {"key": "FADS-1234", "other": 1}}
    assert derived.reasons == {}
    assert calls == [("jira_get_issue", {"issue_key": "fads-1234"}, "asker")]


@pytest.mark.parametrize(("key", "words"), [
    ("FADS-9999", "Em chưa đọc được «FADS-9999» lúc này"),        # http: try later
    ("DENY-1", "bằng tài khoản của anh chị"),                       # the asker's account
    ("BOOM-1", "Em chưa đọc được «BOOM-1» lúc này"),              # any other fault
])
def test_a_key_the_read_does_not_confirm_is_dropped_with_the_reason(calls, key, words):
    derived = _derive(given={"ticket": {"key": key}})
    assert "ticket" not in derived.given
    assert words in derived.reasons["ticket"] and "Ticket Jira" in derived.reasons["ticket"]


def test_a_verify_mismatch_is_dropped_with_the_reason(calls, monkeypatch):
    async def other(conn, step, args, **kw):
        return {"key": "FADS-1"}

    monkeypatch.setattr(slot_derive, "call_read_tool", other)
    derived = _derive(given={"ticket": {"key": "FADS-1234"}})
    assert "ticket" not in derived.given
    assert "không thấy «FADS-1234» trên hệ thống" in derived.reasons["ticket"]


def test_a_link_fills_the_object(calls):
    derived = _derive(f"https://{JIRA}/browse/FADS-1234")
    assert derived.given == {"ticket": {"key": "FADS-1234"}}
    assert derived.derived == ("ticket",)


def test_no_link_and_no_object_reads_nothing(calls):
    derived = _derive("FADS-1234 giúp em")
    assert derived.given == {} and calls == []


def test_a_tool_that_is_not_a_no_approval_read_is_refused_before_any_call(monkeypatch):
    from services.runtime.tools import mcp_client_hub, mcp_policy

    called: list = []

    async def hub(*a, **k):
        called.append(k)
        return SimpleNamespace(output={"key": "FADS-1234"})

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", lambda *a, **k: SimpleNamespace(
        effects="write", delegation_level="L3"))
    monkeypatch.setattr(mcp_client_hub, "call_tool", hub)
    derived = slot_derive.prepare(
        None, SPECS, label="workflow:wf", tenant_id="t1", text="",
        given={"ticket": {"key": "FADS-1234"}}, principal_token="tok", principal_sub="asker",
        declarations={"ticket": D_TICKET}, hosts_of=lambda tenant, name: frozenset(),
        worker_id="w1")
    assert called == [] and "ticket" not in derived.given
    assert "Ticket Jira" in derived.reasons["ticket"]
    assert derived.reads.read_errors == {"ticket": "refused"}


def test_a_declaration_with_no_verify_step_never_keeps_the_given_value(calls):
    """Review P1-2, runtime half: even a declaration that escaped the grammar (no verify
    step on ``{value}`` alone) keeps nothing — fail closed, no read is called."""
    from dataclasses import replace

    from services.runtime.intent import slot_derive_into

    derive = parse(D_TICKET)
    unverified = replace(derive, steps=(replace(derive.steps[0], verify=False),))
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1", principal_token="tok",
                                  principal_sub="asker", declarations={})
    value, reason = slot_derive_into._verified(SPECS[0], unverified, "FADS-1234", reads)
    assert value is None and "không kiểm được" in reason and calls == []
