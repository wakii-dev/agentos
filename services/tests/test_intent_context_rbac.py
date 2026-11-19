"""#2201 (spec ams-use-case-contract R-8) — a workflow the turn's CONTEXT offers obeys RBAC.

``AllowedLabels.with_label`` adds the label a context offers, so before this fix a pasted
ticket could reach a workflow the person may not run. Red when reverted:
  * ``gateway.gateway_turn``: a context-offered ``workflow:*`` label not in ``allowed`` ⇒
    ``blocked`` / ``target_not_allowed`` (as a pinned label), before any S4 read;
  * an allowed one compiles the plan with the object input verified as the asker
    (``x-agentos-derive.into``); a key the read does not confirm ⇒ ``missing_params`` with
    the reason, verbatim, in the question.
REAL: Postgres (workflow row, tenant config), the gateway S0–S5. Doubles: the read tool.
"""
from __future__ import annotations

import json
from datetime import date

import pytest

from services.runtime.intent import config as intent_config
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent import slot_derive, slot_options, slots
from services.runtime.intent.context import AllowedLabels
from services.runtime.intent.turn_context import ContextCandidate, TurnContext
from services.runtime.tools.mcp_client_hub import McpCallError

TENANT = "fptshop"
JIRA = "jira.example.test"
LABEL = "workflow:wf_intake_2201"
D_TICKET = {
    "into": "key", "projects": "FADS",
    "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
    "from_tool": [{"server": "jira", "tool": "jira_get_issue",
                   "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}


class Asker:
    username = "asker.one"
    departments = ("ops",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ()
    domain = "ops"
    is_admin = False


@pytest.fixture
def intake_db(pg_conn, monkeypatch):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(pg_conn, get_embedding_dim())
    inputs = [{"name": "ticket", "type": "object", "label": "Ticket Jira", "required": True,
               slot_derive.DERIVE_KEY: D_TICKET}]
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES (%s, %s, 'Điều phối ticket',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (LABEL.split(":", 1)[1], TENANT, "owner.one", json.dumps({"inputs": inputs})))
    pg_conn.commit()
    seen: list = []

    async def fake(conn, step, args, **kw):
        seen.append((dict(args), kw.get("principal_sub")))
        if args["issue_key"] != "FADS-1234":
            raise McpCallError("Issue does not exist", reason="http")
        return {"key": "FADS-1234"}

    monkeypatch.setattr(slot_derive, "call_read_tool", fake)
    monkeypatch.setattr(slots, "tenant_today", lambda tenant_id, now=None: date(2026, 11, 19))
    monkeypatch.setattr(intent_config, "derive_hosts",
                        lambda tenant, name: frozenset({JIRA}) if name == "jira" else frozenset())
    return pg_conn, seen


def _turn(conn, key, allowed):
    offered = ContextCandidate(LABEL, LABEL, {"ticket": {"key": key}})
    return intent_gateway.gateway_turn(
        conn, principal=Asker(), surface="kb_chat", text=key, tenant_id=TENANT,
        allowed=allowed, audit=False, principal_token="tok",
        context=TurnContext(lambda: offered, request=key))


def test_a_workflow_the_person_may_not_run_is_refused(intake_db):
    conn, seen = intake_db
    outcome = _turn(conn, "FADS-1234", AllowedLabels(labels=("kb:faq",)))
    assert outcome.outcome == intent_gateway.OUTCOME_BLOCKED
    assert outcome.reason == "target_not_allowed" and outcome.label == LABEL
    assert outcome.plan is None and seen == []  # refused before any read


def test_an_allowed_workflow_gets_the_verified_ticket(intake_db):
    conn, seen = intake_db
    allowed = AllowedLabels(labels=(LABEL,), titles={LABEL: "Điều phối ticket"})
    outcome = _turn(conn, "FADS-1234", allowed)
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN, outcome
    assert outcome.label_source == "context"
    assert outcome.plan.params == {"ticket": {"key": "FADS-1234"}}
    assert seen == [({"issue_key": "FADS-1234"}, "asker.one")]  # read as the asker


def test_a_ticket_the_read_does_not_confirm_is_asked_with_the_reason(intake_db):
    conn, _ = intake_db
    allowed = AllowedLabels(labels=(LABEL,), titles={LABEL: "Điều phối ticket"})
    outcome = _turn(conn, "FADS-9999", allowed)
    assert outcome.outcome == intent_gateway.OUTCOME_CLARIFY
    assert outcome.reason == "missing_params" and outcome.plan.missing == ("ticket",)
    reason = outcome.plan.context_refs[slot_options.REASONS_KEY]["ticket"]
    assert "«FADS-9999»" in reason and reason in outcome.question


def test_a_capped_workflow_family_is_checked_on_the_exact_label(intake_db):
    """Review P2: past ``MAX_PER_FAMILY`` a workflow the person MAY run is missing from
    ``allowed``; it is checked with the same workflow query, narrowed to that id — refused
    only on that evidence (a personal workflow of someone else stays refused)."""
    conn, seen = intake_db
    capped = AllowedLabels(labels=("kb:faq",), capped=("workflow",))
    outcome = _turn(conn, "FADS-1234", capped)
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN, outcome
    assert outcome.plan.params == {"ticket": {"key": "FADS-1234"}}
    with conn.cursor() as cur:
        cur.execute("UPDATE workflows SET visibility = 'personal' WHERE id = %s",
                    (LABEL.split(":", 1)[1],))
    conn.commit()
    outcome = _turn(conn, "FADS-1234", capped)
    assert outcome.outcome == intent_gateway.OUTCOME_BLOCKED
    assert outcome.reason == "target_not_allowed"
