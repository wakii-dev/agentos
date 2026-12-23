"""Tenant denormalization onto the audit core (Phase-2a).

The high-read audit/log tables ``worker_invocations``, ``contributions`` and
``handoff_events`` carry no direct tenant column — they are only reachable to a
tenant via a fragile join to ``runs`` (and, for ``policy_decisions``, a two-hop
join). This migration denormalizes ``tenant_id`` onto each so the tables become
DIRECTLY tenant-scopable (a fast index filter) for FUTURE read paths and as
defense-in-depth, without changing the Phase-1 join-based read gates that
already protect the user-facing endpoints.

What it does (idempotent, never breaks boot on a dirty/legacy DB):
  1. ADD COLUMN IF NOT EXISTS ``tenant_id TEXT`` on the three tables.
  2. CREATE INDEX IF NOT EXISTS on each ``tenant_id``.
  3. BACKFILL the column from the owning run's tenant:
       * ``worker_invocations``  → via ``run_id``
       * ``contributions``      → via ``run_id``
       * ``handoff_events``     → via ``run_id`` (direct, cross-domain rows carry
         it) OR via ``invocation_id`` → ``worker_invocations.run_id`` → run.
     Only NULL rows are touched (idempotent). Rows that cannot be resolved to a
     tenant are LEFT NULL (legacy audit records — never guessed, never deleted).

This is purely additive (column + index + backfill). Read endpoints are NOT
changed in this phase — Phase-1 already gates the user-facing readers via joins.

``tenant_id`` is bound/compared as TEXT everywhere (recall the enabled-boolean
bug — psycopg does not implicitly cast across types).
"""
from __future__ import annotations

POSTGRES_AUDIT_CORE_TENANT = [
    # ── 1. Columns (additive, idempotent) ───────────────────────────────────
    """
    DO $$ BEGIN
        ALTER TABLE worker_invocations ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE contributions ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE handoff_events ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    # ── 2. Indexes (one per new tenant column) ───────────────────────────────
    "CREATE INDEX IF NOT EXISTS idx_worker_invocations_tenant ON worker_invocations(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_contributions_tenant ON contributions(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_handoff_events_tenant ON handoff_events(tenant_id)",
    # ── 3. Backfill from the owning run's tenant ─────────────────────────────
    # worker_invocations via run_id. Only NULL rows; unresolvable rows stay NULL.
    """
    UPDATE worker_invocations ai
       SET tenant_id = r.tenant_id
      FROM runs r
     WHERE r.run_id = ai.run_id
       AND ai.tenant_id IS NULL
       AND ai.run_id IS NOT NULL
       AND COALESCE(r.tenant_id, '') <> ''
    """,
    # contributions via run_id.
    """
    UPDATE contributions c
       SET tenant_id = r.tenant_id
      FROM runs r
     WHERE r.run_id = c.run_id
       AND c.tenant_id IS NULL
       AND c.run_id IS NOT NULL
       AND COALESCE(r.tenant_id, '') <> ''
    """,
    # handoff_events via its OWN run_id (cross-domain rows carry run_id directly).
    """
    UPDATE handoff_events h
       SET tenant_id = r.tenant_id
      FROM runs r
     WHERE r.run_id = h.run_id
       AND h.tenant_id IS NULL
       AND h.run_id IS NOT NULL
       AND COALESCE(r.tenant_id, '') <> ''
    """,
    # handoff_events via invocation_id → worker_invocations.run_id → run (covers
    # the agent-runtime handoffs that have no own run_id but link an invocation).
    """
    UPDATE handoff_events h
       SET tenant_id = r.tenant_id
      FROM worker_invocations ai
      JOIN runs r ON r.run_id = ai.run_id
     WHERE ai.invocation_id = h.invocation_id
       AND h.tenant_id IS NULL
       AND h.invocation_id IS NOT NULL
       AND COALESCE(r.tenant_id, '') <> ''
    """,
]


def apply_postgres(conn) -> None:
    """Apply audit-core tenant denormalization to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AUDIT_CORE_TENANT:
            cur.execute(ddl)
    conn.commit()
