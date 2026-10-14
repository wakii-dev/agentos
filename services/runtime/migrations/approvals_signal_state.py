"""approvals signal-delivery state — durable recovery for a swallowed approve
signal (MR-L / P1-7).

Root cause: ``app._deliver_approval_signal`` commits the TERMINAL approval row
first, then tries to deliver the ``approve`` signal to the run's durable
workflow. If that signal call RAISES (the Temporal client is present but the
``signal`` RPC fails transiently — a frontend blip, a lost handle), the old code
only logged a warning and returned 200. The DB row is terminal but the workflow
never received the signal, so the run stays ``awaiting_approval`` FOREVER with no
recovery path.

This migration records the signal-delivery state ON the approval row so a
background reconciler can find-and-retry the undelivered signals:

  * ``signal_delivered_at`` — set when the ``approve`` signal is confirmed
    delivered to the workflow (NULL until then).
  * ``signal_pending``      — TRUE when a terminal decision's signal delivery
    FAILED and is queued for retry; FALSE once delivered (or never attempted).

A PARTIAL index ``WHERE signal_pending`` keeps the reconciler's scan cheap — it
only visits the (normally empty) set of rows whose signal is outstanding, not the
whole approvals table.

Additive ``ADD COLUMN IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS`` — idempotent
and never breaks boot on a live/dirty DB. Bound as a real BOOLEAN (the recurring
int-into-Postgres-BOOLEAN gap): callers must bind Python ``True``/``False``, not
``1``/``0``.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # 1. signal_delivered_at — the timestamp the approve signal reached the
    #    workflow (NULL until confirmed). Nullable for back-compat: legacy rows
    #    are NULL (never tracked), which is fine — only signal_pending drives the
    #    reconciler.
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS signal_delivered_at TIMESTAMPTZ;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    # 2. signal_pending — TRUE iff a terminal decision's signal delivery failed and
    #    is queued for retry. NOT NULL DEFAULT FALSE so existing rows are
    #    not-pending (the reconciler ignores them) without a backfill.
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS signal_pending BOOLEAN NOT NULL DEFAULT FALSE;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    # 3. Partial index over the outstanding-signal set so the reconciler's
    #    SELECT … WHERE signal_pending scan touches only the (normally empty)
    #    queued rows, not the whole table.
    "CREATE INDEX IF NOT EXISTS idx_approvals_signal_pending "
    "ON approvals(approval_id) WHERE signal_pending",
]


def apply_postgres(conn) -> None:
    """Add ``signal_delivered_at`` + ``signal_pending`` to ``approvals`` plus the
    partial ``WHERE signal_pending`` index so a background reconciler can find and
    re-deliver an approve signal whose delivery failed (MR-L / P1-7). Idempotent;
    never breaks boot on a dirty DB."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
