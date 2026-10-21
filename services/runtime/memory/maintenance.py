"""Worker-memory retention maintenance (Wave B2, R-06).

Deletes TTL-expired rows across the KV + typed memory tables so retention is
actually enforced (the policy is no longer a dead method). This is the
**scheduled** half of the policy: run it on a cron / Temporal scheduled
activity / k8s CronJob — the same operational pattern as
``services.runtime.metrics.rollup``::

    python -m services.runtime.memory.maintenance

Idempotent and tenant-agnostic: expiry is driven purely by ``expires_at < now``,
so a single DELETE per table sweeps every tenant. Per-worker LRU cap eviction is
enforced inline on write (see :class:`TypedMemoryStore._enforce_cap`); this
module handles the time-based sweep.
"""
from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone
from typing import Any

from services.runtime.memory import metrics as _m

logger = logging.getLogger("agentos.runtime.memory.maintenance")

# Tables carrying an ``expires_at`` TTL column. Procedural memory is curated and
# intentionally has no time expiry (bounded only by its per-worker cap).
_TTL_TABLES = ("worker_memory", "worker_episodic", "worker_semantic")

# Map table → the memory kind label used for eviction metrics.
_TABLE_KIND = {
    "worker_memory": "kv",
    "worker_episodic": "episodic",
    "worker_semantic": "semantic",
}


def expire_stale(conn: Any, *, now: datetime | None = None) -> dict[str, int]:
    """Delete expired rows from every TTL-bearing memory table.

    Returns ``{table: rows_deleted}``. ``conn`` is a psycopg-like connection
    (real PostgreSQL).
    """
    ts = now or datetime.now(timezone.utc)
    deleted: dict[str, int] = {}
    for table in _TTL_TABLES:
        with conn.cursor() as cur:
            cur.execute(
                f"DELETE FROM {table} WHERE expires_at IS NOT NULL AND expires_at < %s",  # noqa: S608 - table is a fixed internal literal, never user input
                (ts,),
            )
            count = cur.rowcount or 0
        deleted[table] = count
        _m.record_evictions(_TABLE_KIND.get(table, table), "ttl", count)
    conn.commit()
    return deleted


def main(argv: list[str] | None = None) -> int:
    """CLI / cron / scheduled-activity entrypoint for the TTL sweep."""
    parser = argparse.ArgumentParser(description="Expire stale worker memory")
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    from services.api.app import get_store
    from services.runtime.db_pool import pooled_connection

    store = get_store()
    # TD-0274: canonical pool path. expire_stale commits itself; the scoped
    # connection is returned to the pool (or closed on the direct fallback).
    with pooled_connection(store.dsn) as conn:
        result = expire_stale(conn)
    total = sum(result.values())
    logger.info("memory expire_stale done: %s (total=%d)", result, total)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
