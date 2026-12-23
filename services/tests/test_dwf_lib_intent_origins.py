"""Registry T-1 / R-3 — ``intent_example.origin`` opens ``curated`` and ``card``.

``CREATE TABLE IF NOT EXISTS`` never widens an existing CHECK, so the migration
carries a catalog-guarded re-create. Pinned on a table that still has the OLD
constraint, applied twice (idempotent), through the registered migration.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.intent.schema_ddl import EXAMPLE_ORIGINS
from services.runtime.migrations.intent_gateway import apply_postgres

OLD_CHECK = "CHECK (origin IN ('seed','generated','confirmed'))"


def _constraint(conn) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                    "WHERE conname = 'chk_intent_example_origin'")
        return cur.fetchone()["d"]


def _insert(conn, origin: str) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO intent_example (tenant_id, label, text, origin) "
                    "VALUES ('fptshop', 'kb:default', %s, %s)", (f"câu {origin}", origin))


def test_the_vocabulary_has_curated_and_card():
    assert {"seed", "generated", "confirmed", "curated", "card"} == set(EXAMPLE_ORIGINS)


def test_the_migration_widens_an_old_check_and_is_idempotent(pg_conn):
    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE intent_example DROP CONSTRAINT chk_intent_example_origin")
        cur.execute(f"ALTER TABLE intent_example ADD CONSTRAINT chk_intent_example_origin "
                    f"{OLD_CHECK}")
    pg_conn.commit()
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert(pg_conn, "curated")
    pg_conn.rollback()

    apply_postgres(pg_conn)
    first = _constraint(pg_conn)
    apply_postgres(pg_conn)  # second pass: no-op
    assert _constraint(pg_conn) == first
    assert "'curated'" in first and "'card'" in first
    for origin in ("curated", "card"):
        _insert(pg_conn, origin)
    pg_conn.commit()
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert(pg_conn, "invented")
    pg_conn.rollback()
