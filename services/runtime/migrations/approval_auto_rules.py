"""Migration: ``approval_auto_rules`` — "tự duyệt bước này từ lần sau"
(spec auto-approve-and-access-confirmation R-A1..R-A7).

One row per (tenant, workflow, approval step) a person turned auto-approve on for. The
row is never deleted (soft-delete by ``status``: ``active`` → ``needs_attention`` when the
enabler can no longer stand behind it, ``off`` when someone turns it off). At most ONE
non-``off`` row per (tenant, workflow, step): a partial unique index, so turning it on
again after ``off`` is a new row and the history stays readable.

``enabler_departments`` is the enabler's department codes at enable time: the run-time
re-check (``approval_auto_rules.enabler_may_decide``) needs them to resolve the enabler's
org units the same way ``membership.may_decide`` does for a signed-in principal.

Tenant RLS pair shared with the other approval side tables (``_tenant_rls``; declarative,
TD-0437). Idempotent (``IF NOT EXISTS``).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE = "approval_auto_rules"


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id                  BIGSERIAL PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            workflow_id         TEXT NOT NULL,
            step_id             TEXT NOT NULL,
            enabled_by          TEXT NOT NULL,
            enabled_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            enabler_departments JSONB NOT NULL DEFAULT '[]'::jsonb,
            status              TEXT NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'needs_attention', 'off')),
            attention_reason    TEXT,
            disabled_by         TEXT,
            disabled_at         TIMESTAMPTZ,
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
        f"""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_{TABLE}_live
            ON {TABLE}(tenant_id, workflow_id, step_id) WHERE status <> 'off'
        """,
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_workflow ON {TABLE}(tenant_id, workflow_id)",
        *tenant_rls_statements(TABLE),
    )


def apply_postgres(conn) -> None:
    """Apply the auto-approve rule schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("%s schema applied (%d statements)", TABLE, len(sqls))


__all__ = ["TABLE", "apply_postgres", "statements"]
