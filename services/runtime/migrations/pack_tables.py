"""Migration: ``pack_tables`` — named, versioned reference tables of worker packs
(digital-worker-factory S1c-data).

One row per (tenant, table name, version): the schema (columns) + the rows, installed
from a pack's ``tables[]`` by ``workforce_seed.pack_tables.install_tables`` and read
BY NAME when a step binds ``${table.<name>}`` (``skill_library.resolve_step``). The
pack file is only the seed source (rules §5.1): nothing reads it at run time.

Immutable per version (same name+version+different ``content_hash`` is refused by the
installer — bump the version); a name belongs to ONE pack per tenant. No hard delete
(rules §5.3): a retired table keeps its rows, ``status`` says so.

Idempotent (``IF NOT EXISTS`` only). ORDER-INDEPENDENT (no FK). RLS pair (TD-0437
semantics, ``_tenant_rls``).
"""
from __future__ import annotations

import logging

from ._tenant_rls import tenant_rls_statements

logger = logging.getLogger(__name__)

TABLE = "pack_tables"


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            tenant_id     TEXT NOT NULL,
            name          TEXT NOT NULL,
            version       TEXT NOT NULL,
            pack_id       TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            columns_json  JSONB NOT NULL,
            rows_json     JSONB NOT NULL,
            content_hash  TEXT NOT NULL,
            status        TEXT NOT NULL DEFAULT 'active'
                CONSTRAINT chk_pack_tables_status CHECK (status IN ('active', 'retired')),
            installed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (tenant_id, name, version)
        )
        """,
        f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS edit_roles_json "
        "JSONB NOT NULL DEFAULT '[]'::jsonb",
        # #3191 R-9: the PACK's rows of this version (A of the next three-way merge);
        # NULL = installed before the merge existed (A = B).
        f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS pack_rows_json JSONB",
        # #3213 AD-2: the one tenant that edits this table (NULL = every tenant edits its own)
        f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS owner_tenant TEXT",
        f"CREATE INDEX IF NOT EXISTS idx_pack_tables_pack ON {TABLE} (tenant_id, pack_id)",
        *tenant_rls_statements(TABLE),
    )


def apply_postgres(conn) -> None:
    """Apply the pack-tables schema. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("pack_tables schema applied (%d statements)", len(sqls))


__all__ = ["TABLE", "apply_postgres", "statements"]
