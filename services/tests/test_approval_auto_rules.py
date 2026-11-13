"""Auto-approve rule per (tenant, workflow, approval step) — spec
auto-approve-and-access-confirmation R-A1..R-A7 (``services/runtime/approval_auto_rules.py``).

Red when reverted:
  * R-A7 eligibility            → ``test_step_refusal_*``
  * rule store (one live / step) → ``test_enable_restamps_and_disable_soft_deletes``
  * R-A6 enabler checks          → ``test_check_enabler_*``
  * R-A5 BYOT on behalf of       → ``test_approver_of_names_the_enabler_of_an_auto_decision``
  * R-A4 engine branch           → ``test_record_governed_approval_auto_approves_by_rule``
"""
from __future__ import annotations

import json

import pytest

from services.runtime import approval_auto_rules as rules
from services.runtime.migrations.approval_auto_rules import apply_postgres as apply_rules
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_person_pat import approver_of

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKFLOW,
    future,
    mcp_step,
    seed,
    vault,
)

ENABLER = "enabler.sub"
ADMIN_SERVER = "tracker-admin"


def _write(step_id: str, depends_on: list[str]) -> dict:
    return {"id": step_id, "activity": "mcp_call", "depends_on": depends_on,
            "inputs": {"server": "jira", "tool": "add_comment"}}


# ── R-A7 (pure) ──────────────────────────────────────────────────────────────

FLAG = rules.ALLOW_FLAG


def test_step_refusal_allowlist_default_deny():
    d = {"steps": [{"id": "a", "type": "approval"}, {"id": "n", "depends_on": ["a"]}]}
    assert rules.step_refusal(d, "a") == rules.NOT_ALLOWED
    d["steps"][0][FLAG] = "true"  # only a real boolean opts in
    assert rules.step_refusal(d, "a") == rules.NOT_ALLOWED
    d["steps"][0][FLAG] = True
    assert rules.step_refusal(d, "a") is None


def test_step_refusal_editable_inputs_never_eligible_even_when_flagged():
    d = {"steps": [{"id": "g", "type": "approval", FLAG: True,
                    "editable_inputs": ["jira_group"]}]}
    assert rules.step_refusal(d, "g") == rules.EDITABLE_INPUTS


def test_step_refusal_no_longer_refuses_a_flagged_step_gating_an_l3_write():
    d = {"steps": [{"id": "a", "type": "approval", FLAG: True}, _write("w", ["a"])]}
    assert rules.step_refusal(d, "a") is None


def test_step_refusal_unknown_or_non_approval_step():
    d = {"steps": [{"id": "x", "activity": "mcp_call", FLAG: True}]}
    assert rules.step_refusal(d, "x") == rules.NOT_APPROVAL
    assert rules.step_refusal(d, "nope") == rules.NOT_APPROVAL


@pytest.mark.parametrize("existing, ok", [
    (None, True),
    ({"payload_json": {}}, False),  # minted before the rule applied
    ({"payload_json": {"on_behalf_of": ""}}, False),
    ({"payload_json": {"on_behalf_of": "someone.else"}}, False),
    ({"payload_json": {"on_behalf_of": "enabler.sub"}}, True),
    ({"payload_json": '{"on_behalf_of": "enabler.sub"}'}, True),
])
def test_reusable_for_rule_never_auto_decides_without_on_behalf_of(existing, ok):
    assert rules.reusable_for_rule(existing, {"enabled_by": "enabler.sub"}) is ok


def test_enabler_of_drops_the_admin_bypass():
    from types import SimpleNamespace

    from services.runtime.workers.membership import is_admin

    p = SimpleNamespace(username="adm", tenant_id="t", departments=["d"], is_admin=True,
                        roles=("platform.admin",))
    who = rules.enabler_of(p)
    assert (who.username, who.tenant_id, who.departments) == ("adm", "t", ("d",))
    assert not is_admin(who)


def test_account_refusal_reads_the_directory(monkeypatch):
    from services.runtime import keycloak_client as kc

    monkeypatch.setattr(kc, "find_enabled_user", lambda u: None)
    assert rules.account_refusal("x") == rules.ACCOUNT_DISABLED
    monkeypatch.setattr(kc, "find_enabled_user", lambda u: {"username": u})
    assert rules.account_refusal("x") is None

    def _down(u):
        raise kc.DirectoryUnavailableError("down")
    monkeypatch.setattr(kc, "find_enabled_user", _down)
    assert rules.account_refusal("x") == rules.DIRECTORY_UNAVAILABLE


# ── PG: store, enabler checks, BYOT ─────────────────────────────────────────

DEFINITION = {"steps": [
    mcp_step("s_read", "search", "tracker-search"),
    {"id": "s_ok", "type": "approval", "depends_on": ["s_read"], "guard": "True",
     rules.ALLOW_FLAG: True},
    {**mcp_step("s_grant", "search", "tracker-search"), "depends_on": ["s_ok"]},
]}
DEFINITION["steps"][2]["inputs"]["server"] = ADMIN_SERVER


@pytest.fixture
def db(pg_conn):
    seed(pg_conn, strategy="runner_pat", definition=DEFINITION)
    apply_rules(pg_conn)  # idempotent: twice is a no-op
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) VALUES "
            "('mcps_adm', %s, %s, 'Tracker admin', 'http://tracker.svc.cluster.local:8000', "
            " 'approver_pat', 'L0', 30, '{}'::jsonb)", (TENANT, ADMIN_SERVER))
    pg_conn.commit()
    return pg_conn


def test_enable_restamps_and_disable_soft_deletes(db):
    first = rules.enable(db, tenant_id=TENANT, workflow_id=WORKFLOW, step_id="s_ok",
                         by="a.sub", departments=["d1"])
    rules.mark_attention(db, rule_id=first["id"], reason=rules.PAT_MISSING)
    again = rules.enable(db, tenant_id=TENANT, workflow_id=WORKFLOW, step_id="s_ok",
                         by=ENABLER)
    assert again["id"] == first["id"] and again["enabled_by"] == ENABLER
    assert again["status"] == rules.ACTIVE and again["attention_reason"] is None
    off = rules.disable(db, tenant_id=TENANT, workflow_id=WORKFLOW, step_id="s_ok", by="adm")
    assert off["status"] == rules.OFF and off["disabled_by"] == "adm"
    assert rules.live_rules(db, tenant_id=TENANT, workflow_id=WORKFLOW) == []
    fresh = rules.enable(db, tenant_id=TENANT, workflow_id=WORKFLOW, step_id="s_ok", by=ENABLER)
    assert fresh["id"] != first["id"]  # history kept: a new row after ``off``


def _rule(db) -> dict:
    return rules.enable(db, tenant_id=TENANT, workflow_id=WORKFLOW, step_id="s_ok", by=ENABLER)


def _run(initiator: str = f"user:{REQUESTER}") -> dict:
    return {"run_id": RUN, "initiator": initiator, "worker_id": None}


@pytest.fixture
def eligible(monkeypatch):
    """Isolate R-A6 from the user directory (no Keycloak in the test harness)."""
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)


def test_check_enabler_refuses_the_run_initiator(db, eligible, pg_store):
    reason = rules.check_enabler(pg_store, db, rule=_rule(db), run=_run(ENABLER),
                                 definition=DEFINITION)
    assert reason == rules.INITIATOR


def test_check_enabler_needs_the_enablers_own_pat(db, eligible, pg_store, vault):
    rule = _rule(db)
    assert rules.check_enabler(pg_store, db, rule=rule, run=_run(),
                               definition=DEFINITION) == rules.PAT_MISSING
    # Another person's PAT never counts (no borrowing).
    mc.register_credential(db, vault, tenant_id=TENANT, owner_sub=REQUESTER,
                           server_key=ADMIN_SERVER, secret="pat-x-11112222",
                           expires_at=future(), consent_text_version=CONSENT, actor=REQUESTER)
    assert rules.check_enabler(pg_store, db, rule=rule, run=_run(),
                               definition=DEFINITION) == rules.PAT_MISSING
    mc.register_credential(db, vault, tenant_id=TENANT, owner_sub=ENABLER,
                           server_key=ADMIN_SERVER, secret="pat-e-33334444",
                           expires_at=future(), consent_text_version=CONSENT, actor=ENABLER)
    assert rules.check_enabler(pg_store, db, rule=rule, run=_run(),
                               definition=DEFINITION) is None


def test_check_enabler_refuses_a_step_that_became_ineligible(db, eligible, pg_store):
    unflagged = {"steps": [dict(s) for s in DEFINITION["steps"]]}
    unflagged["steps"][1].pop(rules.ALLOW_FLAG)
    assert rules.check_enabler(pg_store, db, rule=_rule(db), run=_run(),
                               definition=unflagged) == rules.NOT_ELIGIBLE


def test_check_enabler_refuses_a_disabled_account(db, pg_store, monkeypatch):
    monkeypatch.setattr(rules, "account_refusal", lambda person: rules.ACCOUNT_DISABLED)
    assert rules.check_enabler(pg_store, db, rule=_rule(db), run=_run(),
                               definition=DEFINITION) == rules.ACCOUNT_DISABLED


def _decided(db, decided_by: str, payload: dict) -> None:
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
            " decided_by, decided_at, created_at) VALUES ('appr_auto', %s, 's_ok', "
            " 'approved', %s::jsonb, %s, NOW(), NOW())", (RUN, json.dumps(payload), decided_by))
    db.commit()


def test_approver_of_names_the_enabler_of_an_auto_decision(db):
    _decided(db, rules.AUTO_DECIDER, {rules.ON_BEHALF_KEY: ENABLER})
    assert approver_of(db, run_id=RUN, step_id="s_grant") == {
        "approval_id": "appr_auto", "decided_by": ENABLER, "auto": True}


@pytest.mark.parametrize("decider", ["system:auto", "system:policy"])
def test_approver_of_ignores_a_system_decision_without_a_person(db, decider):
    _decided(db, decider, {})
    assert approver_of(db, run_id=RUN, step_id="s_grant") is None


# ── R-A4: the engine branch ─────────────────────────────────────────────────

def _wf_run(store) -> str:
    with store._conn() as c:
        c.execute("INSERT INTO workflows (id, name, status) VALUES ('wf.auto', 'wf.auto', "
                  "'published') ON CONFLICT (id) DO NOTHING")
    return store.create_run(workflow_id="wf.auto", workflow_version="1.0.0", inputs={},
                            workspace="/tmp/t", initiator="tester")


def _no_policy(monkeypatch):
    from services.runtime.governance_policy_store import ApprovalPolicyEffect

    monkeypatch.setattr(
        "services.runtime.governance_policy_store.evaluate",
        lambda _s, _a: ApprovalPolicyEffect(auto_approve=False, escalate=False,
                                            required_approvers=1, reason="normal_approval"))


@pytest.mark.asyncio
async def test_record_governed_approval_auto_approves_by_rule(pg_store, monkeypatch):
    run = _wf_run(pg_store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    _no_policy(monkeypatch)
    monkeypatch.setattr(rules, "rule_for_run",
                        lambda _s, _r, _st: {"id": 7, "enabled_by": ENABLER})
    from services.runtime.workflow import record_governed_approval_step

    out = await record_governed_approval_step(run, "gate", "ams", "Duyệt", False, None, {})
    assert out["auto_approved"] is True
    appr = pg_store.get_approval(out["approval_id"])
    assert appr["status"] == "approved" and appr["decided_by"] == rules.AUTO_DECIDER
    payload = appr.get("payload") or appr.get("payload_json") or {}
    assert payload[rules.ON_BEHALF_KEY] == ENABLER and payload[rules.RULE_KEY] == 7
    with pg_store._conn() as c:
        rows = c.execute("SELECT payload_json FROM audit_events WHERE run_id = %s AND "
                         "event_type = 'approval.auto_approved_by_rule'", (run,)).fetchall()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_record_governed_approval_without_rule_waits_for_a_human(pg_store, monkeypatch):
    run = _wf_run(pg_store)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    _no_policy(monkeypatch)
    monkeypatch.setattr(rules, "rule_for_run", lambda *_a: None)
    from services.runtime.workflow import record_governed_approval_step

    out = await record_governed_approval_step(run, "gate", "ams", "Duyệt", False, None, {})
    assert out["auto_approved"] is False
    assert pg_store.get_approval(out["approval_id"])["status"] == "pending"
