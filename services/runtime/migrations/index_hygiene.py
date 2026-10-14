"""Index hygiene (Phase-3a schema hygiene).

Three idempotent, Postgres-only fixes to the index layout that the data-architecture
review surfaced:

  1. **Drop duplicate indexes on ``contributions``.** Two migrations each created a
     single-column ``(agent_id)`` index and a single-column ``(run_id)`` index under
     two different names:
       * ``phase4/postgres.sql`` → ``idx_contributions_agent_id`` / ``idx_contributions_run_id``
       * ``phase4b_tasks_extend.sql`` + ``__init__.POSTGRES_SCHEMA`` → ``idx_contributions_agent`` / ``idx_contributions_run``
     So every Postgres DB carries two byte-identical indexes per column — pure write
     amplification + bloat. We KEEP the non-``_id`` names (``idx_contributions_agent``
     / ``idx_contributions_run``) because ``audit_core_fk.py`` references
     ``idx_contributions_run`` by name, and DROP the ``_id`` duplicates — but ONLY
     after VERIFYING at runtime that the kept index and the duplicate are the same
     single-column index on the same column (defensive: if a future migration ever
     changed one into a composite, we must not drop the wrong one).

  2. **Add ``marketplace_revenue_ledger(tenant_id)`` index.** The revenue ledger has
     a ``tenant_id`` column but no index on it; per-tenant revenue rollups would seq-scan.

  3. **Add ``tenant_domains(domain_id)`` index.** ``tenant_domains`` indexes
     ``tenant_id`` but not ``domain_id``; the reverse lookup ("which tenants declared
     domain X") + the FK to ``domains(slug)`` benefit from the ``domain_id`` index.

All DDL is ``IF EXISTS`` / ``IF NOT EXISTS`` guarded — idempotent and safe on a dirty
or live DB; it never breaks boot. Postgres-only: the SQLite ``TestStore`` builds its
own schema and never runs these functions.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentops.runtime.migrations.index_hygiene")

# Duplicate-index pairs on ``contributions``: (keep, drop, expected_column).
# We keep the non-``_id`` name (referenced elsewhere) and drop the ``_id`` twin,
# but only after confirming both are single-column indexes on ``expected_column``.
_CONTRIB_DUP_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("idx_contributions_agent", "idx_contributions_agent_id", "agent_id"),
    ("idx_contributions_run", "idx_contributions_run_id", "run_id"),
)

# Columns of an index, in order, from pg_index/pg_attribute. Returns the list of
# column names the index is built on (empty if the index does not exist).
_INDEX_COLUMNS_SQL = """
    SELECT a.attname AS col
      FROM pg_class       i
      JOIN pg_index       ix ON ix.indexrelid = i.oid
      JOIN pg_class       t  ON t.oid = ix.indrelid
      JOIN pg_attribute   a  ON a.attrelid = t.oid AND a.attnum = ANY (ix.indkey)
     WHERE i.relname = %s
       AND t.relname = 'contributions'
     ORDER BY array_position(ix.indkey, a.attnum)
"""

_ADD_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_marketplace_revenue_ledger_tenant "
    "ON marketplace_revenue_ledger(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_tenant_domains_domain "
    "ON tenant_domains(domain_id)",
)


def _index_columns(cur, index_name: str) -> list[str]:
    """Return the ordered column list backing ``index_name`` on ``contributions``
    (empty list when the index is absent). Used to prove a duplicate is truly the
    same single-column index before dropping it."""
    cur.execute(_INDEX_COLUMNS_SQL, (index_name,))
    rows = cur.fetchall()
    cols: list[str] = []
    for row in rows:
        cols.append(row["col"] if hasattr(row, "keys") else row[0])
    return cols


def apply_postgres(conn) -> None:
    """Apply the index-hygiene changes. Idempotent + safe on a dirty/live DB."""
    with conn.cursor() as cur:
        # ── 1. Drop duplicate contributions indexes (verified equivalent) ──────
        for keep, drop, expected_col in _CONTRIB_DUP_PAIRS:
            dup_cols = _index_columns(cur, drop)
            if not dup_cols:
                # Duplicate already gone (or never existed on this DB) → nothing to do.
                continue
            keep_cols = _index_columns(cur, keep)
            # Only drop when BOTH are the same single-column index on expected_col.
            # If the shape diverged, keep both and warn — never drop the wrong index.
            if dup_cols == [expected_col] and keep_cols == [expected_col]:
                cur.execute(f"DROP INDEX IF EXISTS {drop}")
                logger.info("index_hygiene: dropped duplicate index %s (== %s on %s)",
                            drop, keep, expected_col)
            elif dup_cols == [expected_col] and not keep_cols:
                # The kept index is missing but the duplicate exists — rename the
                # duplicate to the canonical name instead of dropping (so the name
                # referenced by audit_core_fk.py survives). Identifiers come from the
                # static _CONTRIB_DUP_PAIRS (no user input), so the literal is safe.
                cur.execute(f"ALTER INDEX IF EXISTS {drop} RENAME TO {keep}")
                logger.info("index_hygiene: kept index %s missing; renamed duplicate "
                            "%s → %s (single-column on %s)", keep, drop, keep, expected_col)
            else:
                logger.warning(
                    "index_hygiene: NOT dropping %s — shape mismatch "
                    "(keep=%s cols=%s, drop cols=%s); leaving both to avoid removing "
                    "a non-equivalent index.", drop, keep, keep_cols, dup_cols,
                )

        # ── 2 + 3. Add the missing tenant_id / domain_id indexes (idempotent) ──
        for ddl in _ADD_INDEXES:
            cur.execute(ddl)

    conn.commit()
