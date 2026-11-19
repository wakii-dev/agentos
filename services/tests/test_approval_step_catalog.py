"""approval-policy-admin R-9 / R-11 — the generated approval-step catalog
(``services/runtime/approval_step_catalog.py``) on PostgreSQL, plus the shipped W1 cards.

Red when reverted:
  * grouped worker → flow (one flow across tenant instances) → step
                                          → ``test_catalog_groups_instances_into_one_flow``
  * eligibility + gated writes + who each write acts as, per tenant
                                          → ``test_catalog_step_shows_writes_and_actor_kind``
  * only published, non-ephemeral, current version → ``test_draft_flows_are_not_listed``
  * stale policy (changed / removed step) → ``test_a_changed_or_removed_step_is_stale``
  * the W1 cards the spec names           → ``test_shipped_w1_cards_eligibility``
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime import approval_auto_rules as rules
from services.runtime import approval_step_catalog as cat
from services.runtime import approval_step_policy as policy

ROOT = Path(__file__).resolve().parents[2]
TENANTS = ("fptshop", "long_chau")
FLOW, WORKER, PACK = "wf_cat_flow", "wk_cat", "pack_cat"
STEP_OK, STEP_EDIT, WRITE = "s02_ok", "s05_edit", "s04_write"
SERVER = "tracker-write"
STRATEGIES = {"fptshop": "approver_pat", "long_chau": "item_actor_pat"}


def flow_definition(title: str = "AMS xác nhận") -> dict:
    write = {"id": WRITE, "type": "activity", "activity": "mcp_call", "title": "Ghi comment",
             "depends_on": [STEP_OK],
             "inputs": {"step_id": WRITE, "server": SERVER, "tool": "comment",
                        "idempotency": "run_step", "compiled_effects": "write",
                        "arguments": {}},
             "mcp_for": {"skill_id": "tracker-comment", "skill_type": "fetch", "op_id": "o1",
                         "op_kind": "fetch"}}
    return {"_pack_ref": {"pack_id": PACK, "workflow_id": FLOW}, "steps": [
        {"id": "s01_read", "type": "activity", "activity": "notify"},
        {"id": STEP_OK, "type": "approval", "title": title, rules.ALLOW_FLAG: True,
         "depends_on": ["s01_read"], "payload": {"approver_hint": "Xem phản hồi rồi duyệt"}},
        write,
        {"id": STEP_EDIT, "type": "approval", "title": "Sửa nhóm", rules.ALLOW_FLAG: True,
         "editable_inputs": ["group"], "depends_on": [WRITE]},
    ]}


def seed_flows(store, *, definition: dict | None = None, status: str = "published",
               tenants: tuple[str, ...] = TENANTS) -> None:
    """One pack flow installed in ``tenants`` (instance ``<flow>.<tenant>``), its worker,
    and the tenant's write server with the strategy of :data:`STRATEGIES`."""
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_credentials
    from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

    definition = definition or flow_definition()
    with store._conn() as c:
        apply_hub(c)
        apply_credentials(c)  # idempotent: the admin PAT check reads it
        for tenant in tenants:
            wid, wf = f"{WORKER}.{tenant}", f"{FLOW}.{tenant}"
            c.execute("INSERT INTO workers (worker_id, tenant_id, display_name, config_json) "
                      "VALUES (%s, %s, 'An Điều Phối', %s::jsonb) ON CONFLICT DO NOTHING",
                      (wid, tenant, json.dumps({"pack_ref": {"pack_id": PACK,
                                                             "worker_id": WORKER}})))
            c.execute("INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                      "definition_json) VALUES (%s, %s, 'Phản hồi requester', %s, %s, "
                      "%s::jsonb)", (wf, tenant, status, wid, json.dumps(definition)))
            c.execute("INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
                      "definition_json) VALUES (%s, %s, %s, '1.0.0', %s::jsonb)",
                      (f"wv_{wf}", wf, tenant, json.dumps(definition)))
            c.execute("UPDATE workflows SET current_version_id = %s WHERE id = %s",
                      (f"wv_{wf}", wf))
            c.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
                " token_strategy, delegation_level, timeout_s, credential_headers) VALUES "
                "(%s, %s, %s, 'Jira (ghi)', 'http://tracker.svc.cluster.local:8000', %s, "
                " 'L3', 30, '{}'::jsonb) ON CONFLICT DO NOTHING",
                (f"mcps_{tenant}", tenant, SERVER, STRATEGIES.get(tenant, "runner_pat")))


def _flow(body: dict) -> dict:
    worker = next(w for w in body["workers"] if w["worker_key"] == WORKER)
    return next(f for f in worker["flows"] if f["flow_key"] == FLOW)


def test_catalog_groups_instances_into_one_flow(pg_store):
    seed_flows(pg_store)
    body = cat.catalog(pg_store)
    worker = next(w for w in body["workers"] if w["worker_key"] == WORKER)
    assert worker["name"] == "An Điều Phối" and [f["flow_key"] for f in worker["flows"]] == [FLOW]
    flow = _flow(body)
    assert [s["step_id"] for s in flow["steps"]] == [STEP_OK, STEP_EDIT]
    ok = flow["steps"][0]
    assert [t["tenant_id"] for t in ok["tenants"]] == list(TENANTS)
    assert [t["workflow_id"] for t in ok["tenants"]] == [f"{FLOW}.{t}" for t in TENANTS]
    assert all(t["policy"] is None for t in ok["tenants"])  # default: require


def test_catalog_step_shows_writes_and_actor_kind(pg_store):
    seed_flows(pg_store)
    ok, edit = _flow(cat.catalog(pg_store))["steps"]
    assert (ok["title"], ok["meaning"], ok["eligible"], ok["refusal"]) == (
        "AMS xác nhận", "Xem phản hồi rồi duyệt", True, None)
    assert ok["writes"] == [{"step_id": WRITE, "title": "Ghi comment", "server_key": SERVER,
                             "server_name": "Jira (ghi)", "skill_id": "tracker-comment",
                             "level": "L3"}]
    by_tenant = {t["tenant_id"]: t for t in ok["tenants"]}
    assert by_tenant["fptshop"]["writes_as"] == [{"server_key": SERVER, "actor_kind": "approver"}]
    assert by_tenant["fptshop"]["uses_admin_pat"] is True
    assert by_tenant["long_chau"]["writes_as"] == [{"server_key": SERVER, "actor_kind": "item"}]
    assert by_tenant["long_chau"]["uses_admin_pat"] is False
    assert (edit["eligible"], edit["refusal"]) == (False, rules.EDITABLE_INPUTS)


def test_draft_flows_are_not_listed(pg_store):
    seed_flows(pg_store, status="draft")
    body = cat.catalog(pg_store)
    assert all(f["flow_key"] != FLOW for w in body["workers"] for f in w["flows"])


def _set(conn, step: str, fp: str) -> None:
    policy.set_policies(conn, tenants=["long_chau"], flow_key=FLOW, step_id=step,
                        mode="auto", fallback=None, fingerprints={"long_chau": fp},
                        uses_own_pat=False, by="admin.sub")


def test_a_changed_or_removed_step_is_stale(pg_store):
    seed_flows(pg_store)
    current = policy.step_fingerprint(flow_definition(), STEP_OK)
    with pg_store._conn() as conn:
        _set(conn, STEP_OK, current)
        _set(conn, "s09_gone", "fp-of-a-removed-step")
    steps = {s["step_id"]: s for s in _flow(cat.catalog(pg_store))["steps"]}
    lc = next(t for t in steps[STEP_OK]["tenants"] if t["tenant_id"] == "long_chau")
    assert lc["policy"]["mode"] == "auto" and lc["policy"]["stale"] is False
    assert lc["policy"]["set_by"] == "admin.sub"
    gone = steps["s09_gone"]
    assert gone["refusal"] == rules.NOT_APPROVAL and gone["eligible"] is False
    lc_gone = next(t for t in gone["tenants"] if t["tenant_id"] == "long_chau")
    assert lc_gone["policy"]["stale"] is True
    # the step changes after the policy was saved (a new current version) ⇒ stale, and a
    # GET never writes the status
    with pg_store._conn() as conn:
        changed = flow_definition(title="AMS xác nhận lại")
        conn.execute("INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
                     "definition_json) VALUES (%s, %s, 'long_chau', '1.0.1', %s::jsonb)",
                     (f"wv2_{FLOW}.long_chau", f"{FLOW}.long_chau", json.dumps(changed)))
        conn.execute("UPDATE workflows SET current_version_id = %s WHERE id = %s",
                     (f"wv2_{FLOW}.long_chau", f"{FLOW}.long_chau"))
    steps = {s["step_id"]: s for s in _flow(cat.catalog(pg_store))["steps"]}
    lc = next(t for t in steps[STEP_OK]["tenants"] if t["tenant_id"] == "long_chau")
    assert lc["policy"]["stale"] is True and lc["policy"]["status"] == policy.ACTIVE


@pytest.mark.parametrize("wf_id, step_id, refusal", [
    ("wf_ams_w1_04", "s03_approval", None),
    ("wf_ams_w1_02", "s05_approval", rules.EDITABLE_INPUTS),
])
def test_shipped_w1_cards_eligibility(wf_id, step_id, refusal):
    """The cards the spec names, read from the shipped pack (no DB)."""
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/"
                       "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if (w.get("id") or w.get("workflow_id")) == wf_id)
    assert rules.step_refusal(wf["definition"], step_id) == refusal
    assert policy.step_fingerprint(wf["definition"], step_id)
