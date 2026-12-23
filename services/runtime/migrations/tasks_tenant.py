"""Tasks tenant-scoping schema (fix/phase0-tenant-leaks-runviews-inbox).

Adds ``tasks.tenant_id`` so the agent Work Inbox becomes tenant-scoped DATA —
the hard multi-tenant isolation boundary. Before this fix the ``tasks`` table had
no tenant column, so any user holding ``inbox.read`` saw EVERY tenant's tasks
(P0 cross-tenant leak).

Idempotent. Mirrors ``approvals_tenant.py`` (an ``apply_postgres(conn)``
entrypoint registered from ``migrations.apply``).

Backfill semantics (intentional — no reliable tenant source for legacy rows):
  * Existing rows get ``tenant_id = NULL`` (legacy / untagged). Legacy tasks
    carry no run_id/tenant column, so there is nothing trustworthy to backfill
    from — a guessed tenant would be a worse leak than hiding them.
  * The list/get filters are STRICT (``tenant_id = tenant_of(p)``), so legacy
    NULL rows naturally disappear from user-facing reads (no deletion — data is
    kept, just not served). New tasks are stamped with the creator's tenant.

``tenant_id`` is bound as TEXT everywhere (recall the enabled-boolean bug —
psycopg does not implicitly cast across types).
"""
from __future__ import annotations

POSTGRES_TASKS_TENANT = [
    # tasks.tenant_id — per-tenant ownership (hard isolation boundary).
    #
    # D1 fresh-DB fix (2026-06-17): guard on ``tasks``-table existence. This step runs
    # inside ``migrations.apply`` BEFORE phase4b (``migrations_phase4b``) creates the
    # ``tasks`` table, so on a brand-new/empty DB the previously-unguarded
    # ``CREATE INDEX … ON tasks`` raised ``UndefinedTable: relation "tasks" does not
    # exist`` and aborted the deploy gate. ``migrate.py`` now runs phase4b (creates
    # tasks) and then a SECOND idempotent ``migrations.apply`` pass, so this step lands
    # the tenant column + index once ``tasks`` exists; on the fresh first pass it safely
    # no-ops. Idempotent on existing/drifted DBs too.
    """
    DO $$ BEGIN
        IF EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'tasks'
        ) THEN
            ALTER TABLE tasks ADD COLUMN IF NOT EXISTS tenant_id TEXT;
            CREATE INDEX IF NOT EXISTS idx_tasks_tenant ON tasks(tenant_id);
        END IF;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Apply tasks tenant-scoping schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_TASKS_TENANT:
            cur.execute(ddl)
    conn.commit()
