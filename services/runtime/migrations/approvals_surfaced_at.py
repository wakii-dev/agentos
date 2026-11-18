"""approvals.surfaced_at — when a card was last put in front of the approvers (#2259, D-2).

``activities.handoff_single_card``: a hand of a ``single_card`` step whose pending card
still says the same thing is NOT minted again — the card is kept and pushed to the top of
the inbox. ``Store.list_approvals`` orders by ``COALESCE(surfaced_at, created_at) DESC``,
so the push is one column write and ``created_at`` (the audit fact) is never rewritten.
NULL = never pushed: the row sorts by ``created_at`` as before, so no backfill.

Additive ``ADD COLUMN IF NOT EXISTS`` — idempotent, never breaks boot on a live/dirty DB.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE approvals ADD COLUMN IF NOT EXISTS surfaced_at TIMESTAMPTZ;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    """Add ``approvals.surfaced_at`` (nullable, no default). Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()


__all__ = ["POSTGRES_DDL", "apply_postgres"]
