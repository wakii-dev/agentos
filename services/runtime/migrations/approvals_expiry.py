"""approvals.expires_at + approval_step_policies.ttl_hours (spec approvals-pagination-expiry R-1).

A pending approval waits at most a TTL (default 7 days, ``AGENTOS_APPROVAL_TTL_HOURS``; one
step may override it with ``approval_step_policies.ttl_hours``). ``Store.create_approval``
stamps ``expires_at``; ``runtime.approval_expiry.expire_overdue`` ends the run of an
approval past it. Backfill (B 2026-11-23): an approval already pending counts from its
``created_at`` — never from the deploy day.

Additive + idempotent: ``ADD COLUMN IF NOT EXISTS``; the backfill only touches pending rows
whose ``expires_at`` is still NULL, so a second run changes nothing.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE approval_step_policies ADD COLUMN IF NOT EXISTS ttl_hours INTEGER
            CHECK (ttl_hours IS NULL OR ttl_hours > 0);
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_approvals_pending_expires "
    "ON approvals (expires_at) WHERE status = 'pending'",
]


def apply_postgres(conn, *, ttl_hours: int | None = None) -> None:
    """Add the columns, then give every pending approval without one its expiry."""
    if ttl_hours is None:
        from services.api.config_run_limits import get_approval_ttl_hours

        ttl_hours = get_approval_ttl_hours()
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
        cur.execute(
            "UPDATE approvals SET expires_at = created_at + make_interval(hours => %s) "
            "WHERE status = 'pending' AND expires_at IS NULL", (int(ttl_hours),))
    conn.commit()


__all__ = ["POSTGRES_DDL", "apply_postgres"]
