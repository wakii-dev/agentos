"""Migration: single-use OAuth ``state`` rows of the vendor "Kết nối" flow (spec
mcp-external-gateway T-8). DDL text: ``services/runtime/tools/vendor_oauth_ddl.py``.
Idempotent; no FK, so any position (registered right after ``vendor_profiles``).
"""
from __future__ import annotations

import logging

from ..tools.vendor_oauth_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the vendor OAuth state schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("vendor oauth schema applied (%d statements)", len(sqls))


__all__ = ["apply_postgres"]
