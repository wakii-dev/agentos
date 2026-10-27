"""Shared helper of the KB FAQ test files (spec kb-doc-faq-lifecycle D-12 / R-17)."""
from __future__ import annotations

from services.api._kb_db import kb_connection


def rv(faq_id) -> int:
    """The version the screen showed — required on every FAQ write; 1 when the FAQ does
    not exist, so a 404 test still reaches the lookup."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT row_version FROM kb_faq WHERE id = %s", (int(faq_id),))
        row = cur.fetchone()
    return int(row["row_version"]) if row else 1
