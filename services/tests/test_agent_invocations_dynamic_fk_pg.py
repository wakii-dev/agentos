"""TD-0154 — a dynamic-team workflow step whose persona is NOT a registry agent must
still record an ``agent_invocations`` row, with ZERO swallowed FK warnings, so AgentOps
audit/telemetry is complete for dynamic runs.

Before the fix, the ``agent_invocations.agent_id → agents`` FK (RESTRICT) rejected the
step-id ``agent_id`` and the invocation write was swallowed to a WARNING — a SUCCESSFUL
dynamic run wrote ZERO invocations (UI/output green, audit empty). The fix decouples the
workflow STEP identity (``task_id``) from the REGISTRY identity (``agent_id``, now
NULL-able): a non-registry persona records with ``agent_id=NULL``; a real registry agent
still binds the FK.

PG-only: the SQLite double never enforced the FK, so this reproduces ONLY on real Postgres.
"""
from __future__ import annotations

import logging

import pytest
from psycopg.errors import IntegrityError

from services.runtime.specs.run_agent_spec_exec import (
    _compute_invocation_id,
    _record_invocation_finish,
    _record_invocation_start,
)

# The dynamic step ids from the ledger (graph NODE ids, NOT registry agents).
_STEP_IDS = ("file_giao_dich", "transform_clean", "report_output")


def _seed_workflow_and_run(store, wf_id: str = "wf_dynamic_td0154") -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))
    return store.create_run(
        workflow_id=wf_id, workflow_version="1.0.0", inputs={},
        workspace="/tmp/td0154", initiator="finance.lead",
    )


def _fk_present(store) -> bool:
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT 1 FROM information_schema.table_constraints "
            "WHERE constraint_name='agent_invocations_agent_id_fkey' "
            "AND table_name='agent_invocations'",
        )
    return row is not None


def _invocations(store, run_id: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT invocation_id, agent_id, task_id, status "
            "FROM agent_invocations WHERE run_id=? ORDER BY task_id", (run_id,))
    return [dict(r) for r in rows]


def test_dynamic_team_records_all_invocations_zero_fk_warnings(pg_store, caplog):
    store = pg_store
    assert _fk_present(store), (
        "the agent_id FK must exist on the fresh template — else the test cannot "
        "reproduce the FK rejection it guards against")
    run_id = _seed_workflow_and_run(store)

    caplog.set_level(logging.WARNING, logger="agentops.specs.run_agent_spec_exec")
    for i, step_id in enumerate(_STEP_IDS):
        inv = _compute_invocation_id(run_id, step_id, 1)
        # agent_id resolves to the STEP id (a dynamic node with no registry agent).
        _record_invocation_start(
            store, invocation_id=inv, agent_id=step_id, run_id=run_id,
            step_id=step_id, attempt=1, display_name=f"An Node {i}", tenant_id="fptshop",
        )
        _record_invocation_finish(store, invocation_id=inv, status="succeeded",
                                  outputs={"ok": True})

    rows = _invocations(store, run_id)
    # Exactly N invocations recorded (NOT zero — the observability-loss bug).
    assert len(rows) == len(_STEP_IDS)
    assert {r["task_id"] for r in rows} == set(_STEP_IDS)
    assert all(r["status"] == "succeeded" for r in rows)
    # Decoupled: a non-registry persona records with agent_id=NULL (identity via
    # task_id + display_name_at_decision), never a dropped row.
    assert all(r["agent_id"] is None for r in rows)
    # ZERO swallowed FK warnings — the whole point (was: N warnings, 0 rows).
    fk_warnings = [
        r for r in caplog.records
        if "agent_invocations" in r.getMessage() and (
            "FK" in r.getMessage() or "write failed" in r.getMessage())
    ]
    assert fk_warnings == [], f"unexpected swallowed FK warning(s): {fk_warnings}"


def test_registered_agent_still_binds_the_fk(pg_store):
    """A REAL registry agent still binds ``agent_id`` (not decoupled to NULL)."""
    store = pg_store
    run_id = _seed_workflow_and_run(store)
    with store._conn() as c:
        store._exec(c, "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
                    "ON CONFLICT (agent_id) DO NOTHING",
                    ("reconcile_bi_cqt_v1", "reconcile"))
    inv = _compute_invocation_id(run_id, "reconcile_step", 1)
    _record_invocation_start(
        store, invocation_id=inv, agent_id="reconcile_bi_cqt_v1", run_id=run_id,
        step_id="reconcile_step", attempt=1, display_name="An Hoa", tenant_id="fptshop",
    )
    rows = _invocations(store, run_id)
    assert len(rows) == 1
    assert rows[0]["agent_id"] == "reconcile_bi_cqt_v1"


def test_the_agent_id_fk_really_rejects_a_dynamic_step_id(pg_store):
    """Proves the guard is REAL: a raw insert binding a non-registry step id to
    agent_id is rejected by the FK — which is exactly why the fix decouples to NULL."""
    store = pg_store
    run_id = _seed_workflow_and_run(store)
    with pytest.raises(IntegrityError):
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO agent_invocations "
                "(invocation_id, agent_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at) "
                "VALUES (?, ?, ?, ?, 1, 'running', ?, ?)",
                ("inv_raw_bogus", "file_giao_dich", run_id, "file_giao_dich",
                 "An Node", store._now()),
            )
