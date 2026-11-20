"""approval-policy-admin on PostgreSQL — table, migration, store, and the engine branch
(``record_governed_approval_step`` → ``approval_step_policy.rule_for_run``).

Red when reverted:
  * R-12 migration retires old rules once   → ``test_migration_retires_live_old_rules_once``
  * R-3 DB pair CHECK                        → ``test_db_refuses_a_bad_mode_fallback_pair``
  * R-8 one transaction                      → ``test_set_policies_is_all_or_nothing``
  * R-2 flow key + any initiator             → ``test_auto_policy_on_the_flow_*``
  * R-5 escalation wins                      → ``test_escalation_wins_over_an_auto_policy``
  * R-3 no row / require ⇒ a human           → ``test_require_or_no_policy_waits_*``
  * R-4 inherit_parent                       → ``test_inherit_parent_*``
  * R-11 changed step                        → ``test_a_changed_step_flags_needs_review``
  * R-7 approver_pat / item_actor_pat        → ``test_approver_pat_*`` / ``test_item_actor_*``
"""
from __future__ import annotations

import json

import pytest

from services.runtime import approval_auto_rules as rules
from services.runtime import approval_step_policy as policy
from services.runtime.migrations.approval_step_policies import (
    RETIRE_EVENT,
    TABLE,
    apply_postgres as apply_policies,
)

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    RUN,
    TENANT as CRED_TENANT,
    WORKFLOW as CRED_WORKFLOW,
    mcp_step,
    seed,
    vault,
)

TENANT = "long_chau"
FLOW = "wf_flow_x"
INSTANCE = f"{FLOW}.{TENANT}"
STEP = "s03_approval"
ADMIN = "platform.admin.sub"
APPROVER = "w6.approver"
DEFINITION = {"_pack_ref": {"pack_id": "pack_x", "workflow_id": FLOW}, "steps": [
    {"id": STEP, "type": "approval", "title": "Xác nhận", rules.ALLOW_FLAG: True}]}
FP = policy.step_fingerprint(DEFINITION, STEP)


# ── fixtures ─────────────────────────────────────────────────────────────────

def _workflow(store, wf_id: str, definition: dict | None = None, tenant: str = TENANT) -> None:
    with store._conn() as c:
        c.execute("INSERT INTO workflows (id, tenant_id, name, status, definition_json) "
                  "VALUES (%s, %s, %s, 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
                  (wf_id, tenant, wf_id, json.dumps(definition or {})))


def _run(store, wf_id: str, *, parent: str | None = None, initiator: str = "user:req",
         tenant: str = TENANT, definition: dict | None = None) -> str:
    _workflow(store, wf_id, definition, tenant)
    run_id = store.create_run(workflow_id=wf_id, workflow_version="1.0.0", inputs={},
                              workspace="/tmp/t", initiator=initiator)
    with store._conn() as c:
        c.execute("UPDATE runs SET tenant_id = %s, parent_run_id = %s WHERE run_id = %s",
                  (tenant, parent, run_id))
    return run_id


def _approved(store, run_id: str, decided_by: str, approval_id: str) -> None:
    with store._conn() as c:
        c.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                  " decided_by, decided_at, created_at) VALUES (%s, %s, 'gate', 'approved', "
                  " '{}'::jsonb, %s, NOW(), NOW())", (approval_id, run_id, decided_by))


def _set(store, mode: str, fallback: str | None = None, *, tenants=(TENANT,),
         flow: str = FLOW, step: str = STEP, fp: str | None = FP) -> list[dict]:
    with store._conn() as conn:
        return policy.set_policies(conn, tenants=list(tenants), flow_key=flow, step_id=step,
                                   mode=mode, fallback=fallback,
                                   fingerprints={t: fp for t in tenants}, uses_own_pat=False,
                                   by=ADMIN)


@pytest.fixture
def engine(pg_store, monkeypatch):
    """``record_governed_approval_step`` on the PG store, threshold policy neutral."""
    from services.runtime.governance_policy_store import ApprovalPolicyEffect
    from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

    with pg_store._conn() as conn:
        apply_hub(conn)  # idempotent: usage_strategies reads the hub tables
    state = {"escalate": False}
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: pg_store)
    monkeypatch.setattr(
        "services.runtime.governance_policy_store.evaluate",
        lambda _s, _a: ApprovalPolicyEffect(auto_approve=False, escalate=state["escalate"],
                                            required_approvers=1, reason="normal_approval"))
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)
    return state


async def _gate(store, run_id: str) -> dict:
    from services.runtime.workflow import record_governed_approval_step

    out = await record_governed_approval_step(run_id, STEP, "ams", "Duyệt", False, None, {})
    appr = store.get_approval(out["approval_id"])
    payload = appr.get("payload") or appr.get("payload_json") or {}
    return {"auto": out["auto_approved"], "status": appr["status"],
            "decided_by": appr.get("decided_by"), "payload": payload}


# ── migration + store ────────────────────────────────────────────────────────

def test_migration_retires_live_old_rules_once(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO approval_auto_rules (tenant_id, workflow_id, step_id, "
                    "enabled_by) VALUES (%s, %s, %s, 'old.enabler')", (TENANT, INSTANCE, STEP))
    pg_conn.commit()

    def counts() -> tuple[int, int]:
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM approval_auto_rules WHERE status <> 'off'")
            live = cur.fetchone()["n"]
            cur.execute("SELECT count(*) AS n FROM audit_events WHERE event_type = %s",
                        (RETIRE_EVENT,))
            return live, cur.fetchone()["n"]

    apply_policies(pg_conn)
    assert counts() == (0, 1)
    apply_policies(pg_conn)  # second run: nothing live, nothing new
    assert counts() == (0, 1)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT tenant_id, payload_json FROM audit_events WHERE event_type = %s",
                    (RETIRE_EVENT,))
        row = cur.fetchone()
    assert row["tenant_id"] == TENANT and row["payload_json"]["enabled_by"] == "old.enabler"


@pytest.mark.parametrize("mode, fallback", [("inherit_parent", None), ("auto", "require")])
def test_db_refuses_a_bad_mode_fallback_pair(pg_conn, mode, fallback):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation), pg_conn.cursor() as cur:
        cur.execute(f"INSERT INTO {TABLE} (tenant_id, flow_key, step_id, mode, fallback, "
                    "step_fingerprint, set_by) VALUES (%s, %s, %s, %s, %s, 'fp', %s)",
                    (TENANT, FLOW, STEP, mode, fallback, ADMIN))
    pg_conn.rollback()


def test_set_policies_supersedes_and_keeps_history(pg_store):
    first = _set(pg_store, "auto")
    again = _set(pg_store, "inherit_parent", "require")
    assert first[0]["previous_mode"] is None and again[0]["previous_mode"] == "auto"
    with pg_store._conn() as conn:
        live = policy.current_policy(conn, tenant_id=TENANT, flow_key=FLOW, step_id=STEP)
        rows = conn.execute(f"SELECT status FROM {TABLE} WHERE flow_key = %s ORDER BY id",
                            (FLOW,)).fetchall()
    assert live["mode"] == "inherit_parent" and live["fallback"] == "require"
    assert [r["status"] for r in rows] == ["superseded", "active"]


def test_set_policies_is_all_or_nothing(pg_store):
    with pg_store._conn() as conn, pytest.raises(policy.PolicyError):
        policy.set_policies(conn, tenants=[TENANT, "fptshop"], flow_key=FLOW, step_id=STEP,
                            mode="auto", fallback=None, fingerprints={TENANT: FP},
                            uses_own_pat=False, by=ADMIN)
    with pg_store._conn() as conn:
        assert policy.current_policy(conn, tenant_id=TENANT, flow_key=FLOW,
                                     step_id=STEP) is None


# ── the engine branch ───────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("initiator", ["user:req", "handoff", "schedule"])
async def test_auto_policy_on_the_flow_applies_to_the_tenant_instance(pg_store, engine,
                                                                      initiator):
    _set(pg_store, "auto")
    got = await _gate(pg_store, _run(pg_store, INSTANCE, initiator=initiator,
                                     definition=DEFINITION))
    assert got["auto"] is True and got["decided_by"] == rules.AUTO_DECIDER
    assert got["payload"][rules.ON_BEHALF_KEY] == ADMIN
    assert got["payload"][policy.AUTO_MODE_KEY] == "auto"
    assert str(got["payload"][rules.RULE_KEY]).startswith(policy.POLICY_PREFIX)


@pytest.mark.asyncio
async def test_escalation_wins_over_an_auto_policy(pg_store, engine):
    _set(pg_store, "auto")
    engine["escalate"] = True
    got = await _gate(pg_store, _run(pg_store, INSTANCE, definition=DEFINITION))
    assert got["auto"] is False and got["status"] == "pending"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [None, "require"])
async def test_require_or_no_policy_waits_for_a_human(pg_store, engine, mode):
    if mode:
        _set(pg_store, mode)
    got = await _gate(pg_store, _run(pg_store, INSTANCE, definition=DEFINITION))
    assert got["auto"] is False and got["status"] == "pending"


@pytest.mark.asyncio
async def test_a_policy_of_another_tenant_never_applies(pg_store, engine):
    _set(pg_store, "auto", tenants=("fptshop",))
    got = await _gate(pg_store, _run(pg_store, INSTANCE, definition=DEFINITION))
    assert got["auto"] is False


@pytest.mark.asyncio
async def test_inherit_parent_decides_for_the_parents_human_approver(pg_store, engine):
    _set(pg_store, "inherit_parent", "require")
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, APPROVER, "appr_w6")
    got = await _gate(pg_store, _run(pg_store, INSTANCE, parent=parent, initiator="handoff",
                                     definition=DEFINITION))
    assert got["auto"] is True and got["payload"][rules.ON_BEHALF_KEY] == APPROVER
    assert got["payload"][policy.AUTO_MODE_KEY] == "inherit_parent"


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["system_auto", "no_parent", "other_tenant"])
async def test_inherit_parent_without_a_human_parent_applies_the_fallback(pg_store, engine,
                                                                         case):
    _set(pg_store, "inherit_parent", "require")
    parent = None
    if case != "no_parent":
        parent = _run(pg_store, "wf.parent",
                      tenant="fptshop" if case == "other_tenant" else TENANT)
        _approved(pg_store, parent, rules.AUTO_DECIDER if case == "system_auto" else APPROVER,
                  "appr_p")
    got = await _gate(pg_store, _run(pg_store, INSTANCE, parent=parent,
                                     definition=DEFINITION))
    assert got["auto"] is False  # fallback require
    _set(pg_store, "inherit_parent", "auto")
    got = await _gate(pg_store, _run(pg_store, INSTANCE, parent=parent,
                                     definition=DEFINITION))
    assert got["auto"] is True and got["payload"][rules.ON_BEHALF_KEY] == ADMIN
    assert got["payload"][policy.AUTO_MODE_KEY] == policy.FALLBACK_AUTO


@pytest.mark.asyncio
async def test_a_changed_step_flags_needs_review(pg_store, engine):
    _set(pg_store, "auto", fp="fingerprint-of-an-older-step")
    got = await _gate(pg_store, _run(pg_store, INSTANCE, definition=DEFINITION))
    assert got["auto"] is False
    with pg_store._conn() as conn:
        live = policy.current_policy(conn, tenant_id=TENANT, flow_key=FLOW, step_id=STEP)
        audits = conn.execute("SELECT count(*) AS n FROM audit_events WHERE event_type = "
                              "'approval.step_policy.needs_review'").fetchone()["n"]
    assert live["status"] == policy.NEEDS_REVIEW and live["status_reason"] == "step_changed"
    assert audits == 1


# ── R-7: who the write acts as ──────────────────────────────────────────────

ADMIN_SERVER = "tracker-admin"
GATED = {"steps": [
    {"id": "s_ok", "type": "approval", rules.ALLOW_FLAG: True},
    {**mcp_step("s_grant", "search", "tracker-search"), "depends_on": ["s_ok"]},
]}
GATED["steps"][1]["inputs"]["server"] = ADMIN_SERVER


def _gated_world(conn, strategy: str) -> None:
    seed(conn, strategy="runner_pat", definition=GATED)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) VALUES "
            "('mcps_adm', %s, %s, 'Tracker admin', 'http://tracker.svc.cluster.local:8000', "
            " %s, 'L0', 30, '{}'::jsonb)", (CRED_TENANT, ADMIN_SERVER, strategy))
        # no owning worker on the run: may_decide takes its role-based path (no assigned
        # approvers to resolve), so the PAT is the only thing that can refuse the admin
        cur.execute("UPDATE runs SET worker_id = NULL WHERE run_id = %s", (RUN,))
    conn.commit()
    policy.set_policies(conn, tenants=[CRED_TENANT], flow_key=CRED_WORKFLOW, step_id="s_ok",
                        mode="auto", fallback=None,
                        fingerprints={CRED_TENANT: policy.step_fingerprint(GATED, "s_ok")},
                        uses_own_pat=True, by=ADMIN)


def test_approver_pat_admin_without_a_pat_flags_needs_attention(pg_conn, pg_store,
                                                                monkeypatch):
    _gated_world(pg_conn, "approver_pat")
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)
    assert policy.rule_for_run(pg_store, RUN, "s_ok", planned_actions=[]) is None
    live = policy.current_policy(pg_conn, tenant_id=CRED_TENANT, flow_key=CRED_WORKFLOW,
                                 step_id="s_ok")
    assert live["status"] == policy.NEEDS_ATTENTION and live["status_reason"] == "pat_missing"


def test_item_actor_writes_never_check_the_admin(pg_conn, pg_store, monkeypatch):
    _gated_world(pg_conn, "item_actor_pat")

    def boom(person):
        raise AssertionError("the admin is not checked for a non-approver_pat write")

    monkeypatch.setattr(rules, "account_refusal", boom)
    rule = policy.rule_for_run(pg_store, RUN, "s_ok", planned_actions=[])
    assert rule is not None and rule["enabled_by"] == ADMIN
