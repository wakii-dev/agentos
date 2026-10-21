"""T-1/T-2/T-5 schema tests for the KB entity layer (spec kb-entity-layer).

Real PostgreSQL (``pg_conn`` = a freshly-migrated, isolated clone), because every
guarantee here is a PG one: a GENERATED STORED folded column, a folded UNIQUE, a
closed-predicate CHECK, an object-presence CHECK, a self-FK parent tree, and RLS.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.ai.kb_scope import fold
from services.runtime.migrations.kb_entity_layer import (
    ENTITY_TYPE_SEED,
    RELATION_PREDICATES,
    apply_postgres,
)

TENANT = "fptshop"


def _col_count(conn, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s", (table,))
        return int(cur.fetchone()["n"])


def test_migration_is_idempotent_twice(pg_conn):
    """The clone is already migrated; running the layer twice MORE must not error or
    change the schema (ADD COLUMN IF NOT EXISTS / IF NOT EXISTS / ON CONFLICT seeds)."""
    before = {t: _col_count(pg_conn, t) for t in
              ("kb_entity", "kb_relation", "kb_attribute_registry", "kb_entity_type", "kb_fact")}
    apply_postgres(pg_conn)
    apply_postgres(pg_conn)
    after = {t: _col_count(pg_conn, t) for t in before}
    assert after == before
    # Seeds stayed single-valued (ON CONFLICT DO NOTHING / registry upsert).
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_entity_type")
        assert int(cur.fetchone()["n"]) == len(ENTITY_TYPE_SEED)
        cur.execute("SELECT count(*) AS n FROM kb_attribute_registry")
        assert int(cur.fetchone()["n"]) >= 30  # 36 fixture keys


def test_entity_types_and_registry_seeded(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT type FROM kb_entity_type ORDER BY type")
        types = {r["type"] for r in cur.fetchall()}
        cur.execute("SELECT key FROM kb_attribute_registry WHERE key = 'ngay_hieu_luc'")
        assert cur.fetchone() is not None
    for seeded, _label in ENTITY_TYPE_SEED:
        assert seeded in types


@pytest.mark.parametrize("name", [
    "Đường  Điện Máy", "GIÁM ĐỐC Nhà Thuốc", "Trưởng  nhóm   ", "Quy định QĐ-2026-015",
])
def test_db_fold_matches_python_fold(pg_conn, name):
    """The GENERATED ``name_folded`` column mirrors ``kb_scope.fold`` byte-for-byte,
    so the DB UNIQUE and the Python resolver can never disagree on identity."""
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_entity (tenant_id, type, canonical_name) "
            "VALUES (%s, 'van_ban', %s) RETURNING name_folded", (TENANT, name))
        db_folded = cur.fetchone()["name_folded"]
    pg_conn.commit()
    assert db_folded == fold(name)


def test_folded_canonical_is_unique(pg_conn):
    """Two names that fold to the same value cannot both exist for one (tenant, type)."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                    "VALUES (%s, 'chuc_danh', 'Giám đốc')", (TENANT,))
    pg_conn.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                        "VALUES (%s, 'chuc_danh', 'GIAM DOC')", (TENANT,))
    pg_conn.rollback()


def test_relation_check_rejects_unknown_predicate(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                    "VALUES (%s, 'van_ban', 'VB CHECK') RETURNING id", (TENANT,))
        eid = int(cur.fetchone()["id"])
    pg_conn.commit()
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
                "    object_literal, evidence_span) VALUES (%s, %s, 'khong_co_that', 'x', 's')",
                (TENANT, eid))
    pg_conn.rollback()
    # A predicate from the closed vocab is accepted.
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
            "    object_literal, evidence_span) VALUES (%s, %s, %s, 'x', 's') RETURNING id",
            (TENANT, eid, RELATION_PREDICATES[0]))
        assert cur.fetchone()["id"] is not None
    pg_conn.rollback()


def test_relation_requires_an_object(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                    "VALUES (%s, 'van_ban', 'VB OBJ') RETURNING id", (TENANT,))
        eid = int(cur.fetchone()["id"])
    pg_conn.commit()
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
                "    evidence_span) VALUES (%s, %s, 'thuoc_ve', 's')", (TENANT, eid))
    pg_conn.rollback()


def test_fact_gains_subject_and_attribute_key_columns(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'kb_fact' AND column_name IN "
            "('subject_entity_id', 'attribute_key')")
        cols = {r["column_name"] for r in cur.fetchall()}
    assert cols == {"subject_entity_id", "attribute_key"}


def test_scope_parent_backfill_builds_two_level_tree(pg_conn):
    """Option B (B 2026-10-11): parent_id links each BU scope to its tenant's
    whole-company scope for lookup/display; whole-company rows stay roots. The
    backfill is idempotent (fills NULL parent only)."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label) "
                    "VALUES (%s, NULL, 'FPTShop · Toàn công ty') RETURNING id", (TENANT,))
        whole = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label) "
                    "VALUES (%s, 'dien_may', 'FPTShop · Điện máy') RETURNING id", (TENANT,))
        bu = int(cur.fetchone()["id"])
    pg_conn.commit()
    apply_postgres(pg_conn)  # re-run → idempotent backfill
    with pg_conn.cursor() as cur:
        cur.execute("SELECT parent_id FROM kb_scope WHERE id = %s", (bu,))
        assert int(cur.fetchone()["parent_id"]) == whole
        cur.execute("SELECT parent_id FROM kb_scope WHERE id = %s", (whole,))
        assert cur.fetchone()["parent_id"] is None


def test_rls_enabled_on_entity_and_relation(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relrowsecurity "
            "  AND c.relname IN ('kb_entity', 'kb_relation')")
        secured = {r["relname"] for r in cur.fetchall()}
        cur.execute("SELECT tablename FROM pg_policies "
                    "WHERE tablename IN ('kb_entity', 'kb_relation')")
        policied = {r["tablename"] for r in cur.fetchall()}
    assert secured == {"kb_entity", "kb_relation"}
    assert policied == {"kb_entity", "kb_relation"}


def test_seed_uses_admin_area_not_the_v2_type_id(pg_conn):
    """T-14 renamed ``pham_vi`` → ``admin_area`` (the PII gazetteer's type)."""
    seeded = {t for t, _label in ENTITY_TYPE_SEED}
    assert "admin_area" in seeded and "pham_vi" not in seeded


def test_renamed_entity_type_moves_rows_and_fks_idempotently(pg_conn):
    """A DB seeded before the rename: ``pham_vi`` rows move to ``admin_area``; a name
    already present under ``admin_area`` is merged (FKs repointed, old row archived,
    never deleted); the old type is deprecated; a second run changes nothing."""
    def one(sql, params=()):
        with pg_conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_entity_type (type, label) VALUES ('pham_vi', 'Phạm vi') "
                    "ON CONFLICT (type) DO UPDATE SET status = 'active'")
    moved = one("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                "VALUES (%s, 'pham_vi', 'Quận Một') RETURNING id", (TENANT,))["id"]
    dup = one("INSERT INTO kb_entity (tenant_id, type, canonical_name, aliases) "
              "VALUES (%s, 'pham_vi', 'Bình Dương', '{BD}') RETURNING id", (TENANT,))["id"]
    keep = one("INSERT INTO kb_entity (tenant_id, type, canonical_name) "
               "VALUES (%s, 'admin_area', 'Bình Dương') RETURNING id", (TENANT,))["id"]
    rel = one("INSERT INTO kb_relation (tenant_id, subject_entity_id, predicate, "
              "object_entity_id, evidence_span) VALUES (%s, %s, %s, %s, 's') RETURNING id",
              (TENANT, dup, RELATION_PREDICATES[0], dup))["id"]
    pg_conn.commit()

    apply_postgres(pg_conn)
    state = lambda: (  # noqa: E731 — one snapshot, compared across runs
        one("SELECT type, status FROM kb_entity WHERE id = %s", (moved,)),
        one("SELECT type, status FROM kb_entity WHERE id = %s", (dup,)),
        one("SELECT aliases FROM kb_entity WHERE id = %s", (keep,)),
        one("SELECT subject_entity_id, object_entity_id FROM kb_relation WHERE id = %s", (rel,)),
        one("SELECT status FROM kb_entity_type WHERE type = 'pham_vi'"),
        one("SELECT updated_at FROM kb_entity WHERE id = %s", (keep,)),
    )
    first = state()
    assert first[0] == {"type": "admin_area", "status": "candidate"}
    assert first[1] == {"type": "pham_vi", "status": "archived"}
    assert first[2]["aliases"] == ["BD"]
    assert first[3] == {"subject_entity_id": keep, "object_entity_id": keep}
    assert first[4] == {"status": "deprecated"}
    apply_postgres(pg_conn)
    assert state() == first, "the rename step is not idempotent"
