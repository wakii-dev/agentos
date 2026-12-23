"""Domain reader/writer roles — DB-level isolation for domain activities.

Creates a restricted ``domain_writer`` role with INSERT, UPDATE, SELECT and a
``domain_reader`` role with SELECT only on ``domain.*`` tables. This enforces
schema isolation at the database level, independent of app-layer checks.

The ``db_insert`` activity uses ``SET LOCAL ROLE domain_writer`` for the INSERT,
ensuring that even if a future bug in the schema validation is introduced, the
DB role cannot write to platform tables (public.*, etc.).

The platform API/worker connections retain their full permissions; only the
``db_insert`` transaction is scoped to the restricted role.

Idempotent: safe to re-run. The role creation uses ``IF NOT EXISTS``.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

POSTGRES_DDL = [
    # Create role if not exists — idempotent via DO block
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'domain_writer') THEN
            CREATE ROLE domain_writer NOLOGIN;
        END IF;
    END
    $$
    """,
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'domain_reader') THEN
            CREATE ROLE domain_reader NOLOGIN;
        END IF;
    END
    $$
    """,
    # The application login must be allowed to assume the sandbox roles.
    "GRANT domain_writer TO CURRENT_USER",
    "GRANT domain_reader TO CURRENT_USER",
    # Grant schema usage (needed to reference tables)
    "GRANT USAGE ON SCHEMA domain TO domain_writer",
    "GRANT USAGE ON SCHEMA domain TO domain_reader",
    # Grant INSERT, UPDATE, SELECT on all current domain.* tables
    "GRANT INSERT, UPDATE, SELECT ON ALL TABLES IN SCHEMA domain TO domain_writer",
    "GRANT SELECT ON ALL TABLES IN SCHEMA domain TO domain_reader",
    # Auto-grant on future tables created in domain schema
    "ALTER DEFAULT PRIVILEGES IN SCHEMA domain GRANT INSERT, UPDATE, SELECT ON TABLES TO domain_writer",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA domain GRANT SELECT ON TABLES TO domain_reader",
]


def apply_postgres(conn) -> None:
    """Create domain_writer and fail-closed domain_reader roles. Idempotent.

    Provisioning is FAIL-SOFT: on a managed / least-privilege Postgres whose app role lacks
    ``CREATEROLE`` (or GRANT) privilege, ``CREATE ROLE`` raises InsufficientPrivilege —
    we log a prominent warning and SKIP rather than crash every pod boot. Reads remain
    fail-closed at runtime when ``domain_reader`` cannot be assumed; writes retain their
    existing app-layer validation fallback. Operators may instead pre-provision both
    roles and grant membership to the application login."""
    import psycopg

    try:
        with conn.cursor() as cur:
            for ddl in POSTGRES_DDL:
                cur.execute(ddl)
        conn.commit()
    except psycopg.errors.InsufficientPrivilege as exc:
        conn.rollback()
        logger.warning(
            "domain reader/writer DB sandbox NOT provisioned — app DB role lacks privilege "
            "(%s). Skipping the DB-level isolation role; app-layer schema validation "
            "still applies. Grant CREATEROLE to the app role (or pre-create the "
            "domain_writer/domain_reader roles) to enable DB-level isolation.",
            str(exc).strip(),
        )
