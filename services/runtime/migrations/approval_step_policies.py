"""Migration: ``approval_step_policies`` — the platform-admin auto-approval policy of one
approval step of one flow, per tenant (spec approval-policy-admin R-2, R-3, R-11, R-12).

One live row per (tenant, ``flow_key``, step): ``flow_key`` is the pack workflow id
(``definition._pack_ref.workflow_id``) else ``workflows.id`` (``approval_step_policy.
flow_key_of``). A row is never updated in place for a mode change: the live row turns
``superseded`` and a new row is inserted, so the table IS the change history. The
run-time flags (``needs_review``, ``needs_attention``) change ``status`` of the live row.

``mode = 'inherit_parent'`` iff ``fallback IS NOT NULL`` (CHECK). ``step_fingerprint``
is the step's fingerprint when the admin saved it: a different fingerprint at run time
means the step changed since ("cần xem lại").

The same migration retires every live row of the old per-person table
``approval_auto_rules`` (status ``off`` + one ``approval.auto_rule.retired`` audit event
each); the second run finds nothing live and changes nothing.

Tenant RLS pair shared with the other approval side tables (``_tenant_rls``; declarative,
TD-0437). Idempotent (``IF NOT EXISTS``).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements
from .approval_auto_rules import TABLE as OLD_TABLE

logger = logging.getLogger(__name__)

TABLE = "approval_step_policies"
#: ``actor`` / ``disabled_by`` of the rows this migration retires.
RETIRE_ACTOR = "system:migration-2285"
RETIRE_EVENT = "approval.auto_rule.retired"


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id                 BIGSERIAL PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            flow_key           TEXT NOT NULL,
            step_id            TEXT NOT NULL,
            mode               TEXT NOT NULL
                               CHECK (mode IN ('require', 'auto', 'inherit_parent')),
            fallback           TEXT CHECK (fallback IN ('require', 'auto')),
            step_fingerprint   TEXT NOT NULL,
            uses_own_pat       BOOLEAN NOT NULL DEFAULT FALSE,
            set_by             TEXT NOT NULL,
            set_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
            setter_departments JSONB NOT NULL DEFAULT '[]'::jsonb,
            status             TEXT NOT NULL DEFAULT 'active'
                               CHECK (status IN ('active', 'needs_attention', 'needs_review',
                                                 'superseded')),
            status_reason      TEXT,
            status_at          TIMESTAMPTZ,
            superseded_at      TIMESTAMPTZ,
            CHECK ((mode = 'inherit_parent') = (fallback IS NOT NULL))
        )
        """,
        f"""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_{TABLE}_live
            ON {TABLE}(tenant_id, flow_key, step_id) WHERE status <> 'superseded'
        """,
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_flow ON {TABLE}(flow_key, step_id)",
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_set_at ON {TABLE}(set_at)",
        # #2364 (ADR-0109): the flow's owner lets the run's INITIATOR decide this step's
        # approvals (separation-of-duties exception by policy). Off unless an admin turns it on.
        f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS initiator_may_decide "
        "BOOLEAN NOT NULL DEFAULT FALSE",
        *tenant_rls_statements(TABLE),
        # The retire INSERT names audit_events.tenant_id; same idempotent ALTER as
        # ``_steps_core`` so this step does not depend on the order of the two.
        "ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT ''",
        f"""
        WITH off AS (
            UPDATE {OLD_TABLE} SET status = 'off', disabled_by = '{RETIRE_ACTOR}',
                   disabled_at = now(), updated_at = now()
             WHERE status <> 'off'
            RETURNING id, tenant_id, workflow_id, step_id, enabled_by)
        INSERT INTO audit_events (actor, event_type, payload_json, created_at, tenant_id)
        SELECT '{RETIRE_ACTOR}', '{RETIRE_EVENT}',
               jsonb_build_object('rule_id', id, 'workflow_id', workflow_id,
                                  'step_id', step_id, 'enabled_by', enabled_by),
               now(), tenant_id
          FROM off
        """,
    )


def apply_postgres(conn) -> None:
    """Apply the approval-step policy schema and retire the old rules. Idempotent.
    ``approval_auto_rules`` must exist first (``_steps_core`` applies it just before)."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("%s schema applied (%d statements)", TABLE, len(sqls))


__all__ = ["RETIRE_ACTOR", "RETIRE_EVENT", "TABLE", "apply_postgres", "statements"]
