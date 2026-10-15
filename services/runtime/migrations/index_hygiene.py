"""Index hygiene — two indexes whose owning tables never declared them.

  1. **``marketplace_revenue_ledger(tenant_id)``** — the ledger carries a
     ``tenant_id`` but indexed none, so a per-tenant revenue rollup seq-scans.
  2. **``tenant_domains(domain_id)``** — ``tenant_domains`` indexes ``tenant_id``
     but not ``domain_id``; the reverse lookup ("which tenants declared domain X")
     and the FK to ``domains(slug)`` both want it.

What used to be here and is now gone: the duplicate-index reconciliation for
``contributions``. Two v2 migrations each created a single-column ``(agent_id)``
and ``(run_id)`` index under DIFFERENT names, so every database carried two
byte-identical indexes per column, and this module had to prove they were
equivalent and then either drop one of them or rename it. In v3 the
three places that create those indexes (``base_schema``, ``phase4/postgres.sql``,
``phase4b_tasks_extend.sql``) all use the SAME canonical names
(``idx_contributions_run`` / ``idx_contributions_worker``), so ``IF NOT EXISTS``
makes the later two no-ops and there is no duplicate to clean up. That also
removes the last index rename from the migration tree (R-2b gate: the stage grep
for the SQL rename keyword must count 0).

Idempotent (``IF NOT EXISTS``), Postgres-only.
"""
from __future__ import annotations

_ADD_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_marketplace_revenue_ledger_tenant "
    "ON marketplace_revenue_ledger(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_tenant_domains_domain "
    "ON tenant_domains(domain_id)",
)


def apply_postgres(conn) -> None:
    """Add the two missing indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in _ADD_INDEXES:
            cur.execute(ddl)
    conn.commit()
