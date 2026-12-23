"""Create the 'domain' Postgres schema for domain-specific output tables.

db_insert activities write to domain.* tables only — platform tables (public.runs,
public.approvals, etc.) are isolated and unreachable. This schema is created once
and is idempotent across all migrations.
"""
from __future__ import annotations

POSTGRES_DDL = [
    "CREATE SCHEMA IF NOT EXISTS domain",
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
