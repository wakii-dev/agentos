"""Migration: local-login ``users`` table (Phase 1 auth_local, plan task 1.3).

One row per portal account: email PK, scrypt ``password_hash`` (format
``scrypt$<n>$<r>$<p>$<salt_hex>$<hash_hex>``), display name, and a coarse
``role`` (``admin`` | ``member``). The first user ever inserted is promoted to
``admin`` by the seed CLI — the schema itself carries no such rule.

Idempotent (``CREATE TABLE IF NOT EXISTS``) and wired into ``migrations/__init__.apply``
like the other per-feature migrations. Safe to re-run.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS users (
        email         TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        display_name  TEXT NOT NULL DEFAULT '',
        role          TEXT NOT NULL DEFAULT 'member'
                      CHECK (role IN ('admin', 'member')),
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
]


def apply_postgres(conn) -> None:
    """Apply the users DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
