"""policy_decisions tenant-scoping (Phase-1, the P1 leak GET /policies/decisions).

``GET /policies/decisions`` + ``/policies/decisions/{id}`` listed/served EVERY
tenant's policy decisions to any holder of ``policy.read`` (no tenant predicate).
The table has no natural tenant column — a decision is tied to an
``worker_invocation`` which is tied to a ``run`` which carries the tenant.

Approach (see spec / REPORT): add a ``tenant_id TEXT`` column + index so the read
path can be tenant-scoped without an N-row join, and BACKFILL it from the linked
run's tenant via ``policy_decisions → worker_invocations → runs.tenant_id`` (now
populated by the runs backfill). Rows that cannot be resolved to a run keep
``tenant_id = NULL`` and are hidden from non-admin reads by the strict filter
(acceptable for an audit read — admin still sees all).

The GET endpoints additionally apply a LIVE join-gate fallback at read time
(``runs.tenant_id`` via the invocation) so a decision written before its column
was stamped is still scoped correctly; the column is the fast path. See
``services/api/app.py`` list/get handlers + ``repos/policy_decisions.py``.

Idempotent + self-healing. ``tenant_id`` is bound/compared as TEXT.
"""
from __future__ import annotations

POSTGRES_POLICY_DECISIONS_TENANT = [
    # tenant_id column (nullable — legacy/unresolvable rows stay NULL → hidden
    # from non-admin reads by the strict filter).
    """
    DO $$ BEGIN
        ALTER TABLE policy_decisions ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_policy_decisions_tenant ON policy_decisions(tenant_id)",
    # Backfill from the linked run's tenant (decision → invocation → run). Only
    # touches rows still missing a tenant (idempotent). Runs without a tenant
    # contribute NULL, which we leave NULL (hidden from non-admin).
    """
    UPDATE policy_decisions pd
       SET tenant_id = r.tenant_id
      FROM worker_invocations ai
      JOIN runs r ON r.run_id = ai.run_id
     WHERE ai.invocation_id = pd.invocation_id
       AND (pd.tenant_id IS NULL OR pd.tenant_id = '')
       AND COALESCE(r.tenant_id, '') <> ''
    """,
]


def apply_postgres(conn) -> None:
    """Apply policy_decisions tenant-scoping to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_POLICY_DECISIONS_TENANT:
            cur.execute(ddl)
    conn.commit()
