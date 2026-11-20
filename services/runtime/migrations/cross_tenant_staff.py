"""Migration: ``cross_tenant_staff_grants`` — "nhân viên dùng chung" (spec cross-tenant-staff,
ADR-0106).

One row per (person, target tenant) a lead of the person's HOME tenant allowed them to work
in. ``tenant_id`` is the HOME tenant (the lead's tenant, the RLS column); ``target_tenant``
is where the person may act. No expiry column on purpose (D-4). Soft-delete by ``status``
(``active`` → ``revoked``): re-granting after a revoke is a NEW row, so history stays
readable; a partial unique index keeps at most ONE live grant per (person, target).

``source`` = ``lead`` (granted on "Nhân sự của phòng") or ``migration`` (a row converted
from a self-ticked group PAT by ``workers.cross_tenant_staff_backfill``, R-13).

Tenant RLS pair shared with the other side tables (``_tenant_rls``; declarative, TD-0437):
the run-time read in the target tenant reads rows whose ``tenant_id`` is the home tenant on
purpose, and only ``workers.cross_tenant_staff`` does that (always filtered by person +
target + status). Idempotent (``IF NOT EXISTS``).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE = "cross_tenant_staff_grants"


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id             TEXT PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            person_sub     TEXT NOT NULL CHECK (person_sub <> ''),
            target_tenant  TEXT NOT NULL,
            status         TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active', 'revoked')),
            dept_key       TEXT NOT NULL DEFAULT '',
            source         TEXT NOT NULL DEFAULT 'lead'
                           CHECK (source IN ('lead', 'migration')),
            granted_by     TEXT NOT NULL,
            granted_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            revoked_by     TEXT,
            revoked_at     TIMESTAMPTZ,
            revoke_note    TEXT,
            CONSTRAINT {TABLE}_not_home CHECK (target_tenant <> tenant_id)
        )
        """,
        f"""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_{TABLE}_live
            ON {TABLE}(person_sub, target_tenant) WHERE status = 'active'
        """,
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_target ON {TABLE}(target_tenant, person_sub)",
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_home ON {TABLE}(tenant_id, status)",
        *tenant_rls_statements(TABLE),
    )


def apply_postgres(conn) -> None:
    """Apply the cross-tenant staff grant schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("%s schema applied (%d statements)", TABLE, len(sqls))


__all__ = ["TABLE", "apply_postgres", "statements"]
