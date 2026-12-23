"""Migration: ``capability_cards`` (spec capability-registry-orchestrator T-4b).

The DDL TEXT lives in ``services/runtime/capabilities/cards_ddl.py`` (one schema path
for the migration and the tests). Idempotent (``IF NOT EXISTS`` + guarded policy).
No FK to ``workflows``: a card also describes bare labels (``kb:default``, ``teach``…)
that have no source row.
"""
from __future__ import annotations

import logging

from ..capabilities.cards_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the capability-card schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("capability card schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
