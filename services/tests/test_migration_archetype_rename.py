"""Postgres integration test: kind→archetype rename must apply even when the
``agents`` table is NOT in ``current_schema()``.

Live CI root cause: on a managed Postgres whose role has its own schema first in
``search_path``, ``current_schema()`` is that role schema while ``agents`` lives in
``public``. The old guard keyed on ``current_schema()`` then found no match and
SILENTLY SKIPPED the rename — leaving the legacy ``kind`` column and crashing every
``archetype`` query (``psycopg.errors.UndefinedColumn: column "archetype" does not
exist``). The fix resolves the table wherever it is visible via ``search_path``.

Gated on ``AGENTOPS_TEST_PG_URL`` like the other pg-integration tests; skipped otherwise.
"""
from __future__ import annotations

import os
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — archetype-rename pg integration test skipped",
)


def _split_dsn(dsn: str) -> tuple[str, str]:
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def throwaway_dsn():
    admin_dsn, base = _split_dsn(_PG_URL)
    dbname = f"agentops_test_rename_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()
    try:
        yield f"{base}/{dbname}"
    finally:
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


def _public_agents_cols(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='agents' "
            "AND column_name IN ('kind','archetype')")
        return {r[0] for r in cur.fetchall()}


def test_rename_applies_when_agents_not_in_current_schema(throwaway_dsn):
    """agents(kind) in public, current_schema()=otherschema → the rename must still
    find public.agents and rename kind→archetype (the CI UndefinedColumn fix)."""
    from services.runtime.migrations.agents_rename_kind_to_archetype import apply_postgres

    setup = psycopg.connect(throwaway_dsn, autocommit=True)
    with setup.cursor() as cur:
        cur.execute("CREATE SCHEMA otherschema")
        cur.execute("CREATE TABLE public.agents (agent_id text primary key, kind text)")
    setup.close()

    conn = psycopg.connect(throwaway_dsn, options="-c search_path=otherschema,public")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_schema()")
            assert cur.fetchone()[0] == "otherschema"  # not where agents lives
        assert _public_agents_cols(conn) == {"kind"}
        apply_postgres(conn)
        assert _public_agents_cols(conn) == {"archetype"}, \
            "rename must apply even when agents is not in current_schema()"
    finally:
        conn.close()


def test_rename_noop_when_already_archetype(throwaway_dsn):
    """Fresh / already-renamed DBs: idempotent no-op, no error."""
    from services.runtime.migrations.agents_rename_kind_to_archetype import apply_postgres

    setup = psycopg.connect(throwaway_dsn, autocommit=True)
    with setup.cursor() as cur:
        cur.execute("CREATE TABLE public.agents (agent_id text primary key, archetype text)")
    setup.close()

    conn = psycopg.connect(throwaway_dsn)
    try:
        apply_postgres(conn)
        assert _public_agents_cols(conn) == {"archetype"}
        apply_postgres(conn)  # re-run stays a no-op
        assert _public_agents_cols(conn) == {"archetype"}
    finally:
        conn.close()


def _index_exists(conn, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_indexes WHERE indexname = %s", (name,))
        return cur.fetchone() is not None


def test_apply_postgres_archetype_index_requires_rename_first(throwaway_dsn):
    """Reproduce + fix the live CI boot crash (``psycopg.errors.UndefinedColumn:
    column "archetype" does not exist``).

    Root cause: ``_apply_all`` ran ``apply_postgres`` — which loads phase4/postgres.sql,
    whose ``CREATE INDEX idx_agents_archetype ON agents(archetype)`` references the
    archetype column — BEFORE the kind→archetype rename. On a DB built by an older image
    (``agents.kind`` present, no ``archetype`` column/index) that index DDL raised
    UndefinedColumn and crashed boot, which pre-empted the (dead-last) rename, so the DB
    stayed stuck on ``kind`` and every redeploy crash-looped at the same line.

    Exercises ``apply_postgres`` directly (the self-contained phase4 SQL that actually
    crashed) on the exact legacy shape an old image leaves — WITHOUT then WITH the rename
    — proving the order ``_apply_all`` now enforces is the fix.
    """
    from services.runtime.migrations import apply_postgres
    from services.runtime.migrations.agents_rename_kind_to_archetype import (
        apply_postgres as rename_pg,
    )

    # Build the full phase4 schema fresh (agents.archetype + idx_agents_archetype),
    # then degrade agents to the legacy `kind` shape an older image leaves behind.
    conn = psycopg.connect(throwaway_dsn)
    try:
        apply_postgres(conn)
        assert _public_agents_cols(conn) == {"archetype"}
        assert _index_exists(conn, "idx_agents_archetype")
        with conn.cursor() as cur:
            cur.execute("DROP INDEX IF EXISTS idx_agents_archetype")
            cur.execute("ALTER TABLE agents RENAME COLUMN archetype TO kind")
        conn.commit()
        assert _public_agents_cols(conn) == {"kind"}
    finally:
        conn.close()

    # WITHOUT the rename first → apply_postgres UndefinedColumn-crashes (the CI symptom).
    conn = psycopg.connect(throwaway_dsn)
    try:
        with pytest.raises(psycopg.errors.UndefinedColumn):
            apply_postgres(conn)
    finally:
        conn.close()  # poisoned transaction — discard

    # WITH the rename first (the order _apply_all now enforces) → heals cleanly.
    conn = psycopg.connect(throwaway_dsn)
    try:
        rename_pg(conn)
        apply_postgres(conn)
        assert _public_agents_cols(conn) == {"archetype"}, "rename then apply_postgres must heal"
        assert _index_exists(conn, "idx_agents_archetype"), "archetype index must be (re)built"
        with conn.cursor() as cur:
            cur.execute("SELECT archetype FROM agents LIMIT 1")  # must not UndefinedColumn
    finally:
        conn.close()


def test_apply_all_invokes_rename_before_apply_postgres():
    """Structural guard (no DB needed): the kind→archetype rename MUST be invoked
    before ``apply_postgres`` in ``_apply_all`` — phase4/postgres.sql indexes
    ``agents.archetype``, so the reverse order crash-loops boot on a legacy DB.
    Prevents an accidental re-reorder from silently reintroducing the CI crash."""
    import inspect

    from services.runtime import migrations

    src = inspect.getsource(migrations._apply_all)
    i_rename = src.find("_apply_agents_rename_kind_to_archetype_postgres(conn)")
    i_apply = src.find("apply_postgres(conn)")
    assert i_rename != -1, "rename call missing from _apply_all"
    assert i_apply != -1, "apply_postgres call missing from _apply_all"
    assert i_rename < i_apply, (
        "agents.kind→archetype rename must be called BEFORE apply_postgres in _apply_all "
        "(phase4/postgres.sql references agents.archetype)"
    )
