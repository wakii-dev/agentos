"""#3143 — backfill the comment ids the ledger masked as phone numbers (spec
``ledger-comment-id-redaction`` R-3). Real PG: the script's SQL runs as written.

Red when reverted: the one-id rule (several ids ⇒ fixed anyway), the masked filter (a
second ``--apply`` changes rows again), the tenant match (another tenant's step fills it).
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ops" / "backfill_ledger_comment_ids.py"
_spec = importlib.util.spec_from_file_location("backfill_ledger_comment_ids", _SCRIPT)
bf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bf)

T = "long_chau"
MASK = "«PHONE_NUMBER_1»"


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as conn:
        apply_to(conn)
    return pg_store


def _run(store, run_id, tenant=T):
    with store._conn() as c:
        # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf.a", "wf.a"))
        store._exec(c, "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
                       "started_at, inputs_json, workspace, initiator, tenant_id) "
                       "VALUES (?,?,?,?,NOW(),?,?,?,?) ON CONFLICT DO NOTHING",
                    (run_id, "wf.a", "1.0.0", "succeeded", "{}", "/tmp", "t", tenant))


def _step(store, run_id, step_id, key, cid, tenant=T):
    _run(store, run_id, tenant)
    with store._conn() as c:
        store._exec(c, "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, status, "
                       "outputs_json, started_at) VALUES (?,?,?,?,?,?,NOW())",
                    (run_id, tenant, step_id, "mcp_call", "succeeded",
                     store._json({"id": cid, "idempotency_key": key,
                                  "output": {"id": cid}})))


def _ledger(store, key, rid, tool="jira_add_comment", tenant=T):
    with store._conn() as c:
        store._exec(c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, "
                       "step_id, server_key, tool_name, status, attempts, request_redacted, "
                       "response_redacted, finished_at) "
                       "VALUES (?,?,?,?,'jira-write',?,'succeeded',1,?,?,NOW())",
                    (key, tenant, "run_x", "s04", tool,
                     store._json({"issue_key": "TADS-68804"}),
                     store._json({"id": rid, "created": "2026-12-12T11:43:44.120+0700"})))


def _id(store, key):
    with store._conn() as c:
        row = store._fetchone(c, "SELECT response_redacted FROM tool_invocations "
                                 "WHERE idempotency_key = ?", (key,))
    resp = dict(row)["response_redacted"]
    return (json.loads(resp) if isinstance(resp, str) else resp)["id"]


def test_a_masked_id_is_restored_from_its_step_and_backed_up(store):
    _step(store, "r1", "s04_jira_add_comment[0]", "k1", "1696291")
    _ledger(store, "k1", MASK)
    _ledger(store, "k_ok", "1679941")                      # never masked ⇒ never touched
    fixable, skipped = bf.plan(store)
    assert fixable == [("k1", T, "1696291")] and skipped == []
    assert bf.apply(store, fixable) == 1
    assert _id(store, "k1") == "1696291" and _id(store, "k_ok") == "1679941"
    with store._conn() as c:
        row = store._fetchone(c, "SELECT response_redacted FROM tool_invocations_backup_3143 "
                                 "WHERE idempotency_key = 'k1'")
    assert MASK in json.dumps(dict(row)["response_redacted"], ensure_ascii=False)


def test_running_again_changes_nothing(store):
    _step(store, "r1", "s04_jira_add_comment[0]", "k1", "1696291")
    _ledger(store, "k1", MASK)
    bf.apply(store, bf.plan(store)[0])
    fixable, skipped = bf.plan(store)
    assert fixable == [] and skipped == []
    assert bf.apply(store, fixable) == 0


def test_no_single_numeric_id_is_reported_and_left_masked(store):
    _ledger(store, "k_none", MASK)                                       # no step
    _step(store, "r2", "s04_jira_add_comment[0]", "k_two", "1696291")
    _step(store, "r3", "s04_jira_add_comment[0]", "k_two", "1696292")     # two different ids
    _ledger(store, "k_two", MASK)
    _step(store, "r4", "s04_jira_add_comment[0]", "k_bad", "«X»")
    _ledger(store, "k_bad", MASK)
    fixable, skipped = bf.plan(store)
    assert fixable == []
    assert {s["key"]: s["reason"] for s in skipped} == {
        "k_none": "no run_steps row", "k_two": "several ids", "k_bad": "id not numeric"}
    bf.apply(store, fixable)
    assert {_id(store, k) for k in ("k_none", "k_two", "k_bad")} == {MASK}


def test_a_step_of_another_tenant_never_fills_the_row(store):
    _step(store, "r5", "s04_jira_add_comment[0]", "k5", "1696291", tenant="fptshop")
    _ledger(store, "k5", MASK)
    fixable, skipped = bf.plan(store)
    assert fixable == [] and skipped[0]["reason"] == "no run_steps row"
