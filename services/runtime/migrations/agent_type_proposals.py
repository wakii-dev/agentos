"""Migration: agent_type_proposals table (authoring-loop R-B3, Phase-2).

Moves the agent-type proposal queue off the JSON file
(``data/agent_type_proposals.json`` — dev junk, no tenant) onto Postgres so it
is multi-replica safe and hard tenant-isolated.

Storage shape (hybrid, mirrors team_sessions / onboarding_sessions): the full
proposal dict lives in a ``data`` JSONB blob so the public return contract of
``proposals.py`` (top-level ``approved_by`` / ``rejection_reason`` / ``history`` …)
is preserved verbatim; the columns we filter/index on (``tenant_id``, ``status``,
``proposed_id``) are promoted out of the blob. This deviates from the columnar
sketch in spec §4.5 — see Reviewer Log Pass-2 — but satisfies every R-B3
acceptance criterion (tenant_id is a column + mandatory filter, multi-replica
safe, no JSON file) while keeping the dict shape stable.

Idempotent: safe to re-run.
"""
from __future__ import annotations

# Lifecycle statuses. ``withdrawn`` is the owner-cancel terminal state added by
# the proposal-lifecycle feature; it is INTENTIONALLY part of the canonical CHECK
# below AND re-asserted by the idempotent ALTER block so a fresh DB and an already-
# created DB converge on the same constraint (CREATE TABLE IF NOT EXISTS never
# alters an existing table's CHECK).
POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS agent_type_proposals (
        id           TEXT PRIMARY KEY,
        tenant_id    TEXT NOT NULL,
        proposed_id  TEXT NOT NULL,
        status       TEXT NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
        data         JSONB NOT NULL DEFAULT '{}',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # Idempotent CHECK widening for pre-existing tables created before
    # ``withdrawn`` existed. DROP IF EXISTS + named ADD is safe to re-run: the
    # constraint name is stable, the drop is a no-op when absent, and the add is
    # skipped only when the prior named constraint was already replaced. Status is
    # stored as TEXT (never an int/bool) so a 'withdrawn' literal round-trips.
    "ALTER TABLE agent_type_proposals DROP CONSTRAINT IF EXISTS agent_type_proposals_status_check",
    "ALTER TABLE agent_type_proposals ADD CONSTRAINT agent_type_proposals_status_check "
    "CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn'))",
    "CREATE INDEX IF NOT EXISTS idx_atp_tenant_status ON agent_type_proposals(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_atp_created ON agent_type_proposals(created_at)",
]


def apply_postgres(conn) -> None:
    """Apply agent_type_proposals DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
