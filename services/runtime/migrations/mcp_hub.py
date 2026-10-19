"""Migration: MCP tool hub (T-16) — ``mcp_servers`` / ``mcp_server_tools`` /
``tool_invocations`` / ``user_manager_override``.

The DDL TEXT is NOT here: it lives in ``services/runtime/tools/mcp_schema_ddl.py``,
the module the hub's tests and the seed CLI already execute — so the migration and
the tests apply the SAME statements (one schema path, no second copy to drift).

Idempotent: every statement is ``IF NOT EXISTS`` (verified by applying twice to a
blank database). ``mcp_server_tools`` carries an FK to
``mcp_servers(tenant_id, server_key)``, so both tables must land in one pass —
``statements()`` already returns them in dependency order.
"""
from __future__ import annotations

import logging

from ..tools.mcp_schema_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the MCP hub tables to PostgreSQL. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("mcp hub schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
