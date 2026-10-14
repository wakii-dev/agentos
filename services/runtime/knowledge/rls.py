"""Per-request tenant scoping for the knowledge layer (Wave B1, R-03).

The authoritative tenant guarantee is the repository layer: every query filters
``kb_collection.tenant_id`` and the ingestor/retriever fail closed on a missing
tenant. As **defense-in-depth**, the migration also provisions Postgres RLS
policies keyed on the ``app.tenant`` GUC. :func:`set_tenant_scope` sets that GUC
**transaction-locally** (safe under connection pooling — it never leaks across
checkouts) right before a query runs.

On the SQLite test adapter ``set_config`` does not exist; the call raises and is
swallowed (the repo-layer ``WHERE tenant_id=%s`` still isolates tenants there).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def set_tenant_scope(conn: Any, tenant_id: str) -> None:
    """Best-effort: set the transaction-local ``app.tenant`` GUC for RLS.

    No-ops on backends without ``set_config`` (e.g. the SQLite test double).
    Never raises — RLS is additive defense-in-depth, not the primary guard.
    """
    if not tenant_id:
        return
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant', %s, true)", (tenant_id,))
    except Exception as exc:  # noqa: BLE001 - non-PG adapter / no set_config
        logger.debug("set_tenant_scope skipped (non-PG backend?): %s", exc)
