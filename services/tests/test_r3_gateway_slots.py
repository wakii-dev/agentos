"""T-11 wired into S4 + the confirm card; T-21 tenant switch for Stage B.

Red when reverted:
  * the gateway fills a typed workflow input from the turn (pinned label, real
    ``workflows`` row on PG) and records where each value came from;
  * an ambiguous turn leaves the input missing ⇒ the turn asks (missing_params);
  * the confirm card flags a value read from the chat so the person checks it;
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
