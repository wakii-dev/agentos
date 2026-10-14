"""Rename ``agents.kind`` → ``agents.archetype``.

The ``agents.kind`` column always HELD an archetype string (the ``AgentKind`` enum
was retired in task #29; ``kind`` == archetype == the config-schema key == the
taxonomy SoT). This finishes the taxonomy standardization (one concept = archetype)
by renaming the column to its true concept, so no ``kind`` naming survives for the
archetype on the agents vertical.

Idempotent + data-preserving: ``RENAME COLUMN`` keeps all rows. The DO-block only
renames when the legacy ``kind`` column still exists AND ``archetype`` does NOT, so
fresh DBs (whose ``CREATE TABLE agents`` now declares ``archetype`` directly) and
re-runs are no-ops. Mirrors the guarded style of ``agents_drop_type_id``.

ORDERING (critical): this MUST run BEFORE ``apply_postgres`` (phase4/postgres.sql),
which builds ``CREATE INDEX idx_agents_archetype ON agents(archetype)``. On a legacy
``kind``-only DB that index DDL raises ``UndefinedColumn`` and crashes boot, so if the
rename is ordered after it the rename never executes and the DB stays stuck on ``kind``
across every redeploy. ``_apply_all`` therefore invokes it right after POSTGRES_SCHEMA.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # Resolve the ``agents`` table in WHATEVER schema the app actually sees it (via
    # search_path), not ``current_schema()``. On a managed Postgres whose role has its
    # own schema first in search_path, current_schema() is that role schema while
    # ``agents`` lives in ``public`` — the old guard keyed on current_schema() then
    # found no match and SILENTLY SKIPPED the rename, leaving the legacy ``kind`` column
    # and crashing every ``archetype`` query (the live CI ``UndefinedColumn`` symptom).
    """
    DO $$
    DECLARE
        v_schema text;
    BEGIN
        SELECT n.nspname INTO v_schema
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relname = 'agents' AND c.relkind = 'r' AND pg_table_is_visible(c.oid)
        LIMIT 1;
        IF v_schema IS NOT NULL
           AND EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = v_schema AND table_name = 'agents' AND column_name = 'kind')
           AND NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = v_schema AND table_name = 'agents' AND column_name = 'archetype')
        THEN
            EXECUTE format('ALTER TABLE %I.agents RENAME COLUMN kind TO archetype', v_schema);
        END IF;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
