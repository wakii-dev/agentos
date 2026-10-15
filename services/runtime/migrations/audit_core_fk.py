"""Referential integrity on the operational / audit core (Phase-2a).

Adds foreign keys to the audit core, EACH conditional + idempotent + safe on a
dirty/legacy DB: for every FK we first check
whether the constraint already exists (no-op fast path), then count orphans —
if ANY orphan exists the FK is LOGGED + SKIPPED (never breaks boot), and only on
zero orphans is the constraint added. The matching child-side index is created
first (Postgres does not auto-index FK child columns).

ON DELETE policy (documented contract for the whole run/audit graph):
  * CASCADE   — for OWNED children of a run. Already in the base schema:
                ``run_steps``, ``approvals``, ``artifacts`` → ``runs`` use plain
                ``REFERENCES runs(run_id)`` (RESTRICT by default, NOT cascade —
                see note); ``workflow_versions`` / ``workflow_schedules`` →
                ``workflows`` are ON DELETE CASCADE. We do NOT change those here.
  * SET NULL  — for AUDIT / LOG references, so the audit row SURVIVES deletion of
                the thing it referenced (an audit trail must outlive its run):
                  - ``worker_invocations.run_id``       → ``runs.run_id``
                  - ``contributions.run_id``           → ``runs.run_id``
                  - ``policy_decisions.invocation_id`` → ``worker_invocations``
                    (column is made NULLABLE first so SET NULL is valid).
  * RESTRICT  — for CONFIG / REGISTRY references, so you cannot delete a config
                row that audit history still points at:
                  - ``worker_invocations.worker_id``     → ``workers.worker_id``

Live-DB note (orphan facts measured 2026-06): ai.run_id, ai.worker_id and
contrib.run_id have 0 orphans → their FKs APPLY; policy_decisions.invocation_id
had 5 legacy orphans. Gating-MR1 reconciles those by NULLing the dangling
invocation_id (the audit ROW is preserved — only the orphan ref is cleared), so
the FK now LANDS on the next boot. ``handoff_events`` had 0 FKs; Gating-MR1 adds
``run_id → runs`` + ``invocation_id → worker_invocations`` (both ON DELETE SET
NULL, conditional/skip-on-orphan). The free-text ``*_worker_id`` persona columns
are intentionally NOT FK-able.

Postgres-only (the SQLite TestStore does not enforce these FKs). Idempotent.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.runtime.migrations.audit_core_fk")


def _scalar(row) -> int:
    """Read a single count from a psycopg row (dict_row or tuple)."""
    if not row:
        return 0
    if hasattr(row, "keys"):
        return int(row["n"])
    return int(row[0])


def _constraint_exists(cur, name: str, table: str) -> bool:
    cur.execute(
        """
        SELECT 1
          FROM information_schema.table_constraints
         WHERE constraint_name = %s
           AND table_name = %s
        """,
        (name, table),
    )
    return cur.fetchone() is not None


def _add_fk_conditional(
    cur,
    *,
    constraint: str,
    child_table: str,
    child_col: str,
    parent_table: str,
    parent_col: str,
    on_delete: str,
    orphan_sql: str,
    index_name: str,
) -> None:
    """Add ``child.child_col → parent.parent_col`` FK iff safe.

    Order: (1) ensure the child-side index; (2) fast-path skip if the constraint
    already exists; (3) count orphans → skip-with-warning if any; (4) only on
    zero orphans, ADD CONSTRAINT with the given ON DELETE action. Never raises on
    a dirty DB — observability is via the module logger.
    """
    # (1) Child-side index (Postgres does not auto-index FK child columns).
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS {index_name} ON {child_table}({child_col})"
    )

    # (2) Already present? Nothing to do (idempotent fast path).
    if _constraint_exists(cur, constraint, child_table):
        logger.debug("%s already present; skipping", constraint)
        return

    # (3) Validate: refuse the FK if it would fail against existing data.
    cur.execute(orphan_sql)
    orphans = _scalar(cur.fetchone())
    if orphans:
        logger.warning(
            "%s NOT added: %d orphan row(s) in %s.%s reference a non-existent "
            "%s.%s. Legacy/audit rows are kept; re-run boot after cleanup to add "
            "the constraint.",
            constraint, orphans, child_table, child_col, parent_table, parent_col,
        )
        return

    # (4) Safe — add the constraint with the documented ON DELETE action.
    cur.execute(
        f"ALTER TABLE {child_table} "
        f"ADD CONSTRAINT {constraint} "
        f"FOREIGN KEY ({child_col}) REFERENCES {parent_table}({parent_col}) "
        f"ON DELETE {on_delete}"
    )
    logger.info("%s added (0 orphans, ON DELETE %s)", constraint, on_delete)


# Orphan-count SQL per FK. ``<> ''`` excludes the empty sentinel so a blank
# (never-set) ref is not mistaken for a dangling one.
_ORPHAN_WI_RUN = """
    SELECT count(*) AS n
      FROM worker_invocations ai
      LEFT JOIN runs r ON r.run_id = ai.run_id
     WHERE ai.run_id IS NOT NULL
       AND ai.run_id <> ''
       AND r.run_id IS NULL
"""

_ORPHAN_WI_WORKER = """
    SELECT count(*) AS n
      FROM worker_invocations ai
      LEFT JOIN workers a ON a.worker_id = ai.worker_id
     WHERE ai.worker_id IS NOT NULL
       AND ai.worker_id <> ''
       AND a.worker_id IS NULL
"""

_ORPHAN_CONTRIB_RUN = """
    SELECT count(*) AS n
      FROM contributions c
      LEFT JOIN runs r ON r.run_id = c.run_id
     WHERE c.run_id IS NOT NULL
       AND c.run_id <> ''
       AND r.run_id IS NULL
"""

_ORPHAN_PD_INVOCATION = """
    SELECT count(*) AS n
      FROM policy_decisions pd
      LEFT JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id
     WHERE pd.invocation_id IS NOT NULL
       AND pd.invocation_id <> ''
       AND ai.invocation_id IS NULL
"""

_ORPHAN_HE_RUN = """
    SELECT count(*) AS n
      FROM handoff_events he
      LEFT JOIN runs r ON r.run_id = he.run_id
     WHERE he.run_id IS NOT NULL
       AND he.run_id <> ''
       AND r.run_id IS NULL
"""

_ORPHAN_HE_INVOCATION = """
    SELECT count(*) AS n
      FROM handoff_events he
      LEFT JOIN worker_invocations ai ON ai.invocation_id = he.invocation_id
     WHERE he.invocation_id IS NOT NULL
       AND he.invocation_id <> ''
       AND ai.invocation_id IS NULL
"""

def apply_postgres(conn) -> None:
    """Conditionally add the audit-core FKs. Never breaks boot on a dirty DB.

    Idempotent — re-running re-checks orphans + re-adds only the missing ones.
    """
    with conn.cursor() as cur:
        # worker_invocations.run_id → runs.run_id  (AUDIT ref → SET NULL).
        _add_fk_conditional(
            cur,
            constraint="worker_invocations_run_id_fkey",
            child_table="worker_invocations",
            child_col="run_id",
            parent_table="runs",
            parent_col="run_id",
            on_delete="SET NULL",
            orphan_sql=_ORPHAN_WI_RUN,
            index_name="idx_worker_invocations_run",
        )
        # worker_invocations.worker_id → workers.worker_id  (REGISTRY ref → RESTRICT).
        # The child-side index is already declared by the DDL owner
        # (``_core_ddl_workforce``: ``idx_worker_invocations_worker``), so pass
        # THAT name: a different name here would make ``CREATE INDEX IF NOT
        # EXISTS`` build a second btree on the same column (double write cost)
        # under a v2 identifier the T-20 gate cannot see, because it lives in a
        # live DB object rather than in source.
        _add_fk_conditional(
            cur,
            constraint="worker_invocations_worker_id_fkey",
            child_table="worker_invocations",
            child_col="worker_id",
            parent_table="workers",
            parent_col="worker_id",
            on_delete="RESTRICT",
            orphan_sql=_ORPHAN_WI_WORKER,
            index_name="idx_worker_invocations_worker",
        )
        # contributions.run_id → runs.run_id  (AUDIT ref → SET NULL).
        _add_fk_conditional(
            cur,
            constraint="contributions_run_id_fkey",
            child_table="contributions",
            child_col="run_id",
            parent_table="runs",
            parent_col="run_id",
            on_delete="SET NULL",
            orphan_sql=_ORPHAN_CONTRIB_RUN,
            index_name="idx_contributions_run",
        )
        # policy_decisions.invocation_id → worker_invocations.invocation_id.
        # AUDIT ref → SET NULL, so a future invocation delete does NOT break the
        # decision log. The column is NOT NULL in the base schema, which would
        # make SET NULL illegal — drop the NOT NULL first (idempotent; safe on a
        # dirty DB). The FK itself still only lands on ZERO orphans (live has 5
        # legacy orphans → it SKIPS, but the nullable change is correct + applied
        # so the FK becomes addable once the legacy rows are reconciled).
        cur.execute(
            "ALTER TABLE policy_decisions ALTER COLUMN invocation_id DROP NOT NULL"
        )
        # Reconciling legacy dangling invocation_ids is gone: a v3 database starts
        # empty, so there is nothing to repair before the FK can land.
        _add_fk_conditional(
            cur,
            constraint="policy_decisions_invocation_id_fkey",
            child_table="policy_decisions",
            child_col="invocation_id",
            parent_table="worker_invocations",
            parent_col="invocation_id",
            on_delete="SET NULL",
            orphan_sql=_ORPHAN_PD_INVOCATION,
            index_name="idx_policy_decisions_invocation",
        )
        # handoff_events had 0 FKs. Add conditional FKs (same skip-on-orphan,
        # constraint-exists guard, child-index-first contract). AUDIT/LOG refs →
        # ON DELETE SET NULL so a handoff record outlives the run/invocation it
        # referenced. The worker_id fields are free-text persona ids (NOT a FK-able
        # registry key) — intentionally left unconstrained.
        _add_fk_conditional(
            cur,
            constraint="handoff_events_run_id_fkey",
            child_table="handoff_events",
            child_col="run_id",
            parent_table="runs",
            parent_col="run_id",
            on_delete="SET NULL",
            orphan_sql=_ORPHAN_HE_RUN,
            index_name="idx_handoff_events_run",
        )
        _add_fk_conditional(
            cur,
            constraint="handoff_events_invocation_id_fkey",
            child_table="handoff_events",
            child_col="invocation_id",
            parent_table="worker_invocations",
            parent_col="invocation_id",
            on_delete="SET NULL",
            orphan_sql=_ORPHAN_HE_INVOCATION,
            index_name="idx_handoff_events_invocation",
        )
    conn.commit()
