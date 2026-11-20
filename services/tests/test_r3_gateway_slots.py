"""T-11 wired into S4 + the confirm card; T-21 tenant switch for Stage B.

Red when reverted:
  * the gateway fills a typed workflow input from the turn (pinned label, real
    ``workflows`` row on PG) and records where each value came from;
  * an ambiguous turn leaves the input missing ⇒ the turn asks (missing_params) — an
    OPTIONAL input the turn states an ambiguous code for too, once (#2076);
  * the confirm card flags a value read from the chat so the person checks it;
  * R-21: a ticket typed in the sentence fills the project (key prefix) and the ticket
    type (read as the requester) in the same turn — neither is asked; with no ticket the
    form asks it and shows those two as optional (a blank sent back is read, not run);
  * Stage B runs only when BOTH the tier is deployed and ``intent.decision_enabled`` is
    on for the tenant (default off — R-0 / ADR-0094).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import chat_cards
from services.runtime.intent import config as intent_config
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent import slots, stage_b
from services.runtime.intent.schema_ddl import apply_to

TENANT = "fptshop"
OWNER = "finance.lead"
INPUTS = ('[{"name": "ngay", "type": "date", "label": "Ngày đối soát"},'
          ' {"name": "bank", "type": "enum", "values": ["MBBank", "VNPay"],'
          ' "label": "Ngân hàng"}]')


class FakePrincipal:
    username = OWNER
    departments = ("finance",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("fin-ops",)
    domain = "finance"
    is_admin = False


@pytest.fixture
def intent_db(pg_conn, monkeypatch):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES ('wf_recon', %s, 'Đối soát',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (TENANT, OWNER, '{"inputs": ' + INPUTS + "}"))
    pg_conn.commit()
    monkeypatch.setattr(slots, "tenant_today",
                        lambda tenant_id, now=None: __import__("datetime").date(2026, 10, 25))
    return pg_conn


def _turn(conn, text):
    return intent_gateway.gateway_turn(
        conn, principal=FakePrincipal(), surface="cowork", text=text, tenant_id=TENANT,
        chosen_label="workflow:wf_recon", audit=False)


def test_the_gateway_fills_typed_inputs_from_the_turn(intent_db):
    outcome = _turn(intent_db, "đối soát MBBank hôm qua giúp em")
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN
    assert outcome.plan.params == {"ngay": "2026-10-24", "bank": "MBBank"}
    assert outcome.plan.context_refs["slot_sources"] == {"ngay": "text", "bank": "text"}


def test_an_ambiguous_turn_asks_instead_of_guessing(intent_db):
    outcome = _turn(intent_db, "đối soát MBBank hôm qua và hôm nay")
    assert outcome.outcome == intent_gateway.OUTCOME_CLARIFY
    assert outcome.reason == "missing_params"
    assert outcome.plan.missing == ("ngay",)
    assert outcome.plan.context_refs["slot_ambiguous"] == ["ngay"]


def test_the_confirm_card_flags_a_value_read_from_the_chat(intent_db):
    plan = _turn(intent_db, "đối soát VNPay hôm nay").plan
    card = chat_cards.confirm_from_plan(
        plan, definition={"inputs": [{"name": "ngay", "label": "Ngày đối soát"},
                                     {"name": "bank", "label": "Ngân hàng"}]})
    labels = {r["value"]: r["label"] for r in card["rows"]}
    assert labels["2026-10-25"] == "Ngày đối soát" + chat_cards.AUTO_FILLED_SUFFIX
    assert labels["VNPay"].endswith(chat_cards.AUTO_FILLED_SUFFIX)


TICKET_INPUTS = [
    {"name": "order_code", "label": "Mã đơn hàng",
     "pattern": "^(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9][A-Za-z0-9_-]{5,63}$"},
    {"name": "issue_key", "label": "Mã ticket Jira", "pattern": "^[A-Z][A-Z0-9_]+-[A-Z0-9]+$",
     "x-agentos-derive": {"from_url": {"hosts_config": "atlassian",
                                       "path": ["/browse/{value}"]}}},
    {"name": "project_key", "label": "Project Jira", "x-agentos-derive": {
        "from_slot": {"slot": "issue_key", "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"}}},
    {"name": "issue_type", "label": "Loại ticket", "x-agentos-derive": {"from_tool": [{
        "server": "jira-requester-read", "tool": "jira_get_issue",
        "args": {"issue_key": "{slot.issue_key}"}, "take": "/issuetype"}]}},
]


def test_a_ticket_in_the_sentence_fills_the_project_and_the_type(intent_db, monkeypatch):
    import json

    from services.runtime.intent import slot_derive

    with intent_db.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES ('wf_ticket', %s, 'Tra đơn',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (TENANT, OWNER, json.dumps({"inputs": TICKET_INPUTS})))
    intent_db.commit()
    reads: list = []

    async def stub(conn, step, args, **kw):
        reads.append((step.tool, dict(args), kw["principal_token"]))
        return {"key": args["issue_key"], "issuetype": "Service Request"}

    monkeypatch.setattr(slot_derive, "call_read_tool", stub)
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="tra giúp em đơn 314381061191793593393161, ticket FADS-1234",
        tenant_id=TENANT, chosen_label="workflow:wf_ticket", audit=False,
        principal_token="tok")
    plan = outcome.plan
    assert "project_key" not in plan.missing and "issue_type" not in plan.missing
    assert (plan.params["project_key"], plan.params["issue_type"]) == (
        "FADS", "Service Request")
    sources = plan.context_refs["slot_sources"]
    assert (sources["project_key"], sources["issue_type"]) == ("slot", "slot")
    assert plan.context_refs["slot_derived_from"] == {"project_key": "issue_key",
                                                      "issue_type": "issue_key"}
    assert reads == [("jira_get_issue", {"issue_key": "FADS-1234"}, "tok")]


def test_a_form_without_the_ticket_lets_its_inputs_be_left_blank(intent_db, monkeypatch):
    """R-21 review: no ticket ⇒ the form asks it, the inputs read from it are optional
    with a note; the follow-up turn (ticket + blanks) reads both — never runs blank."""
    import json
    from datetime import date

    from services.runtime.ai.chat_card_form import missing_form
    from services.runtime.intent import slot_derive

    definition = {"inputs": TICKET_INPUTS}
    with intent_db.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES ('wf_ticket', %s, 'Tra đơn',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (TENANT, OWNER, json.dumps(definition)))
    intent_db.commit()

    async def stub(conn, step, args, **kw):
        return {"key": args["issue_key"], "issuetype": "Service Request"}

    monkeypatch.setattr(slot_derive, "call_read_tool", stub)

    def turn(text, inputs=None):
        return intent_gateway.gateway_turn(
            intent_db, principal=FakePrincipal(), surface="cowork", text=text,
            tenant_id=TENANT, chosen_label="workflow:wf_ticket", audit=False,
            principal_token="tok", inputs=inputs)

    first = turn("tra giúp em đơn 314381061191793593393161")
    assert {"issue_key", "project_key", "issue_type"} <= set(first.plan.missing)
    card = missing_form(definition, first.plan, title="Tra đơn", text="",
                        today=date(2026, 10, 25))
    fields = {f["name"]: f for f in card["fields"]}
    assert fields["issue_key"]["required"] is True
    assert [fields[n]["required"] for n in ("project_key", "issue_type")] == [False, False]
    # #2113: one note per source, on the first field read from it — never repeated.
    assert fields["project_key"]["note"] == (
        "Để trống ô này và «Loại ticket», em tự lấy từ «Mã ticket Jira».")
    assert "note" not in fields["issue_type"]
    second = turn("", inputs={"order_code": "314381061191793593393161",
                              "issue_key": "FADS-1234", "project_key": "",
                              "issue_type": ""})
    assert second.plan.missing == ()
    assert (second.plan.params["project_key"], second.plan.params["issue_type"]) == (
        "FADS", "Service Request")


def test_an_ambiguous_optional_code_is_asked_once_then_never_dropped(intent_db):
    """#2076: the AMS log-trace inputs (order + payment codes share one pattern). A cue
    fills the order code; a bare code asks BOTH optional slots on the form; the form's
    answer runs with the code where the person put it, and is not asked again."""
    import json
    from pathlib import Path

    pack = json.loads((Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs"
                       / "ams-log-trace.json").read_text(encoding="utf-8"))
    definition = pack["workflows"][0]["definition"]
    with intent_db.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES ('wf_trace', %s, 'Truy vết',"
            " '', %s, 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (TENANT, OWNER, json.dumps(definition)))
    intent_db.commit()
    code = "312811048811794648221253"

    def turn(text, inputs=None):
        return intent_gateway.gateway_turn(
            intent_db, principal=FakePrincipal(), surface="cowork", text=text,
            tenant_id=TENANT, chosen_label="workflow:wf_trace", audit=False, inputs=inputs)

    cued = turn(f"truy vết thao tác log center cho đơn {code} ticket TEST-3").plan
    assert (cued.params["order_code"], cued.params["ticket_key"]) == (code, "TEST-3")
    assert "payment_trans_code" not in (*cued.params, *cued.missing)
    bare = turn(f"truy vết log center cho {code} ticket TEST-3")
    assert bare.reason == "missing_params"
    assert {"order_code", "payment_trans_code"} <= set(bare.plan.missing)
    answered = turn(f"truy vết log center cho {code} ticket TEST-3",
                    inputs={"as_of": "2026-10-25", "order_code": code}).plan
    assert answered.missing == () and answered.params["order_code"] == code
    assert "payment_trans_code" not in answered.params


def test_stage_b_needs_the_tier_and_the_tenant_switch(monkeypatch):
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: True)
    off = intent_config.IntentSettings()
    assert off.decision_enabled is False
    assert stage_b.decision_enabled(off) is False
    on = intent_config.IntentSettings(decision_enabled=True)
    assert stage_b.decision_enabled(on) is True
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: False)
    assert stage_b.decision_enabled(on) is False


def test_the_tenant_switches_are_read_per_turn(monkeypatch):
    values = {intent_config.KEY_DECISION_ENABLED: "true",
              intent_config.KEY_SLOT_MODEL_FILL: "on"}
    monkeypatch.setattr(intent_config, "_tenant_text", lambda key, t: values.get(key))
    loaded = intent_config.load(TENANT)
    assert (loaded.decision_enabled, loaded.slot_model_fill) == (True, True)
