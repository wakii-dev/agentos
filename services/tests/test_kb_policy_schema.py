"""T-1 (spec kb-policy-chatbot): KB policy schema migration on REAL PostgreSQL.

Covers: idempotency, document lifecycle columns + CHECKs, hybrid full-text
column (unaccent + simple config, Vietnamese without diacritics), scope /
applicability constraints, derived-knowledge status vocabulary, RLS policies.
Runs on the PG fidelity lane (``pg_conn``: cloned, fully migrated DB).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import knowledge_policy_kb as mig


def _one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def _collection(conn, tenant="t1", name="policy"):
    row = _one(conn, "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                     "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
               (tenant, name))
    return row["id"]


def _document(conn, cid, **cols):
    cols.setdefault("content", "x")
    keys = ["collection_id", *cols]
    vals = [cid, *cols.values()]
    sql = (f"INSERT INTO kb_document ({', '.join(keys)}) "
           f"VALUES ({', '.join(['%s'] * len(vals))}) RETURNING id, status")
    return _one(conn, sql, vals)


def test_apply_is_idempotent(pg_conn):
    mig.apply_postgres(pg_conn)
    mig.apply_postgres(pg_conn)
    row = _one(pg_conn, "SELECT count(*) AS n FROM pg_policies WHERE policyname LIKE 'kb_%%_tenant'")
    assert row["n"] >= len(mig.RLS_TABLES) + 1


def test_new_tables_exist(pg_conn):
    for table in (*mig.RLS_TABLES, "kb_scope"):
        assert _one(pg_conn, "SELECT to_regclass(%s) IS NOT NULL AS ok", (f"public.{table}",))["ok"], table


def test_legacy_ingest_rows_stay_ready(pg_conn):
    cid = _collection(pg_conn)
    assert _document(pg_conn, cid)["status"] == "ready"


def test_document_status_and_effective_window_checked(pg_conn):
    cid = _collection(pg_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        _document(pg_conn, cid, status="published")
    pg_conn.rollback()
    cid = _collection(pg_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        _document(pg_conn, cid, effective_from="2026-02-01", effective_to="2026-01-01")
    pg_conn.rollback()


def _chunk(conn, doc_id, text, section_path=""):
    return _one(conn, "INSERT INTO kb_chunk (document_id, ord, text, section_path) "
                      "VALUES (%s, 0, %s, %s) RETURNING id", (doc_id, text, section_path))["id"]


def _fts_hit(conn, chunk_id, query) -> bool:
    row = _one(conn, "SELECT tsv @@ plainto_tsquery('simple', kb_unaccent(%s)) AS hit "
                     "FROM kb_chunk WHERE id = %s", (query, chunk_id))
    return bool(row["hit"])


def test_fulltext_matches_vietnamese_without_diacritics(pg_conn):
    cid = _collection(pg_conn)
    doc = _document(pg_conn, cid, doc_code="QĐ-2026-015")["id"]
    ch = _chunk(pg_conn, doc, "Nhân viên được nghỉ phép năm 12 ngày làm việc.",
                section_path="Chương II › Điều 5 › Khoản 2")
    assert _fts_hit(pg_conn, ch, "nghỉ phép năm")
    assert _fts_hit(pg_conn, ch, "nghi phep nam")       # typed without diacritics
    assert _fts_hit(pg_conn, ch, "dieu 5")               # đ → d, section path indexed
    assert not _fts_hit(pg_conn, ch, "hoàn ứng")


def test_tsv_follows_text_updates(pg_conn):
    cid = _collection(pg_conn)
    doc = _document(pg_conn, cid)["id"]
    ch = _chunk(pg_conn, doc, "công tác phí")
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_chunk SET text = %s WHERE id = %s", ("hoàn ứng tạm ứng", ch))
    assert _fts_hit(pg_conn, ch, "hoan ung")
    assert not _fts_hit(pg_conn, ch, "cong tac phi")


def test_scope_uniqueness_includes_null_levels(pg_conn):
    ins = ("INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s)")
    with pg_conn.cursor() as cur:
        cur.execute(ins, (None, None, "FRT"))
        cur.execute(ins, ("long_chau", None, "Long Châu"))
        cur.execute(ins, ("long_chau", "vaccine", "Long Châu · Vaccine"))
    with pytest.raises(psycopg.errors.UniqueViolation):
        with pg_conn.cursor() as cur:
            cur.execute(ins, ("long_chau", None, "Long Châu (dup)"))
    pg_conn.rollback()


def test_business_unit_requires_tenant(pg_conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (NULL, 'ict', 'x')")
    pg_conn.rollback()


@pytest.mark.parametrize("table,cols", [
    ("kb_faq", "(tenant_id, question, answer, status) VALUES ('t1', 'q', 'a', %s)"),
    ("kb_fact", "(tenant_id, attribute, value, value_type, evidence_span, status) "
                "VALUES ('t1', 'leave_days', '12', 'number', '12 ngày', %s)"),
])
def test_derived_status_vocabulary(pg_conn, table, cols):
    with pg_conn.cursor() as cur:
        for ok in mig.DERIVED_STATUSES:
            cur.execute(f"INSERT INTO {table} {cols}", (ok,))
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute(f"INSERT INTO {table} {cols}", ("approved",))
    pg_conn.rollback()


def test_message_verdict_includes_needs_scope(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_conversation (id, tenant_id, user_sub) VALUES ('c1', 't1', 'u1')")
        for i, v in enumerate(mig.VERDICTS):
            cur.execute("INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, verdict) "
                        "VALUES (%s, 'c1', 't1', 'assistant', 'x', %s)", (f"m{i}", v))
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, verdict) "
                        "VALUES ('bad', 'c1', 't1', 'assistant', 'x', 'guessed')")
    pg_conn.rollback()


def test_embedding_columns_match_configured_dim(pg_conn):
    from services.api.config import get_embedding_dim

    for table in ("kb_faq", "kb_intent_example"):
        row = _one(pg_conn, "SELECT atttypmod AS dim FROM pg_attribute "
                            "WHERE attrelid = %s::regclass AND attname = 'embedding'", (table,))
        assert row["dim"] == get_embedding_dim(), table


def test_schema_complete_fast_path(pg_conn):
    """Fully migrated DB ⇒ the probe says complete, so boot/per-call
    ``migrations.apply`` takes no AccessExclusive locks on kb_* tables."""
    assert mig.schema_complete(pg_conn) is True


def test_schema_incomplete_when_rls_missing(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE kb_fact DISABLE ROW LEVEL SECURITY")
    assert mig.schema_complete(pg_conn) is False
    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn) is True


def test_version_stamp_forces_remigration_on_an_older_db(pg_conn):
    """The fast path must NOT skip DDL on a DB migrated by an older revision.

    The structural probe only knows a handful of sentinel objects, so a future
    column/constraint it does not enumerate would be skipped forever. The version
    stamp is the authoritative signal: an older stamp ⇒ incomplete ⇒ full DDL.
    """
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_schema_state SET version = %s", (mig.SCHEMA_VERSION - 1,))
    pg_conn.commit()
    assert mig.schema_complete(pg_conn) is False

    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn) is True
    assert _one(pg_conn, "SELECT version FROM kb_schema_state")["version"] == mig.SCHEMA_VERSION


def test_version_stamp_is_never_downgraded(pg_conn):
    """A rollback to older code must not claim the DB back down to its shape —
    the newer DDL is a superset and is still physically present."""
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_schema_state SET version = %s", (mig.SCHEMA_VERSION + 5,))
    pg_conn.commit()
    mig.apply_postgres(pg_conn)
    assert _one(pg_conn, "SELECT version FROM kb_schema_state")["version"] == \
        mig.SCHEMA_VERSION + 5
    # restore so the shared fixture DB stays at the current version
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_schema_state SET version = %s", (mig.SCHEMA_VERSION,))
    pg_conn.commit()


def test_fast_path_takes_no_lock_while_kb_row_locked(pg_conn, pg_store):
    """Reproduces the observed stall: another session holds a kb_message row lock
    (an in-flight chat turn); re-running migrations must not block on it."""
    import time

    from services.runtime import migrations

    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO kb_conversation (id, tenant_id, user_sub) VALUES ('cx', 't1', 'u')")
        cur.execute("INSERT INTO kb_message (id, conversation_id, tenant_id, role, content) "
                    "VALUES ('mx', 'cx', 't1', 'user', 'q')")
    pg_conn.commit()
    with pg_conn.cursor() as cur:  # hold an open txn with a row lock
        cur.execute("SELECT * FROM kb_message WHERE id = 'mx' FOR UPDATE")
    other = psycopg.connect(pg_store.dsn)
    try:
        with other.cursor() as cur:
            cur.execute("SET lock_timeout = '2s'")
        t0 = time.monotonic()
        migrations.apply(other)
        assert time.monotonic() - t0 < 20
    finally:
        other.close()
        pg_conn.rollback()
