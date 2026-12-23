"""Migration: ``cross_tenant_policies`` — head-office read scope as DATA (T-23).

``runtime/workers/ho_access`` decides whether a head-office reader may see
another tenant's roster. That decision is POLICY, so it must be a row an admin
can change, not a literal in code (rules.md §4.5 "policy is data"). The module
already reads this table and degrades to its in-code ``DEFAULT_POLICY`` when the
table is absent or unreadable (proven by
``test_workforce_ho_access.py::test_a_db_fault_degrades_to_the_code_default``),
which is why creating it is additive and changes nothing on its own.

**No row is seeded.** Absent row = the reviewed code default. A row can only ever
NARROW what the code default already allows (the module intersects, it does not
union — ``test_a_db_row_can_never_widen_beyond_the_code_default``), so an
accidental row cannot open the wall between the two retail chains.

``mode`` is CHECK-constrained to ``'read'`` as a second layer: cross-tenant WRITE
is not a thing this platform does (``ho_access.assert_read_only``), so a row
asking for it must not be storable in the first place.

Idempotent.
"""
from __future__ import annotations

POSTGRES_CROSS_TENANT_POLICIES = [
    """
    CREATE TABLE IF NOT EXISTS cross_tenant_policies (
        id              TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        source_tenant   TEXT NOT NULL,
        org_unit_scopes JSONB NOT NULL DEFAULT '[]',
        mode            TEXT NOT NULL DEFAULT 'read'
                        CONSTRAINT chk_cross_tenant_mode CHECK (mode IN ('read')),
        enabled         BOOLEAN NOT NULL DEFAULT TRUE,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_cross_tenant_policies UNIQUE (tenant_id, source_tenant)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cross_tenant_policies_tenant "
    "ON cross_tenant_policies(tenant_id) WHERE enabled",
]


def apply_postgres(conn) -> None:
    """Apply the cross-tenant policy table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_CROSS_TENANT_POLICIES:
            cur.execute(ddl)
    conn.commit()


__all__ = ["POSTGRES_CROSS_TENANT_POLICIES", "apply_postgres"]
