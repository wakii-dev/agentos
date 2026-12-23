"""Migration: ``pack_sync_state`` — what each shipped pack last synced to in THIS database
(spec pack-sync-after-deploy T-2, R-1/R-4/R-8).

One row per pack id: the content fingerprint the environment last installed
(``workforce_seed.pack_sync.fingerprint``), the outcome and why. The boot pass skips a pack
whose stored fingerprint equals the shipped one AND whose status is ``synced``; every other
status is re-evaluated on the next pass. Written by ``pack_sync`` (boot) and by
``scripts/seed_worker_pack.py`` (manual path, R-8) through the same function.

Platform-wide (a pack carries its own tenant list), so no ``tenant_id`` and no RLS — the
same rule as the other platform registries. No delete: a row is overwritten by the next
outcome (rules §5.3 — nothing is removed). Idempotent (``IF NOT EXISTS``), no FK.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

TABLE = "pack_sync_state"
STATUSES = ("synced", "pending_publish", "waiting_library", "failed")


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    allowed = ", ".join(f"'{s}'" for s in STATUSES)
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            pack_id      TEXT PRIMARY KEY,
            fingerprint  TEXT NOT NULL,
            status       TEXT NOT NULL
                CONSTRAINT chk_pack_sync_state_status CHECK (status IN ({allowed})),
            detail       TEXT,
            actor        TEXT,
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
    )


def apply_postgres(conn) -> None:
    """Apply the pack-sync state schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("pack_sync_state schema applied (%d statements)", len(sqls))


__all__ = ["STATUSES", "TABLE", "apply_postgres", "statements"]
