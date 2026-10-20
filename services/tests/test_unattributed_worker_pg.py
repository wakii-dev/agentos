"""TD-0373 / TD-0473 — owner-less invocations get their OWN sentinel worker.

A dynamic-team node whose persona is not a registered worker must still bind
``worker_invocations.worker_id`` (NOT NULL + FK → workers). It used to bind the
governance sentinel ``__governance__``, so real governance gates and owner-less nodes
were indistinguishable in per-worker telemetry. It now binds ``__unattributed__``,
seeded by ``migrations/unattributed_worker.py`` (migration FIRST, then the constant).

PG-only: the FK only exists on real Postgres (``pg_store`` = migrated template clone).
"""
from __future__ import annotations

from services.runtime.specs.run_skill_spec_exec import (
    _compute_invocation_id,
    _record_invocation_start,
)


def _seed_run(store, wf_id: str = "wf_unattributed_td0373") -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))
    return store.create_run(
        workflow_id=wf_id, workflow_version="1.0.0", inputs={},
        workspace="/tmp/td0373", initiator="finance.lead",
    )


def test_dynamic_node_is_attributed_to_unattributed_not_governance(pg_store):
    store = pg_store
    run_id = _seed_run(store)
    inv = _compute_invocation_id(run_id, "transform_clean", 1)
    _record_invocation_start(
        store, invocation_id=inv, worker_id="transform_clean", run_id=run_id,
        step_id="transform_clean", attempt=1, display_name="An Node", tenant_id="fptshop",
    )
    with store._conn() as c:
        row = dict(store._fetchone(
            c, "SELECT worker_id, task_id FROM worker_invocations WHERE invocation_id=?",
            (inv,)))
    # Literal on purpose: reverting the constant to "__governance__" must turn this red.
    assert row["worker_id"] == "__unattributed__"
    assert row["worker_id"] != "__governance__"
    assert row["task_id"] == "transform_clean"  # the node identity is kept


def test_sentinel_seed_is_idempotent_and_off_the_roster(pg_store):
    """The template already ran the seed; running it twice more inserts nothing."""
    import psycopg

    from services.runtime.migrations.unattributed_worker import apply_postgres

    with psycopg.connect(pg_store.dsn) as conn:
        apply_postgres(conn)
        apply_postgres(conn)
        conn.commit()
    with pg_store._conn() as c:
        rows = [dict(r) for r in _sentinel_rows(pg_store, c)]
    assert rows == [{"status": "archived", "display_name": ""}]


def _sentinel_rows(store, c):
    return store._fetchall(
        c, "SELECT status, display_name FROM workers WHERE worker_id = '__unattributed__'")
