"""Migration: ticket-trigger cursor + the spawned-run ledger (digital-worker-factory T-5/T-6).

Three tables, one module (the orchestrator pre-registered one slot for this slice):

* ``trigger_cursor`` — one row per armed ``ticket`` trigger of a workflow: the poll
  config (server, tool, query, interval — the DB copy of the pack trigger, so a poll
  firing never reads the pack file at runtime, rules §5.1) and the **watermark**.
  The watermark only advances after every ticket of the batch has a ledger row below.
* ``scheduled_job_days`` — one row per (platform job, calendar day): the claim that
  makes a daily job (owner-credential expiry/reminder) run once per day even when its
  Schedule fires twice.
* ``run_spawns`` — the exactly-once ledger for every run the platform starts on its
  own: one row per ``spawn_key`` (``sha256`` of ``tenant, trigger, ticket key,
  ticket updated`` for a ticket; of ``parent run, step, item_key`` for a handoff).
  ``run_id`` is written once; ``dispatched_at`` is set only after the Temporal child
  start was accepted (or proven already started). A poll/handoff that crashes in
  between re-dispatches the SAME run id — never a second run.

Idempotent (``IF NOT EXISTS`` only); ORDER-DEPENDENT: after ``agentos_core``
(``workflows``, ``runs``). RLS pair on both (TD-0437 semantics, see ``_tenant_rls``).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE_CURSOR = "trigger_cursor"
TABLE_SPAWNS = "run_spawns"
TABLE_JOB_DAYS = "scheduled_job_days"

#: ``run_spawns.origin`` — who asked for the run.
SPAWN_ORIGINS = ("ticket", "handoff")


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    origins = ", ".join(f"'{o}'" for o in SPAWN_ORIGINS)
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_CURSOR} (
            tenant_id    TEXT NOT NULL,
            trigger_key  TEXT NOT NULL,
            workflow_id  TEXT NOT NULL REFERENCES workflows(id),
            server_key   TEXT NOT NULL,
            tool_name    TEXT NOT NULL,
            query        TEXT NOT NULL,
            interval_s   INTEGER NOT NULL
                CONSTRAINT chk_trigger_cursor_interval CHECK (interval_s BETWEEN 120 AND 300),
            watermark    TEXT,
            status       TEXT NOT NULL DEFAULT 'active'
                CONSTRAINT chk_trigger_cursor_status CHECK (status IN ('active', 'disabled')),
            last_polled_at TIMESTAMPTZ,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (tenant_id, trigger_key)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_trigger_cursor_workflow ON "
        f"{TABLE_CURSOR} (workflow_id)",
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_SPAWNS} (
            spawn_key      TEXT PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            origin         TEXT NOT NULL
                CONSTRAINT chk_run_spawns_origin CHECK (origin IN ({origins})),
            source_ref     TEXT NOT NULL,
            item_key       TEXT NOT NULL,
            item_version   TEXT NOT NULL DEFAULT '',
            workflow_id    TEXT NOT NULL REFERENCES workflows(id),
            parent_run_id  TEXT REFERENCES runs(run_id),
            run_id         TEXT REFERENCES runs(run_id),
            claimed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            dispatched_at  TIMESTAMPTZ
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_run_spawns_pending ON {TABLE_SPAWNS} "
        f"(tenant_id, origin, source_ref) WHERE dispatched_at IS NULL",
        # #2947: a ticket deferred behind a chain a person started — the ledger row WITHOUT a run
        # (``run_id`` NULL) keeps the ticket as read until the chain ends (``triggers.ticket_hold``).
        f"ALTER TABLE {TABLE_SPAWNS} ADD COLUMN IF NOT EXISTS held_item JSONB",
        f"CREATE INDEX IF NOT EXISTS idx_run_spawns_held ON {TABLE_SPAWNS} "
        f"(tenant_id, origin, source_ref) WHERE run_id IS NULL AND held_item IS NOT NULL",
        # Platform jobs that must run at most once per calendar day (no tenant: the job
        # itself spans tenants). The Temporal Schedule fires the job; this row decides.
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_JOB_DAYS} (
            job_name   TEXT NOT NULL,
            job_day    DATE NOT NULL,
            result     JSONB,
            ran_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (job_name, job_day)
        )
        """,
        *tenant_rls_statements(TABLE_CURSOR),
        *tenant_rls_statements(TABLE_SPAWNS),
    )


def apply_postgres(conn) -> None:
    """Apply the trigger-cursor + spawn-ledger schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("trigger_cursor schema applied (%d statements)", len(sqls))


__all__ = ["SPAWN_ORIGINS", "TABLE_CURSOR", "TABLE_JOB_DAYS", "TABLE_SPAWNS",
           "apply_postgres", "statements"]
