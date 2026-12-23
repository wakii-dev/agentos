"""Migration: RBAC permission→roles matrix (config-sot P4, §3D).

Moves the ~20 scattered per-endpoint role-group tuples
(``_READ_ROLES`` / ``_WRITE_ROLES`` / ``_ADMIN_ROLES`` / ``_BUILDER_ROLES`` /
``_MCP_ROLES`` / ``_INBOX_*`` / ``_SSE_*`` …) into a DB-backed matrix that a
``platform.admin`` may view / edit. Two tables (idempotent DDL + idempotent
seed):

  * ``rbac_permissions``         — ``permission_key`` PK, ``roles`` JSONB (the
                                   allowed role set), ``label``, ``updated_by``,
                                   ``updated_at``.
  * ``rbac_permissions_history`` — append-on-edit audit trail (prior row + new
                                   version), mirroring ``nist_profiles_history``.

SECURITY: role IDENTITIES stay in code (``auth.VALID_ROLES``); this table only
maps a permission → a SUBSET of those roles. The seed reproduces the in-code
default tuple EXACTLY (``services.api.permissions.PERMISSIONS``) so, with the
seed present, every endpoint gates the SAME roles as before (behaviour parity).
Governance reads are fail-SAFE: a missing row / DB error falls back to the in-code
default (never broader). ``roles`` is stored via psycopg ``Json`` (no enabled-
boolean type-mismatch class — it is a JSON array, never a Python bool).

Wired into ``migrations/__init__.apply`` via ``_apply_rbac_permissions_postgres``.
Mirrors the ``domains`` / ``tenants`` migration shape (one ``apply_postgres(conn)``).
"""
from __future__ import annotations


def _seed_rows() -> list[dict]:
    """Canonical seed: one row per permission, roles = its code-default tuple.

    Imported lazily from ``services.api.permissions`` so the migration module
    stays cheap to import and there is a SINGLE source of the default role sets
    (the same registry that backs ``require_permission`` + the fail-safe
    fallback)."""
    from services.api.auth.permissions import PERMISSIONS
    return [
        {"permission_key": p.key, "roles": list(p.default_roles), "label": p.label}
        for p in PERMISSIONS.values()
    ]


POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS rbac_permissions (
        permission_key TEXT PRIMARY KEY,
        roles          JSONB NOT NULL DEFAULT '[]',
        label          TEXT NOT NULL DEFAULT '',
        updated_by     TEXT NOT NULL DEFAULT 'seed',
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rbac_permissions_history (
        id             BIGSERIAL PRIMARY KEY,
        permission_key TEXT NOT NULL,
        roles          JSONB NOT NULL DEFAULT '[]',
        label          TEXT NOT NULL DEFAULT '',
        version        INTEGER NOT NULL DEFAULT 1,
        updated_by     TEXT NOT NULL DEFAULT '',
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_rbac_history_key "
    "ON rbac_permissions_history(permission_key, id DESC)",
]


def _seed(conn) -> None:
    """Idempotent seed from the in-code permission registry. ON CONFLICT DO
    NOTHING so a re-run (and an admin edit) is never clobbered."""
    from psycopg.types.json import Json
    with conn.cursor() as cur:
        for r in _seed_rows():
            cur.execute(
                "INSERT INTO rbac_permissions (permission_key, roles, label, updated_by) "
                "VALUES (%s, %s, %s, 'seed') "
                "ON CONFLICT (permission_key) DO NOTHING",
                (r["permission_key"], Json(r["roles"]), r["label"]),
            )
    conn.commit()


def apply_postgres(conn) -> None:
    """Apply the RBAC matrix DDL + seed. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
    _seed(conn)
