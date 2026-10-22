"""TD-0154 — a dynamic-team workflow step whose persona is NOT a registry worker must
still record an ``worker_invocations`` row, with ZERO swallowed FK warnings, so AgentOS
audit/telemetry is complete for dynamic runs.

Before the fix, the ``worker_invocations.worker_id → workers`` FK (RESTRICT) rejected the
step-id ``worker_id`` and the invocation write was swallowed to a WARNING — a SUCCESSFUL
dynamic run wrote ZERO invocations (UI/output green, audit empty). The fix decouples the
workflow STEP identity (``task_id``) from the REGISTRY identity (``worker_id``, now
NULL-able): a non-registry persona records with ``worker_id=NULL``; a real registry worker
still binds the FK.

PG-only: the SQLite double never enforced the FK, so this reproduces ONLY on real Postgres.
"""
from __future__ import annotations

import logging

import pytest
from psycopg.errors import IntegrityError

from services.runtime.specs.run_skill_spec_exec import (
    _compute_invocation_id,
    _record_invocation_finish,
    _record_invocation_start,
)

# The dynamic step ids from the ledger (graph NODE ids, NOT registry workers).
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
            "WHERE constraint_name='worker_invocations_worker_id_fkey' "
            "AND table_name='worker_invocations'",
        )
    return row is not None


def _invocations(store, run_id: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT invocation_id, worker_id, task_id, status "
            "FROM worker_invocations WHERE run_id=? ORDER BY task_id", (run_id,))
    return [dict(r) for r in rows]


def test_dynamic_team_records_all_invocations_zero_fk_warnings(pg_store, caplog):
    store = pg_store
    assert _fk_present(store), (
        "the worker_id FK must exist on the fresh template — else the test cannot "
        "reproduce the FK rejection it guards against")
    run_id = _seed_workflow_and_run(store)

    caplog.set_level(logging.WARNING, logger="agentos.specs.run_skill_spec_exec")
    for i, step_id in enumerate(_STEP_IDS):
        inv = _compute_invocation_id(run_id, step_id, 1)
        # worker_id resolves to the STEP id (a dynamic node with no registry worker).
        _record_invocation_start(
            store, invocation_id=inv, worker_id=step_id, run_id=run_id,
            step_id=step_id, attempt=1, display_name=f"An Node {i}", tenant_id="fptshop",
        )
        _record_invocation_finish(store, invocation_id=inv, status="succeeded",
                                  outputs={"ok": True})

    rows = _invocations(store, run_id)
    # Exactly N invocations recorded (NOT zero — the observability-loss bug).
    assert len(rows) == len(_STEP_IDS)
    assert {r["task_id"] for r in rows} == set(_STEP_IDS)
    assert all(r["status"] == "succeeded" for r in rows)
    # v3: ``worker_invocations.worker_id`` is NOT NULL + FK (TD-0154's nullability was
    # not ported — SDD 2.3), so a non-registry persona records under the seeded
    # ``_UNATTRIBUTED_WORKER_ID`` sentinel instead of NULL. The point is unchanged — the
    # row is NEVER dropped and the node identity stays in ``task_id`` +
    # ``display_name_at_decision``. (TD-0373: T-26 gives it a dedicated sentinel.)
    from services.runtime.specs.worker_invocation_writes import _UNATTRIBUTED_WORKER_ID

    assert all(r["worker_id"] == _UNATTRIBUTED_WORKER_ID for r in rows)
    # ZERO swallowed FK warnings — the whole point (was: N warnings, 0 rows).
    fk_warnings = [
        r for r in caplog.records
        if "worker_invocations" in r.getMessage() and (
            "FK" in r.getMessage() or "write failed" in r.getMessage())
    ]
    assert fk_warnings == [], f"unexpected swallowed FK warning(s): {fk_warnings}"


def test_registered_worker_still_binds_the_fk(pg_store):
    """A REAL registry worker still binds ``worker_id`` (not decoupled to NULL)."""
    store = pg_store
    run_id = _seed_workflow_and_run(store)
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING",
                    ("reconcile_bi_cqt_v1",))
    inv = _compute_invocation_id(run_id, "reconcile_step", 1)
    _record_invocation_start(
        store, invocation_id=inv, worker_id="reconcile_bi_cqt_v1", run_id=run_id,
        step_id="reconcile_step", attempt=1, display_name="An Hoa", tenant_id="fptshop",
    )
    rows = _invocations(store, run_id)
    assert len(rows) == 1
    assert rows[0]["worker_id"] == "reconcile_bi_cqt_v1"


def test_the_worker_id_fk_really_rejects_a_dynamic_step_id(pg_store):
    """Proves the guard is REAL: a raw insert binding a non-registry step id to
    worker_id is rejected by the FK — which is exactly why the fix decouples to NULL."""
    store = pg_store
    run_id = _seed_workflow_and_run(store)
    with pytest.raises(IntegrityError):
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at) "
                "VALUES (?, ?, ?, ?, 1, 'running', ?, ?)",
                ("inv_raw_bogus", "file_giao_dich", run_id, "file_giao_dich",
                 "An Node", store._now()),
            )
