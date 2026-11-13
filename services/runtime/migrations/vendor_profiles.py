"""Migration: vendor profiles of the external MCP gateway (spec mcp-external-gateway T-4).

``vendor_profiles`` + append-only ``vendor_profile_versions`` (platform-level, no RLS).
The DDL TEXT lives in ``services/runtime/tools/vendor_profiles_ddl.py`` (one schema path
for the migration and the tests, like ``mcp_endpoints`` ↔ ``mcp_endpoints_ddl``). The zone
columns on ``mcp_servers`` / ``mcp_endpoints`` and the vendor columns on
``mcp_credentials`` ride on their own tables' migrations (``mcp_hub``, ``mcp_endpoints``,
``mcp_credentials``). Idempotent; no FK to other tables, so any position after those.
"""
from __future__ import annotations

import logging

from ..tools.vendor_profiles_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the vendor-profile schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("vendor profile schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
