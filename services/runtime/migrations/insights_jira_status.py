"""``insights_jira_status`` — the Jira status of a ticket, as the background refresh last read it
(spec insights-ticket-dashboard §Design 10, #3387).

One row per ``(tenant_id, item_key)``. The dashboard and its Excel read THIS table instead of
asking Jira when a screen opens; ``insights_jira_store`` is its one reader and writer.

* ``status`` — the text Jira returned at the last GOOD read; kept when a later read fails.
* ``error`` — why the LAST read failed (a bounded reason), ``NULL`` after a good read.
* ``read_at`` — when ``status`` was read (a failed read leaves it as it was).

Idempotent (``IF NOT EXISTS``); standalone tenant table, no FK (declarative RLS, ``_tenant_rls``).
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

TABLE = "insights_jira_status"

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        tenant_id TEXT NOT NULL,
        item_key  TEXT NOT NULL,
        status    TEXT,
        error     TEXT,
        read_at   TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (tenant_id, item_key)
    )
    """,
    *tenant_rls_statements(TABLE),
)


def apply_postgres(conn) -> None:
    """Apply the table and its tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "TABLE", "apply_postgres"]
