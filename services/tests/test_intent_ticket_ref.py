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


# ── #3077: a ticket of ANOTHER chain is refused, from ONE source (ams_pl_tenant) ─────────────
#
# Red when reverted: ``match`` link branch without the ``derive.projects`` check (the real
# fptshop declaration read the VADS link, VADS-35416 on CI); ``other_chain`` / ``project_tenant``
# (no refusal; a project with 0 or 2 tenants must choose none); the pack's hand-written
# ``ams_projects`` lists drifting from ``ams_pl_tenant``.
import json as _json
from pathlib import Path as _Path

_PACK = _Path(__file__).resolve().parents[2] / (
    "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
REQS = frozenset({"reqs.frt.vn"})

def _w1() -> dict:
    return _json.loads(_PACK.read_text("utf-8"))

def _w1_derive(tenant: str):
    """The W1-01 ``ticket`` declaration with the tenant's ``ams_projects`` bound, as installed."""
    pack = _w1()
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    raw = next(i for i in wf["definition"]["inputs"] if i["name"] == "ticket")["x-agentos-derive"]
    projects = pack["deployment"]["tenant_params"][tenant]["ams_projects"]
    return {**raw, "projects": projects}

def _real_table() -> list[dict]:
    return next(t for t in _w1()["tables"] if t["name"] == "ams_pl_tenant")["rows"]

def test_3077_reproduction_the_real_fptshop_intake_does_not_read_a_vads_link_or_key():
    derive = parse(_w1_derive("fptshop"))
    assert derive.projects == ("FADS",)
    assert ticket_ref.match("https://reqs.frt.vn/browse/VADS-35416", derive, REQS) is None
    assert ticket_ref.match("VADS-35416", derive, REQS) is None
    assert ticket_ref.match("https://reqs.frt.vn/browse/FADS-1", derive, REQS) == "FADS-1"
    lc = parse(_w1_derive("long_chau"))
    assert ticket_ref.match("https://reqs.frt.vn/browse/VADS-35416", lc, REQS) == "VADS-35416"

def test_3077_project_tenant_gives_one_tenant_or_none():
    rows = [{"project": "A", "pl": "1", "tenant": "t1"}, {"project": "A", "pl": "2", "tenant": "t1"},
            {"project": "B", "pl": "1", "tenant": "t1"}, {"project": "B", "pl": "2", "tenant": "t2"},
            {"project": "C", "pl": "1", "tenant": ""}]
    assert ticket_ref.project_tenant(rows, "A") == "t1"
    assert ticket_ref.project_tenant(rows, "B") is None      # two tenants ⇒ none chosen
    assert ticket_ref.project_tenant(rows, "C") is None      # empty tenant
    assert ticket_ref.project_tenant(rows, "Z") is None      # not in the table
    assert ticket_ref.project_tenant(None, "A") is None

@pytest.fixture
def chain(monkeypatch):
    """A conn-less wiring of ``other_chain`` for the session tenant ``fptshop``."""
    from services.runtime.workforce_seed import pack_tables

    state = {"derive": _w1_derive("fptshop"), "rows": _real_table()}
    monkeypatch.setattr(intent_config, "ticket_intake_workflow", lambda tenant: "wf_ams_w1_01.x")
    monkeypatch.setattr(intent_config, "derive_hosts", lambda tenant, name: REQS)
    monkeypatch.setattr("services.runtime.intent.slot_derive.declared",
                        lambda conn, label, tenant_id: {"ticket": state["derive"]})
    monkeypatch.setattr(pack_tables, "read_table",
                        lambda store, conn, tenant, name, version=None: {"rows": state["rows"]})
    monkeypatch.setattr("services.runtime.tenant_registry.get_tenant",
                        lambda slug: {"sub_label": "FRT · Long Châu"} if slug == "long_chau" else None)
    return state

def _other(text, tenant="fptshop"):
    return ticket_ref.other_chain(object(), tenant_id=tenant, text=text)

@pytest.mark.parametrize("text", ["https://reqs.frt.vn/browse/VADS-35416", "VADS-35416",
                                  "xem giúp VADS-35416 với"])
def test_3077_a_vads_ticket_on_fptshop_is_another_chain(chain, text):
    assert _other(text) == ticket_ref.OtherChain("VADS-35416", "long_chau")

def test_3077_the_refusal_names_the_right_chain(chain):
    copy = ticket_ref.other_chain_refusal(ticket_ref.OtherChain("VADS-35416", "long_chau"))
    assert copy == ("Ticket VADS-35416 thuộc chuỗi Long Châu. Anh/chị đăng nhập bằng tài khoản "
                    "Long Châu rồi dán lại ticket.")

def test_3077_own_chain_and_no_ticket_are_unchanged(chain):
    assert _other("FADS-1") is None and _other("https://reqs.frt.vn/browse/FADS-1") is None
    assert _other("tra giúp em đơn hàng") is None
    assert _other("VADS-1 và VADS-2") is None            # two tickets: no single chain to name
    chain["derive"] = _w1_derive("long_chau")
    assert _other("VADS-35416", tenant="long_chau") is None

def test_3077_a_project_with_no_or_two_tenants_chooses_no_chain(chain):
    chain["rows"] = [r for r in _real_table() if r["project"] != "VADS"]
    assert _other("VADS-35416") is None                  # not in the table
    chain["rows"] = _real_table() + [{"project": "VADS", "pl": "X", "tenant": "fptshop"}]
    assert _other("VADS-35416") is None                  # two tenants

def test_3077_an_unreadable_table_chooses_no_chain(chain, monkeypatch):
    from services.runtime.workforce_seed import pack_tables

    def boom(*a, **k):
        raise pack_tables.PackTableError("not installed")

    monkeypatch.setattr(pack_tables, "read_table", boom)
    assert _other("VADS-35416") is None

def test_3077_the_packs_ams_projects_lists_agree_with_ams_pl_tenant():
    by_tenant: dict[str, set[str]] = {}
    for row in _real_table():
        by_tenant.setdefault(row["tenant"], set()).add(row["project"])
    params = _w1()["deployment"]["tenant_params"]
    assert set(params) == set(by_tenant)
    for tenant, values in params.items():
        listed = {p for p in values["ams_projects"].replace(",", " ").split()}
        assert listed == by_tenant[tenant], (tenant, listed, by_tenant[tenant])
