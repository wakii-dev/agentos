"""db_insert activity — persist step output to a database table.

Writes one row per step execution to domain.* tables with:
  - Schema validation (columns must exist)
  - Auto-injection of tenant_id (row-level multi-tenant isolation)
  - Auto-injection of run_id (audit trail + future UI drill-down)

Protections:
  - SQL injection on identifiers: _safe_ident() regex on table+column names
  - SQL injection on values: parameterized ? placeholders
  - Platform table isolation: only domain.* schema writable; public.* unreachable
  - TOCTOU race: schema check + INSERT share one DB connection
"""
from __future__ import annotations

import re
import logging
from . import register

logger = logging.getLogger(__name__)
_UNRESOLVED_RE = re.compile(r"\$\{[^}]+\}")
_RESERVED_FIELDS = frozenset({"tenant_id", "run_id"})
_SCALAR_TYPES = (str, int, float, bool, type(None))
try:
    from decimal import Decimal
    _SCALAR_TYPES = _SCALAR_TYPES + (Decimal,)
except ImportError:
    pass

# DRY (spec DT-1): ``_safe_ident`` / ``_validate_schema_conn`` were a verbatim copy here
# and in db_bulk_insert. They now live in the shared ``_db_write`` module; behaviour is
# unchanged (same identifier regex, same domain.* isolation, same TOCTOU-closed check).
from ._db_write import (  # noqa: E402
    safe_ident as _safe_ident,
    validate_schema_conn as _validate_schema_conn,
    use_domain_writer_role,
    DOMAIN_SCHEMA as _DOMAIN_SCHEMA,
)


@register("db_insert")
async def db_insert(ctx: dict, *, _step_config: dict | None = None, **column_values) -> dict:
    """Persist step output to a database table with schema validation.

    Args (from step.config):
      - table: required, unquoted table name in domain schema (e.g. "reconciliation_results")

    Args (from step.inputs, auto-resolved):
      - column_name → value mappings (all ${refs} resolved before this runs)

    Returns: {table} — inserted row count (raises on duplicate key)
    """
    store = ctx["store"]

    if _step_config is None:
        _step_config = ctx.get("inputs", {}).get("_step_config") or {}

    table_raw = _step_config.get("table")
    if not table_raw:
        raise ValueError("db_insert: config must include 'table'")
    table = _safe_ident(table_raw)
    qualified = f"{_DOMAIN_SCHEMA}.{table}"

    # Strip caller-supplied reserved fields — auto-injected from execution context.
    # Must happen before _safe_ident so even malformed keys like "TENANT_ID" are caught.
    caller_reserved = {k for k in column_values if k in _RESERVED_FIELDS}
    if caller_reserved:
        logger.warning(
            "db_insert: stripping reserved fields from step inputs: %s — "
            "auto-injected from execution context, never supplied by workflow author.",
            sorted(caller_reserved),
        )
        column_values = {k: v for k, v in column_values.items() if k not in caller_reserved}

    # Detect unresolved ${ref} expressions and non-scalar values
    for k, v in column_values.items():
        if isinstance(v, str) and _UNRESOLVED_RE.search(v):
            raise ValueError(
                f"db_insert: column {k!r} contains unresolved reference {v!r}. "
                f"Check that the referenced step ran and produced output."
            )
        if v is not None and not isinstance(v, _SCALAR_TYPES):
            raise ValueError(
                f"db_insert: column {k!r} has non-scalar value of type {type(v).__name__!r}. "
                f"Only str, int, float, bool, Decimal are valid column values."
            )

    row = {_safe_ident(k): v for k, v in column_values.items() if v is not None}
    if not row:
        raise ValueError("db_insert: no column values resolved — check step inputs")

    # Schema check + auto-inject + INSERT all share ONE connection (closes TOCTOU window).
    with store._conn() as c:
        known_columns = _validate_schema_conn(c, store, table, list(row.keys()))

        # Auto-inject tenant_id — scopes row to the calling tenant.
        # chain comes from JWT via API layer into vars. Absent for non-API callers
        # (tests, scheduled runs) — use "default" placeholder.
        if "tenant_id" in known_columns and "tenant_id" not in row:
            tenant_id = ctx.get("vars", {}).get("chain") or "default"
            row["tenant_id"] = tenant_id
            if tenant_id == "default":
                logger.warning(
                    "db_insert: no 'chain' in vars (non-API run?) — using tenant_id='default'. "
                    "table=%s run_id=%s",
                    table, ctx.get("run_id"),
                )

        # Auto-inject run_id — links row to workflow run for future UI drill-down.
        if "run_id" in known_columns and "run_id" not in row:
            if ctx.get("run_id"):
                row["run_id"] = ctx["run_id"]

        # Build and execute INSERT
        cols = ", ".join(row.keys())
        placeholders = ", ".join(["?"] * len(row))
        values = tuple(row.values())
        sql = f"INSERT INTO {qualified} ({cols}) VALUES ({placeholders})"

        # DB-level isolation (defence-in-depth): scope the write to the restricted
        # domain_writer role so even a validation bug cannot reach platform tables.
        # Fail-closed — a missing/grant-drifted role aborts before the write.
        use_domain_writer_role(c, store)
        store._exec(c, sql, values)

    logger.info(
        "db_insert: schema=%s table=%s run_id=%s",
        _DOMAIN_SCHEMA, table, ctx.get("run_id"),
    )
    return {"table": table}
