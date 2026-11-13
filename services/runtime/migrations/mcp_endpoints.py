"""Migration: MCP endpoint registry per FRT environment (ci/uat/prod, B 2026-10-25).

The DDL TEXT lives in ``services/runtime/tools/mcp_endpoints_ddl.py`` (one schema path
for the migration and the tests). Idempotent; no FK (platform-level, keyed by
``server_key`` which is per-tenant in ``mcp_servers``), so its position only needs to
be after ``mcp_hub`` for readability.
"""
from __future__ import annotations

import logging

from ..tools.mcp_endpoints_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the endpoint-registry schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("mcp endpoint registry schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
