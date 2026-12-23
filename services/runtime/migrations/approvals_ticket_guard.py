"""Migration: reject-blocks-ticket + failed auto-run rows (spec approvals-rejected-block-failed-runs).

Four changes, one module (the spec's T-1 owns the schema of the whole feature):

* ``ticket_scan_blocks`` — one ACTIVE row per (tenant, ticket key): a person rejected an
  approval inside a run the ticket trigger started, so the poll no longer mints runs for
  that ticket (R-1). ``released`` keeps the row as history once "Cho quét lại" is used
  (R-2); a later rejection opens a new row. The partial UNIQUE index is the data-layer
  guarantee of "one active block per ticket" (a 2nd rejection ⇒ ``ON CONFLICT DO NOTHING``).
* ``auto_run_failures`` — the "Chạy lỗi" tab (R-4, R-5): one row per failed auto-run
  lifecycle step; ``open`` is the only visible state, every other status is hidden
  history. At most one ``open`` row per (tenant, ticket, trigger) — the partial UNIQUE index.
  Written by T-2 (``auto_run_failure``), read/updated by T-4; the schema lives here so the
  whole feature has ONE migration (spec §Tasks).
* ``tool_invocations.error_code`` / ``.degraded`` — what the ledger needs for
  ``run_faults`` to classify a failed call by CODE (never by wording) and to leave a
  declared-degrade read out of the count (R-3, OQ-3).
* ``run_held_writes`` — one row per write / handoff a hold door kept back (B 2026-11-20,
  #2352: the "Chạy lỗi" detail shows what was NOT sent so AMS can do it by hand). Written by
  ``run_held_writes.record`` at the moment of the hold (the failure row does not exist yet),
  one row per (tenant, run, step, kind); the payload is the REDACTED request.

Vocabularies come from ``_status_vocab`` (named CHECKs, DDL ≡ vocabulary). Idempotent
(``IF NOT EXISTS`` / guarded policy); ORDER-DEPENDENT: after ``agentos_core``
(``workflows``, ``runs``), ``base_schema`` (``approvals``) and ``mcp_hub`` (owns
``tool_invocations`` — the two ``ADD COLUMN`` are bare on purpose, like
``worker_service_grants``: a missing ledger column must fail loud, not silently).
Declarative RLS pair on the three new tables (``_tenant_rls``, TD-0437 semantics).
"""
from __future__ import annotations

import logging

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE_BLOCKS = "ticket_scan_blocks"
TABLE_FAILURES = "auto_run_failures"
TABLE_HELD = "run_held_writes"
RESOLVED_NOTE = "Chạy lại thành công"
RERUN_STILL_FAILING_NOTE = "Chạy lại vẫn chưa qua"
RERUN_ANCESTOR_LIMIT = 32
RERUN_MATCH_ORDER_SQL = "match_depth ASC, waiting_id DESC"

# Shared by the live writer and the backfill. The outer candidate supplies run_id and tenant_id.
RERUN_ANCESTORS_SQL = """
    WITH RECURSIVE ancestors (run_id, parent_run_id, depth) AS (
        SELECT r.run_id, r.parent_run_id, 0 FROM runs r
        WHERE r.run_id = candidate.run_id AND r.tenant_id = candidate.tenant_id
        UNION ALL
        SELECT r.run_id, r.parent_run_id, a.depth + 1 FROM ancestors a
        JOIN runs r ON r.run_id = a.parent_run_id AND r.tenant_id = candidate.tenant_id
        WHERE a.depth < %s
    )
    SELECT run_id, min(depth) AS match_depth FROM ancestors GROUP BY run_id
"""

# The earliest failure is the successor, even if it has since been closed or rerun.
# Walk the selected links so a whole legacy chain gets its counts in the first pass.
_BACKFILL_RERUNS_SQL = f"""
    WITH RECURSIVE waiting AS (
        SELECT w.id, w.tenant_id, w.item_key, w.source_ref, w.closed_at, w.rerun_run_id,
               w.rerun_count, r.status AS outcome
        FROM {TABLE_FAILURES} w
        JOIN runs r ON r.run_id = w.rerun_run_id AND r.tenant_id = w.tenant_id
        WHERE w.status = %s AND r.status = ANY(%s)
    ), first_failures AS (
        SELECT w.id AS waiting_id, successor.id AS successor_id, successor.rerun_of_id,
               successor.match_depth
        FROM waiting w
        CROSS JOIN LATERAL (
            SELECT candidate.id, candidate.rerun_of_id, ancestor.match_depth
            FROM {TABLE_FAILURES} candidate
            JOIN LATERAL ({RERUN_ANCESTORS_SQL}) ancestor ON ancestor.run_id = w.rerun_run_id
            WHERE candidate.tenant_id = w.tenant_id AND candidate.item_key = w.item_key
              AND candidate.source_ref = w.source_ref AND candidate.created_at > w.closed_at
              AND candidate.id <> w.id
            ORDER BY candidate.created_at, candidate.id
            LIMIT 1
        ) successor
    ), edges AS (
        -- Rank even already-linked successors, so a second pass leaves losing waiters alone.
        SELECT waiting_id, successor_id FROM (
            SELECT f.*, row_number() OVER (
                PARTITION BY successor_id ORDER BY {RERUN_MATCH_ORDER_SQL}
            ) AS rank
            FROM first_failures f
        ) f
        WHERE rank = 1 AND rerun_of_id IS NULL
    ), links (waiting_id, successor_id, rerun_count) AS (
        SELECT e.waiting_id, e.successor_id, w.rerun_count + 1
        FROM edges e JOIN waiting w ON w.id = e.waiting_id
        WHERE NOT EXISTS (SELECT 1 FROM edges parent WHERE parent.successor_id = e.waiting_id)
        UNION ALL
        SELECT e.waiting_id, e.successor_id, l.rerun_count + 1
        FROM links l JOIN edges e ON e.waiting_id = l.successor_id
    ), closed_rows AS (
        SELECT waiting_id AS id, FALSE AS passed FROM links
        UNION ALL
        SELECT w.id, w.outcome = ANY(%s) FROM waiting w
        WHERE NOT EXISTS (SELECT 1 FROM first_failures f WHERE f.waiting_id = w.id)
    ), closing AS (
        SELECT c.id, reason.status, reason.note
        FROM closed_rows c
        JOIN (VALUES (FALSE, %s::text, %s::text), (TRUE, %s::text, %s::text))
            AS reason(passed, status, note) USING (passed)
    )
    UPDATE {TABLE_FAILURES} f
    SET status = COALESCE(c.status, f.status),
        close_note = COALESCE(c.note, f.close_note),
        rerun_of_id = COALESCE(l.waiting_id, f.rerun_of_id),
        rerun_count = COALESCE(l.rerun_count, f.rerun_count)
    FROM closing c FULL JOIN links l ON l.successor_id = c.id
    WHERE f.id = COALESCE(c.id, l.successor_id)
"""


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_BLOCKS} (
            id          BIGSERIAL PRIMARY KEY,
            tenant_id   TEXT NOT NULL,
            item_key    TEXT NOT NULL,
            source_ref  TEXT NOT NULL,
            approval_id TEXT NOT NULL REFERENCES approvals(approval_id),
            run_id      TEXT REFERENCES runs(run_id),
            root_run_id TEXT REFERENCES runs(run_id),
            decided_by  TEXT,
            reason      TEXT,
            status      TEXT NOT NULL DEFAULT 'active' {_chk(TABLE_BLOCKS, 'status')},
            blocked_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            released_by TEXT,
            released_at TIMESTAMPTZ,
            release_note TEXT
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_ticket_scan_blocks_active ON "
        f"{TABLE_BLOCKS} (tenant_id, item_key) WHERE status = 'active'",
        f"CREATE INDEX IF NOT EXISTS idx_ticket_scan_blocks_approval ON "
        f"{TABLE_BLOCKS} (approval_id)",
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_FAILURES} (
            id            BIGSERIAL PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            item_key      TEXT NOT NULL,
            source_ref    TEXT NOT NULL,
            root_run_id   TEXT REFERENCES runs(run_id),
            run_id        TEXT NOT NULL REFERENCES runs(run_id),
            workflow_id   TEXT NOT NULL REFERENCES workflows(id),
            domain        TEXT NOT NULL DEFAULT '',
            run_status    TEXT NOT NULL,
            summary_code  TEXT NOT NULL,
            summary_step  TEXT,
            summary_tool  TEXT,
            faults        JSONB NOT NULL DEFAULT '[]',
            monitor_email TEXT,
            monitor_name  TEXT,
            hint_code     TEXT {_chk(TABLE_FAILURES, 'hint_code')},
            hint_system   TEXT,
            hint_person   TEXT,
            status        TEXT NOT NULL DEFAULT 'open' {_chk(TABLE_FAILURES, 'status')},
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            closed_at     TIMESTAMPTZ,
            closed_by     TEXT,
            close_note    TEXT,
            rerun_run_id  TEXT REFERENCES runs(run_id)
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_auto_run_failures_open ON "
        f"{TABLE_FAILURES} (tenant_id, item_key, source_ref) WHERE status = 'open'",
        f"CREATE INDEX IF NOT EXISTS idx_auto_run_failures_tenant_status ON "
        f"{TABLE_FAILURES} (tenant_id, status, created_at DESC)",
        # GitLab #2489 (spec ams-needs-review-queue D-2): a system fault, or a stop the pack
        # declared as "the AI was not sure" (``degrade_when_skipped`` ``review``).
        f"ALTER TABLE {TABLE_FAILURES} ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL "
        f"DEFAULT 'system' {_chk(TABLE_FAILURES, 'kind')}",
        f"ALTER TABLE {TABLE_FAILURES} ADD COLUMN IF NOT EXISTS rerun_of_id BIGINT "
        f"REFERENCES {TABLE_FAILURES}(id)",
        f"ALTER TABLE {TABLE_FAILURES} ADD COLUMN IF NOT EXISTS rerun_count INTEGER "
        "NOT NULL DEFAULT 0",
        # The ledger side of R-3: the hub's error CODE and "this read was declared degrade".
        "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS error_code TEXT",
        "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS degraded "
        "BOOLEAN NOT NULL DEFAULT FALSE",
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_HELD} (
            id                BIGSERIAL PRIMARY KEY,
            tenant_id         TEXT NOT NULL,
            run_id            TEXT NOT NULL REFERENCES runs(run_id),
            step_id           TEXT NOT NULL,
            kind              TEXT NOT NULL {_chk(TABLE_HELD, 'kind')},
            server_key        TEXT,
            tool_name         TEXT,
            target_workflow   TEXT,
            payload_redacted  JSONB NOT NULL DEFAULT '{{}}',
            payload_truncated BOOLEAN NOT NULL DEFAULT FALSE,
            held_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_run_held_writes_step ON "
        f"{TABLE_HELD} (tenant_id, run_id, step_id, kind)",
        *tenant_rls_statements(TABLE_BLOCKS),
        *tenant_rls_statements(TABLE_FAILURES),
        *tenant_rls_statements(TABLE_HELD),
    )


def apply_postgres(conn) -> None:
    """Apply the schema and close legacy waiting rows with a known rerun outcome."""
    from ..store import _RUN_TERMINAL_STATUSES

    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
        cur.execute(
            _BACKFILL_RERUNS_SQL,
            ("rerun_requested", list(_RUN_TERMINAL_STATUSES), RERUN_ANCESTOR_LIMIT,
             ["succeeded", "degraded"], "superseded", RERUN_STILL_FAILING_NOTE,
             "resolved_rerun", RESOLVED_NOTE),
        )
    conn.commit()
    logger.info("approvals_ticket_guard schema applied (%d statements)", len(sqls))


__all__ = ["TABLE_BLOCKS", "TABLE_FAILURES", "TABLE_HELD", "apply_postgres", "statements"]
