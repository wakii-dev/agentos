"""Migration: ``approval_amendments`` — what an approver changed on an approval card
(spec access-request-chat-self-service R-10).

One row per changed input of one decision: who, when, the input's value before and the
value the approver set. The run's own inputs row is never rewritten — the run reads its
inputs overlaid with these rows (``runtime/approval_amendments.py``), so the original
request and every change stay visible on the run page.

Append-only: a trigger refuses UPDATE and DELETE (an audit trail that can be edited is
not one — rules §5.3, nothing is removed). Tenant column stamped from the run, with the
shared RLS pair (``_tenant_rls``; declarative, as everywhere — TD-0437). No FK: the
approval row is the parent by id, the same shape as the other approval side tables.
Idempotent (``IF NOT EXISTS`` / ``CREATE OR REPLACE`` + guarded trigger).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE = "approval_amendments"


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id           BIGSERIAL PRIMARY KEY,
            approval_id  TEXT NOT NULL,
            run_id       TEXT NOT NULL,
            step_id      TEXT NOT NULL,
            tenant_id    TEXT,
            input_name   TEXT NOT NULL,
            old_value    TEXT,
            new_value    TEXT NOT NULL,
            amended_by   TEXT NOT NULL,
            amended_at   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_approval ON {TABLE}(approval_id, id)",
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_run ON {TABLE}(run_id, id)",
        f"""
        CREATE OR REPLACE FUNCTION trg_{TABLE}_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '{TABLE} is append-only (id=%)', OLD.id;
        END $$ LANGUAGE plpgsql
        """,
        f"DROP TRIGGER IF EXISTS {TABLE}_append_only ON {TABLE}",
        f"""
        CREATE TRIGGER {TABLE}_append_only BEFORE UPDATE OR DELETE ON {TABLE}
            FOR EACH ROW EXECUTE FUNCTION trg_{TABLE}_append_only()
        """,
        *tenant_rls_statements(TABLE),
    )


def apply_postgres(conn) -> None:
    """Apply the approval-amendment audit schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("%s schema applied (%d statements)", TABLE, len(sqls))


__all__ = ["TABLE", "apply_postgres", "statements"]
