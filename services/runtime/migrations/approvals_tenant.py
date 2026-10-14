"""approvals tenant-scoping (the /inbox cross-tenant leak).

``GET /inbox`` listed EVERY tenant's approvals to any holder of the inbox role
(no tenant predicate). The ``approvals`` table had no natural tenant column — an
approval is tied to a ``run`` which carries the tenant (``runs.tenant_id``).

Approach (mirrors ``workflows_tenant.py`` / ``policy_decisions_tenant.py``):
add a ``tenant_id TEXT`` column + index so the read path can be tenant-scoped
without a join, BACKFILL it from the parent run, and STAMP it at create time
(``store.create_approval`` derives it from the run). Rows whose run carries no
tenant keep ``tenant_id = NULL`` and stay visible to all (legacy/untagged —
cannot be isolated), matching the ``runs`` / ``workflows`` legacy semantics.

Idempotent + self-healing. ``tenant_id`` is bound/compared as TEXT (recall the
enabled-boolean bug — psycopg does not implicitly cast across types).
"""
from __future__ import annotations

POSTGRES_APPROVALS_TENANT = [
    # approvals.tenant_id — per-tenant ownership (hard isolation boundary).
    # Nullable: legacy / run-less rows stay NULL → visible to all (cannot be
    # isolated), mirroring runs/workflows legacy semantics.
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_approvals_tenant ON approvals(tenant_id)",
    # Backfill from the parent run's tenant. Only touches rows still missing a
    # tenant whose run has a non-blank tenant (idempotent). Runs without a
    # tenant contribute NULL, which we leave NULL (visible to all).
    """
    UPDATE approvals
       SET tenant_id = (
           SELECT r.tenant_id FROM runs r WHERE r.run_id = approvals.run_id
       )
     WHERE (tenant_id IS NULL OR tenant_id = '')
       AND run_id IS NOT NULL
       AND EXISTS (
           SELECT 1 FROM runs r
            WHERE r.run_id = approvals.run_id
              AND COALESCE(r.tenant_id, '') <> ''
       )
    """,
]


def apply_postgres(conn) -> None:
    """Apply approvals tenant-scoping to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_APPROVALS_TENANT:
            cur.execute(ddl)
    conn.commit()
