"""Workflow tenant-scoping schema (fix/workflows-tenant-scope-and-invalidate).

Adds ``workflows.tenant_id`` so workflows become tenant-scoped DATA — the hard
multi-tenant isolation boundary (one tenant must not see / read another tenant's
workflows on the /templates list or via GET /workflows/:id).

Idempotent. Follows the ``cross_domain_orchestration.py`` pattern (an
``apply_postgres(conn)`` entrypoint registered from ``migrations.apply``).

Backfill semantics (intentional — see spec):
  * Existing rows get ``tenant_id = NULL`` (legacy / untagged).
  * The list/get filters are STRICT (``tenant_id = tenant_of(p)``), so legacy
    NULL rows naturally disappear from user-facing reads (no deletion — data is
    kept, just not served). All current active workflows are untagged test junk,
    so this yields a clean per-tenant slate going forward.

``tenant_id`` is bound as TEXT everywhere (recall the enabled-boolean bug —
psycopg does not implicitly cast across types).
"""
from __future__ import annotations

POSTGRES_WORKFLOWS_TENANT = [
    # workflows.tenant_id — per-tenant ownership (hard isolation boundary).
    #
    # D1 fresh-DB fix (2026-06-17): guard the whole block on the existence of the
    # ``workflows`` table. This Phase-4 step runs inside ``migrations.apply`` (via
    # ``_apply_workflows_tenant_postgres``) BEFORE ``migrations_phase3`` creates the
    # ``workflows`` table (phase3 runs last in ``migrate.py``). On a brand-new/empty
    # DB the previously-unguarded ``CREATE INDEX … ON workflows`` raised
    # ``UndefinedTable: relation "workflows" does not exist`` and aborted the entire
    # deploy gate — blocking every fresh-env / disaster-recovery bootstrap (reproduced
    # live on cluster PG). The column + index are REDUNDANTLY and authoritatively
    # created by phase3 (migrations_phase3.py: workflows CREATE + tenant_id + index),
    # so on a fresh DB this step safely no-ops and lets phase3 own it; on a DRIFTED DB
    # (workflows already exists, pre-tenant) it backfills the column + index as before.
    # Idempotent either way.
    """
    DO $$ BEGIN
        IF EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'workflows'
        ) THEN
            ALTER TABLE workflows ADD COLUMN IF NOT EXISTS tenant_id TEXT;
            CREATE INDEX IF NOT EXISTS idx_workflows_tenant ON workflows(tenant_id);
        END IF;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Apply workflow tenant-scoping schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_WORKFLOWS_TENANT:
            cur.execute(ddl)
    conn.commit()
