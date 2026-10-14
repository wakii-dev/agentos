"""approvals quorum + escalation columns (governance-policy enforcement).

The governance thresholds (``auto_approve_below`` / ``escalation_threshold`` /
``max_approvers``) become effective in the approval engine. To make an approval
quorum-aware and the SINGLE source of terminal truth, the ``approvals`` table
gains three columns:

  * ``required_approvers INT NOT NULL DEFAULT 1`` — N distinct approvers needed
    for the request to reach the terminal ``approved`` state. Default 1 keeps
    every existing/legacy approval single-approver (back-compat).
  * ``escalated BOOLEAN NOT NULL DEFAULT FALSE`` — surfaced to the approver (UI
    badge) when the amount met the escalation threshold.
  * ``amount NUMERIC`` — the resolved ``amount_expr`` value at create time
    (nullable: a step may not declare one, or it may resolve to None).
  * ``signatures_json JSONB NOT NULL DEFAULT '[]'`` — append-only list of
    ``{approver, decision, at, comment}`` recording every distinct decision so
    quorum can be computed and double-counting prevented.

Idempotent (``ADD COLUMN IF NOT EXISTS`` guarded). Booleans bound as real
BOOLEAN (recall the enabled-boolean bug: psycopg does not implicitly cast int↔
bool — callers MUST pass Python ``bool``). ``amount`` is NUMERIC so it round-
trips as a number, not text.
"""
from __future__ import annotations

POSTGRES_APPROVALS_QUORUM = [
    """
    DO $$ BEGIN
        ALTER TABLE approvals
            ADD COLUMN IF NOT EXISTS required_approvers INT NOT NULL DEFAULT 1;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE approvals
            ADD COLUMN IF NOT EXISTS escalated BOOLEAN NOT NULL DEFAULT FALSE;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS amount NUMERIC;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        ALTER TABLE approvals
            ADD COLUMN IF NOT EXISTS signatures_json JSONB NOT NULL DEFAULT '[]'::jsonb;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Apply approvals quorum/escalation columns to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_APPROVALS_QUORUM:
            cur.execute(ddl)
    conn.commit()
