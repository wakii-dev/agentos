"""Migration: ``runs.outcome`` + ``runs.outcome_detail`` (AD-S5-4, OQ-G3).

A run rejected at an approval is not an error: the engine ends it ``succeeded`` (the
process did what it must — it stopped where a person said no). ``status`` alone could
not say THAT, so the business outcome is a column of its own, written by the one run
status writer (``Store.set_run_status`` → ``runtime.run_outcome``):

* ``outcome`` — ``completed`` | ``rejected`` for a ``succeeded`` run, NULL otherwise;
* ``outcome_detail`` — for ``rejected``: which approval/step, who decided, the reason.

Idempotent (``ADD COLUMN IF NOT EXISTS`` + DROP/ADD of the named CHECK); after
``agentos_core`` (``runs``). Existing rows keep ``NULL`` (no backfill: a past run's
outcome is read from its approvals by the same rule if ever needed).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: The business outcome vocabulary (``runtime.run_outcome`` owns its meaning).
OUTCOMES = ("completed", "rejected")


def statements() -> tuple[str, ...]:
    values = ", ".join(f"'{o}'" for o in OUTCOMES)
    return (
        "ALTER TABLE runs ADD COLUMN IF NOT EXISTS outcome TEXT",
        "ALTER TABLE runs ADD COLUMN IF NOT EXISTS outcome_detail JSONB",
        "ALTER TABLE runs DROP CONSTRAINT IF EXISTS chk_runs_outcome",
        f"ALTER TABLE runs ADD CONSTRAINT chk_runs_outcome "
        f"CHECK (outcome IS NULL OR outcome IN ({values}))",
    )


def apply_postgres(conn) -> None:
    """Apply the columns. Idempotent."""
    with conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    conn.commit()
    logger.info("run_outcome schema applied")


__all__ = ["OUTCOMES", "apply_postgres", "statements"]
