"""Converge never-edited RBAC seed rows onto the implicit baseline role (spec
docs/specs/v3-identity-access-layer.html R-1, design D-1/D-2).

``rbac_permissions._seed`` inserts ``ON CONFLICT DO NOTHING``, so a database seeded
BEFORE ``tenant.member`` existed (CI, any upgraded env) keeps the old snapshot rows
for the baseline permissions, and the resolver prefers the row over the code
default. The result is that the baseline silently never reaches an existing
cluster. Same generic gap as ``_kb_rbac_converge`` (R-20), and the same shape:

* WHICH permissions: read from code. These are the permissions whose code default
  names an implicit role (``auth.IMPLICIT_ROLES``). There is no hand-copied list.
* WHICH rows: only never-edited ones (``updated_by = 'seed'``, the same provenance
  test the KB converge uses). An admin edit wins and is left alone, so a deliberate
  revocation on ``/admin/rbac`` can never be undone by a deploy.
* WHAT changes: ADDITIVE only. The implicit roles the code default grants are
  appended; nothing is removed or reordered.
* AUDIT: the prior row is appended to ``rbac_permissions_history`` with
  ``rbac_permissions_store.set``'s version arithmetic. Idempotent: a converged row
  already holds the roles, so a re-run finds nothing to do.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.migrations.rbac_implicit_converge")


def _baseline_targets() -> dict[str, list[str]]:
    """``permission_key → implicit roles its code default grants`` (from code)."""
    from services.api.auth import IMPLICIT_ROLES
    from services.api.permissions import PERMISSIONS

    out: dict[str, list[str]] = {}
    for key, perm in PERMISSIONS.items():
        implicit = [r for r in perm.default_roles if r in IMPLICIT_ROLES]
        if implicit:
            out[key] = implicit
    return out


def _stale_rows(conn: Any) -> list[dict]:
    """Never-edited baseline rows missing an implicit role their default grants."""
    from psycopg.rows import dict_row

    targets = _baseline_targets()
    if not targets:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT permission_key, roles, label, updated_by FROM rbac_permissions "
            "WHERE updated_by = 'seed' AND permission_key = ANY(%s) "
            "ORDER BY permission_key", (sorted(targets),))
        rows = [dict(r) for r in cur.fetchall()]
    stale: list[dict] = []
    for row in rows:
        current = [str(r) for r in row["roles"]] if isinstance(row["roles"], list) else []
        missing = [r for r in targets[str(row["permission_key"])] if r not in current]
        if missing:
            stale.append({**row, "roles": current, "target": current + missing})
    return stale


def converge_implicit_roles(conn: Any) -> int:
    """Add the code-default implicit roles to never-edited seed rows. Returns the
    number of rows changed (0 on a re-run)."""
    from psycopg.types.json import Json

    changed = 0
    for row in _stale_rows(conn):
        key = str(row["permission_key"])
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO rbac_permissions_history "
                "(permission_key, roles, label, version, updated_by) SELECT %s, %s, "
                "%s, count(*) + 1, %s FROM rbac_permissions_history "
                "WHERE permission_key = %s",
                (key, Json(row["roles"]), row["label"], str(row["updated_by"]), key))
            cur.execute(
                "UPDATE rbac_permissions SET roles = %s, updated_by = 'seed', "
                "updated_at = NOW() WHERE permission_key = %s AND updated_by = 'seed'",
                (Json(row["target"]), key))
            changed += int(cur.rowcount or 0)
    conn.commit()
    return changed


def apply_postgres(conn: Any) -> None:
    """Migration entry point (after ``rbac_permissions`` DDL + seed). Idempotent."""
    changed = converge_implicit_roles(conn)
    if changed:
        logger.info("rbac_implicit_converge: added implicit baseline role(s) to %d "
                    "never-edited permission row(s)", changed)


__all__ = ["apply_postgres", "converge_implicit_roles"]
