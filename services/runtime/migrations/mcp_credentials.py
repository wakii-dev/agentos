"""Migration: owner credentials bound per skill usage (spec mcp-enabler T-4/T-5).

``mcp_credentials`` + ``skill_credential_bindings`` (RLS, soft-delete), the owner-change
trigger on ``workers``, and the ledger columns ``tool_invocations.credential_id`` /
``skill_id`` + the widened ``identity_kind`` CHECK (``owner``).

The DDL TEXT lives in ``services/runtime/tools/mcp_credentials_ddl.py`` (one schema path
for the migration and the tests, like ``mcp_hub`` ↔ ``mcp_schema_ddl``). Idempotent;
ORDER-DEPENDENT: after ``agentos_core`` (workers/workflows), ``mcp_hub``
(tool_invocations/mcp_servers) and ``worker_service_grants`` (identity_kind).
"""
from __future__ import annotations

import logging

from ..tools.mcp_credentials_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the owner-credential schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("mcp owner-credential schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
