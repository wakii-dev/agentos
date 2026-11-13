"""Cross-domain enterprise orchestration schema (spec enterprise-orchestration,
T-02/T-04/T-06/T-07).

Idempotent. Follows the ``value_metrics.py`` pattern (an ``apply_postgres(conn)``
entrypoint registered from ``migrations.apply``).

What it does (all additive, backward-compatible):
  * ``worker_invocations.domain`` — the domain pack id a functional step ran
    under, so ``GET /runs/:id/skill-work`` can bucket nodes into per-domain
    swimlanes (R-07/R-08). NULL for single-domain runs → existing behaviour.
  * ``handoff_events.cross_domain`` + ``handoff_events.run_id`` — mark a handoff
    that crosses a domain boundary (R-03) and let it be queried by run without a
    join through ``worker_invocations`` (the cross-domain orchestrator records the
    boundary hop directly). NULL/FALSE for intra-domain handoffs.

No new business table is created — the accountability chain reuses the existing
``worker_invocations`` / ``contributions`` / ``handoff_events`` tables.
"""
from __future__ import annotations

from ._fk import Fk

HE_RUN_FK = Fk("handoff_events_run_id_fkey", "handoff_events", "run_id",
               "runs(run_id)", "SET NULL")

POSTGRES_CROSS_DOMAIN = [
    # worker_invocations.domain — per-step domain pack id (swimlane bucket).
    """
    DO $$ BEGIN
        ALTER TABLE worker_invocations ADD COLUMN IF NOT EXISTS domain TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    # handoff_events.cross_domain + run_id — boundary-hop marker + direct run scope.
    """
    DO $$ BEGIN
        ALTER TABLE handoff_events ADD COLUMN IF NOT EXISTS cross_domain BOOLEAN NOT NULL DEFAULT FALSE;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE handoff_events ADD COLUMN IF NOT EXISTS run_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE handoff_events ADD COLUMN IF NOT EXISTS from_domain TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE handoff_events ADD COLUMN IF NOT EXISTS to_domain TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_handoff_events_run ON handoff_events(run_id)",
    # TD-0386: the owner of the column owns its FK (AUDIT ref → SET NULL).
    HE_RUN_FK.ensure(),
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_domain ON worker_invocations(run_id, domain)",
]


def apply_postgres(conn) -> None:
    """Apply cross-domain orchestration schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_CROSS_DOMAIN:
            cur.execute(ddl)
    conn.commit()
