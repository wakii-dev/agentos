"""runs.workflow_id → workflows(id) FK (Phase-1 referential integrity).

``runs.workflow_id`` is a free TEXT column with no FK to ``workflows(id)``, so a
run can reference a workflow that does not exist (or was deleted). Phase-1 adds
the constraint — but ONLY when it is safe to do so on the live/legacy DB:

  1. VALIDATE first: count runs whose ``workflow_id`` does not match any
     ``workflows.id`` (excluding the empty sentinel ``''``). If ANY orphan
     exists, the migration LOGS A WARNING with the count and SKIPS the FK — it
     must never break boot on a dirty DB.
  2. Only when zero orphans: add ``runs_workflow_id_fkey`` with
     ``ON DELETE RESTRICT``, guarded so a pre-existing constraint is a no-op.

Idempotent: re-running re-checks orphans and re-adds only if missing. Self-aware
of a dirty DB. Postgres-only (SQLite TestStore does not enforce this FK).
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentops.runtime.migrations.runs_workflow_fk")

_ORPHAN_COUNT_SQL = """
    SELECT count(*) AS n
      FROM runs r
      LEFT JOIN workflows w ON r.workflow_id = w.id
     WHERE w.id IS NULL
       AND r.workflow_id <> ''
"""

_CONSTRAINT_EXISTS_SQL = """
    SELECT 1
      FROM information_schema.table_constraints
     WHERE constraint_name = 'runs_workflow_id_fkey'
       AND table_name = 'runs'
"""

_ADD_FK_SQL = """
    ALTER TABLE runs
      ADD CONSTRAINT runs_workflow_id_fkey
      FOREIGN KEY (workflow_id) REFERENCES workflows(id) ON DELETE RESTRICT
"""


def apply_postgres(conn) -> None:
    """Conditionally add the runs.workflow_id FK. Never breaks boot on a dirty DB.

    Returns nothing; observability is via the module logger (orphan count /
    skip / add).
    """
    with conn.cursor() as cur:
        # Skip if workflows table doesn't exist yet (fresh DB, phase3 not run).
        cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name='workflows'"
        )
        if cur.fetchone() is None:
            logger.debug("workflows table does not exist yet; skipping FK migration")
            return

        # Already present? Nothing to do (idempotent fast path).
        cur.execute(_CONSTRAINT_EXISTS_SQL)
        if cur.fetchone() is not None:
            logger.debug("runs_workflow_id_fkey already present; skipping")
            return

        # Validate: refuse to add the FK if it would fail against existing data.
        cur.execute(_ORPHAN_COUNT_SQL)
        row = cur.fetchone()
        orphans = (row["n"] if hasattr(row, "keys") else row[0]) if row else 0
        if orphans:
            logger.warning(
                "runs.workflow_id FK NOT added: %d orphan run(s) reference a "
                "non-existent workflow. Clean these up, then re-run boot to add "
                "the constraint.", orphans,
            )
            conn.commit()
            return

        cur.execute(_ADD_FK_SQL)
        logger.info("runs_workflow_id_fkey added (0 orphans)")
    conn.commit()
