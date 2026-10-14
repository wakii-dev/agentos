"""Shared write primitives for domain.* persistence activities (DRY — spec DT-1).

Before this module ``db_insert.py`` and ``db_bulk_insert.py`` copy-pasted an identical
``_safe_ident`` + ``_validate_schema_conn`` scaffold (and the ``dataset_persist`` /
``dataset_register`` activities would have been a third copy). This module owns those
shared primitives plus the ``domain_writer`` DB-role sandbox helper.

Contract (identical to the inlined versions it replaces):
  * ``safe_ident(name)`` — validate a SQL identifier (table/column) against
    ``^[a-z][a-z0-9_]*$``; raise ``ValueError`` on anything else (injection guard).
  * ``validate_schema_conn(conn, store, table, columns)`` — on the SAME connection as
    the write (closes the TOCTOU window), assert the table lives in ``domain.*`` and
    every requested column exists; return the full known-column set so the caller can
    auto-inject reserved fields.
  * ``resolve_tenant_id(ctx)`` / ``resolve_run_id(ctx)`` — the reserved-field values
    auto-injected from execution context (never supplied by the workflow author).
  * ``use_domain_writer_role(conn)`` — a fail-closed ``SET LOCAL ROLE domain_writer``:
    scopes the CURRENT transaction to the restricted role (INSERT/UPDATE/SELECT on
    ``domain.*`` only) so even an app-layer bug cannot write platform tables. Missing
    membership or a failed role switch raises
    ``DomainWriterRoleError``; writes never continue with the ambient application role.
    The authoritative role switch is savepoint-guarded so a PostgreSQL error does not
    leave a reusable/shared transaction poisoned.
"""
from __future__ import annotations

import re

_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
DOMAIN_SCHEMA = "domain"
_DOMAIN_WRITER_ROLE = "domain_writer"
_ROLE_SWITCH_SAVEPOINT = "domain_writer_role_switch"


class DomainWriterRoleError(RuntimeError):
    """The least-privilege writer role could not be activated."""


def safe_ident(name: str) -> str:
    """Validate a SQL identifier (table/column name) — rejects injection patterns."""
    if not _IDENT_RE.fullmatch(name):
        raise ValueError(f"Invalid SQL identifier: {name!r} — must match ^[a-z][a-z0-9_]*$")
    return name


def validate_schema_conn(conn, store, table: str, columns: list[str]) -> set[str]:
    """Schema check on the SAME connection as the write (closes TOCTOU window).

    Returns the full set of known column names so the caller can auto-inject reserved
    fields. Raises ``ValueError`` if the table is not in ``domain.*`` or a requested
    column is absent."""
    rows = store._fetchall(
        conn,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s",
        (DOMAIN_SCHEMA, table),
    )
    known = {r["column_name"] for r in rows}
    if not known:
        raise ValueError(
            f"Table {DOMAIN_SCHEMA}.{table!r} not found. "
            f"Domain output tables must live in the '{DOMAIN_SCHEMA}' schema — "
            f"platform tables (runs, approvals, etc.) are not valid write targets."
        )
    missing = [col for col in columns if col not in known]
    if missing:
        raise ValueError(f"Columns not in {DOMAIN_SCHEMA}.{table}: {missing}")
    return known


def resolve_tenant_id(ctx: dict) -> str:
    """The tenant the row is scoped to — from the JWT ``chain`` claim via vars.

    Absent for non-API callers (tests, scheduled runs) → 'default' placeholder. Callers
    that MUST NOT write 'default' (e.g. dataset_persist, which resolves tenant from the
    catalog) validate separately."""
    return ctx.get("vars", {}).get("chain") or "default"


def resolve_run_id(ctx: dict) -> str | None:
    """The workflow run id — links each row to public.runs for audit drill-down."""
    return ctx.get("run_id")


def _restore_role_switch_savepoint(conn, store) -> None:
    """Restore a transaction after a role-switch error, or fail loudly."""
    try:
        store._exec(conn, f"ROLLBACK TO SAVEPOINT {_ROLE_SWITCH_SAVEPOINT}")
        store._exec(conn, f"RELEASE SAVEPOINT {_ROLE_SWITCH_SAVEPOINT}")
    except Exception as exc:  # noqa: BLE001 — convert driver errors at this boundary
        raise DomainWriterRoleError(
            "domain_writer role activation failed and its savepoint could not be "
            "restored; refusing domain write"
        ) from exc


def use_domain_writer_role(conn, store) -> bool:
    """Activate ``domain_writer`` or fail before any domain write can run.

    ``True`` is retained as the success return for existing callers that reset the role
    after their domain statements. Every unsuccessful path raises
    :class:`DomainWriterRoleError`; there is deliberately no ambient-role fallback.
    """
    try:
        store._exec(conn, f"SAVEPOINT {_ROLE_SWITCH_SAVEPOINT}")
    except Exception as exc:  # noqa: BLE001 — convert driver errors at this boundary
        raise DomainWriterRoleError(
            "unable to create domain_writer activation savepoint; refusing domain write"
        ) from exc

    try:
        store._exec(conn, f"SET LOCAL ROLE {_DOMAIN_WRITER_ROLE}")
    except Exception as exc:  # noqa: BLE001 — restore tx, then expose typed failure
        _restore_role_switch_savepoint(conn, store)
        raise DomainWriterRoleError(
            "unable to activate domain_writer role; refusing domain write"
        ) from exc

    try:
        store._exec(conn, f"RELEASE SAVEPOINT {_ROLE_SWITCH_SAVEPOINT}")
    except Exception as exc:  # noqa: BLE001 — role state is uncertain; fail closed
        raise DomainWriterRoleError(
            "domain_writer role activated but its savepoint could not be released; "
            "refusing domain write"
        ) from exc
    return True
