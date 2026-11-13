"""db_bulk_insert activity — persist multiple rows to a database table.

Like db_insert but accepts a list of row dicts and inserts all in one transaction.

Protections:
  - SQL injection on identifiers: _safe_ident() regex on table+column names
  - SQL injection on values: parameterized ? placeholders
  - Platform table isolation: only domain.* schema writable; public.* unreachable
  - TOCTOU race: schema check + INSERT share one DB connection
  - Idempotency: ON CONFLICT DO NOTHING for Temporal retries
  - Fail-loud, all-or-nothing (TD-0235): any row the database rejects aborts the
    whole batch (the transaction rolls back) with BulkInsertError naming the row
    INDEX, error class and SQLSTATE/constraint/column — never the row VALUES, which
    can carry PII. ``count`` is the number of rows actually written; rows skipped by
    ON CONFLICT DO NOTHING are reported as ``duplicates_skipped``, not as written.
"""
from __future__ import annotations

import logging
from . import register

logger = logging.getLogger(__name__)
_SCALAR_TYPES = (str, int, float, bool, type(None))
try:
    from decimal import Decimal
    _SCALAR_TYPES = _SCALAR_TYPES + (Decimal,)
except ImportError:
    pass

# DRY (spec DT-1): shared write primitives — was a verbatim copy here + in db_insert.
# Validation behaviour is unchanged; the shared role activation is fail-closed.
from ._db_write import (  # noqa: E402
    safe_ident as _safe_ident,
    use_domain_writer_role,
    DOMAIN_SCHEMA as _DOMAIN_SCHEMA,
)


class BulkInsertError(RuntimeError):
    """A row was rejected; the whole batch was rolled back (nothing written)."""


def _rejection_message(exc: Exception, index: int, total: int, table: str) -> str:
    """Describe a rejected row by position + schema metadata only (no row values).

    psycopg error text can echo the failing row (e.g. NOT NULL's "Failing row
    contains (...)"), so only the SQLSTATE and the constraint/column NAMES are kept."""
    diag = getattr(exc, "diag", None)
    parts = [type(exc).__name__]
    for label, attr in (("sqlstate", "sqlstate"), ("constraint", "constraint_name"),
                        ("column", "column_name")):
        val = getattr(diag, attr, None) if diag is not None else None
        if val:
            parts.append(f"{label}={val}")
    return (
        f"db_bulk_insert: row {index} of {total} rejected by {_DOMAIN_SCHEMA}.{table} "
        f"({', '.join(parts)}); no rows were written (batch rolled back)"
    )


@register("db_bulk_insert")
async def db_bulk_insert(ctx: dict, *, _step_config: dict | None = None, rows=None, **_) -> dict:
    """Persist multiple rows to a database table with automatic schema-based column filtering.

    Automatically inserts only columns that exist in the target table schema, ignoring
    extra columns in the row data. This allows any workflow output to be inserted without
    per-workflow column configuration.

    Args (from step.config):
      - table: required, unquoted table name in domain schema (e.g. "fx_reconciliation_results")

    Args (from step.inputs, auto-resolved):
      - rows: required, list of dicts — one element per row to insert

    Returns: {table, count, rows_attempted, duplicates_skipped, skipped_columns} —
    rows written, rows submitted, rows skipped by ON CONFLICT, ignored columns.
    Raises BulkInsertError (batch rolled back) when any row is rejected.
    """
    store = ctx["store"]

    if _step_config is None:
        _step_config = ctx.get("inputs", {}).get("_step_config") or {}

    table_raw = _step_config.get("table")
    if not table_raw:
        raise ValueError("db_bulk_insert: config must include 'table'")
    table = _safe_ident(table_raw)
    qualified = f"{_DOMAIN_SCHEMA}.{table}"

    if not rows:
        raise ValueError("db_bulk_insert: no rows to insert")
    if not isinstance(rows, list):
        raise ValueError(f"db_bulk_insert: rows must be a list, got {type(rows).__name__}")

    logger.info(
        "db_bulk_insert: attempting to insert %d rows into table=%s run_id=%s",
        len(rows), table, ctx.get("run_id"),
    )

    # Collect all column names from all rows
    all_columns = set()
    for i, row in enumerate(rows):
        if isinstance(row, dict):
            all_columns.update(row.keys())
        else:
            # Index + type only: the row itself may carry PII (TD-0235).
            raise ValueError(
                f"db_bulk_insert: row {i} is not a dict (got {type(row).__name__})"
            )

    # Auto-inject reserved fields (these are added to every row, not columns in the user input)
    reserved_injects = {"tenant_id", "run_id"}
    all_columns.update(reserved_injects)

    skipped_columns = set()

    # Schema check + auto-inject + INSERT all share ONE connection (closes TOCTOU window).
    with store._conn() as c:
        # Fetch known columns from target table schema
        rows_schema = store._fetchall(
            c,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (_DOMAIN_SCHEMA, table),
        )
        known_columns = {r["column_name"] for r in rows_schema}
        if not known_columns:
            raise ValueError(
                f"Table {_DOMAIN_SCHEMA}.{table!r} not found. "
                f"Domain output tables must live in the '{_DOMAIN_SCHEMA}' schema — "
                f"platform tables (runs, approvals, etc.) are not valid db_bulk_insert targets."
            )

        # Auto-filter to only columns that exist in the target table
        # (allows workflow output with extra working columns to be inserted without config)
        skipped_columns = all_columns - known_columns
        all_columns = all_columns & known_columns

        if skipped_columns:
            logger.info(
                "db_bulk_insert: ignoring columns not in target schema: %s (table=%s run_id=%s)",
                sorted(skipped_columns), table, ctx.get("run_id"),
            )

        # Prepare all rows by normalizing and injecting reserved fields
        prepared_rows = []
        for row in rows:
            prepared = {}
            for k, v in row.items():
                # Skip columns not in target schema or reserved injections
                if k not in all_columns and k not in reserved_injects:
                    continue
                if k not in reserved_injects:
                    if v is not None and not isinstance(v, _SCALAR_TYPES):
                        raise ValueError(
                            f"db_bulk_insert: column {k!r} has non-scalar value of type {type(v).__name__!r}. "
                            f"Only str, int, float, bool, Decimal are valid column values."
                        )
                    prepared[_safe_ident(k)] = v

            # Auto-inject tenant_id — scopes rows to the calling tenant.
            if "tenant_id" in known_columns and "tenant_id" not in prepared:
                tenant_id = ctx.get("vars", {}).get("chain") or "default"
                prepared["tenant_id"] = tenant_id

            # Auto-inject run_id — links rows to workflow run for future UI drill-down.
            if "run_id" in known_columns and "run_id" not in prepared:
                if ctx.get("run_id"):
                    prepared["run_id"] = ctx["run_id"]

            prepared_rows.append(prepared)

        # Build and execute INSERT for all rows
        if prepared_rows:
            # All rows must have the same columns (normalized by the schema)
            cols = list(prepared_rows[0].keys())
            cols_str = ", ".join(cols)
            placeholders = ", ".join(["?"] * len(cols))
            sql = f"INSERT INTO {qualified} ({cols_str}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"

            # DB-level isolation (defence-in-depth), fail-closed — see db_insert.
            use_domain_writer_role(c, store)
            inserted = 0
            total = len(prepared_rows)
            for index, prepared in enumerate(prepared_rows):
                values = tuple(prepared[col] for col in cols)
                try:
                    cur = store._exec(c, sql, values)
                except Exception as e:
                    # Fail loud, all-or-nothing (TD-0235). Raising lets _conn() roll the
                    # transaction back; `from None` keeps the driver message (which can
                    # echo row values) out of the chained traceback and Temporal failure.
                    logger.warning(
                        "db_bulk_insert: row %d of %d rejected (%s) — batch rolled back. "
                        "table=%s run_id=%s",
                        index, total, type(e).__name__, table, ctx.get("run_id"),
                    )
                    raise BulkInsertError(_rejection_message(e, index, total, table)) from None
                inserted += max(getattr(cur, "rowcount", 1) or 0, 0)

            duplicates = total - inserted
            logger.info(
                "db_bulk_insert: schema=%s table=%s rows_attempted=%d rows_inserted=%d "
                "duplicates_skipped=%d run_id=%s",
                _DOMAIN_SCHEMA, table, total, inserted, duplicates, ctx.get("run_id"),
            )
            return {
                "table": table, "count": inserted, "rows_attempted": total,
                "duplicates_skipped": duplicates, "skipped_columns": sorted(skipped_columns),
            }

    return {"table": table, "count": 0, "rows_attempted": 0, "duplicates_skipped": 0,
            "skipped_columns": sorted(skipped_columns)}
