"""Spec work-intake T-2 — the ``work_intake*`` schema on real PostgreSQL.

* the three tables exist (wired into ``migrations.apply``) with their columns, the
  named CHECKs rendered from ``_status_vocab`` and the declarative tenant policy;
* the code sequence exists and the embedding lives in the intent corpus's vector space
  with an HNSW cosine index;
* a value outside a vocabulary / a negative size / an orphan row is refused;
* ``code`` is unique but NULL for any number of drafts (no code burnt before submit);
* applying the step again is a no-op (identical catalog signature).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import _status_vocab as vocab
from services.runtime.migrations import work_intake

TENANT = "t_work_intake_mig"
TABLES: dict[str, set[str]] = {
    "work_intake": {
        "intake_id", "code", "tenant_id", "submitter_sub", "workplace_mode", "workplace_chain",
        "title", "status", "lane", "story", "askback", "six_ro_overrides", "embedding",
        "embedding_hash", "duplicate_check", "duplicate_ack", "duplicate_of",
        "assignee_sub", "teacher_sub", "pic_sub", "teach_session_id", "workflow_id",
        "revision", "submitted_at", "created_at", "updated_at", "submitter_domains"},
    "work_intake_events": {
        "event_id", "intake_id", "tenant_id", "actor_sub", "actor_kind", "kind",
        "from_status", "to_status", "body", "payload", "created_at"},
    "work_intake_attachments": {
        "attachment_id", "intake_id", "event_id", "tenant_id", "step_key", "role",
        "object_key", "file_name", "content_type", "size_bytes", "sha256", "source_link",
        "status", "created_at"},
}
CHECKS = tuple((t, c) for t in TABLES for c in vocab.VOCAB[t])


def _columns(conn, table: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s", (table,))
        return {r["column_name"] for r in cur.fetchall()}


def _signature(conn) -> dict[str, list]:
    tables = list(TABLES)
    with conn.cursor() as cur:
        cur.execute("SELECT table_name, column_name, data_type, is_nullable, column_default "
                    "FROM information_schema.columns WHERE table_schema = 'public' "
                    "AND table_name = ANY(%s) ORDER BY 1, 2", (tables,))
        columns = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute("SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) "
                    "FROM pg_constraint con JOIN pg_class rel ON rel.oid = con.conrelid "
                    "WHERE rel.relname = ANY(%s) ORDER BY 1, 2", (tables,))
        constraints = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute("SELECT tablename, indexname, indexdef FROM pg_indexes "
                    "WHERE tablename = ANY(%s) ORDER BY 1, 2", (tables,))
        indexes = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute("SELECT tablename, policyname FROM pg_policies "
                    "WHERE tablename = ANY(%s) ORDER BY 1, 2", (tables,))
        policies = [tuple(r.values()) for r in cur.fetchall()]
    return {"columns": columns, "constraints": constraints, "indexes": indexes,
            "policies": policies}


def _intake(conn, intake_id: str = "wi_0000000000000001", **over) -> None:
    values = {"workplace_mode": "office", "status": "draft", "lane": None, "code": None,
              **over}
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO work_intake (intake_id, code, tenant_id, submitter_sub, "
            "workplace_mode, title, status, lane, created_at, updated_at) VALUES "
            "(%s, %s, %s, 'alice', %s, 't', %s, %s, NOW(), NOW())",
            (intake_id, values["code"], TENANT, values["workplace_mode"], values["status"],
             values["lane"]))


def _refused(conn, fn, error: type[Exception]) -> None:
    with pytest.raises(error):
        with conn.transaction():
            fn()


@pytest.mark.parametrize("table", sorted(TABLES))
def test_every_table_has_its_columns_and_a_tenant_policy(pg_conn, table):
    assert _columns(pg_conn, table) == TABLES[table]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = %s", (table,))
        assert {r["policyname"] for r in cur.fetchall()} == {f"{table}_tenant"}
        cur.execute("SELECT relrowsecurity FROM pg_class WHERE relname = %s", (table,))
        assert cur.fetchone()["relrowsecurity"] is True


def test_the_module_owns_exactly_these_tables():
    assert set(work_intake.TABLES) == set(TABLES)


def test_every_check_is_the_vocabulary(pg_conn):
    assert len(CHECKS) == 7
    with pg_conn.cursor() as cur:
        for table, column in CHECKS:
            cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                        "WHERE conname = %s", (vocab.constraint_name(table, column),))
            row = cur.fetchone()
            assert row is not None, (table, column)
            for value in vocab.values(table, column):
                assert f"'{value}'" in row["d"], (table, column, value)


def test_sequence_and_embedding_share_the_intent_vector_space(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('work_intake_code_seq') IS NOT NULL AS ok")
        assert cur.fetchone()["ok"] is True
        cur.execute("SELECT c.relname, format_type(a.atttypid, a.atttypmod) AS t "
                    "FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                    "WHERE a.attname = 'embedding' AND c.relname IN "
                    "('work_intake', 'intent_example')")
        types = {r["relname"]: r["t"] for r in cur.fetchall()}
        assert types["work_intake"] == types["intent_example"]
        assert types["work_intake"].startswith("vector(")
        cur.execute("SELECT indexdef FROM pg_indexes "
                    "WHERE indexname = 'idx_work_intake_embedding'")
        definition = cur.fetchone()["indexdef"]
    assert "hnsw" in definition and "vector_cosine_ops" in definition


def test_defaults_are_draft_revision_one_and_empty_json(pg_conn):
    _intake(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT status, revision, story, askback, six_ro_overrides, code, lane "
                    "FROM work_intake")
        row = cur.fetchone()
    assert (row["status"], row["revision"], row["story"], row["askback"],
            row["six_ro_overrides"], row["code"], row["lane"]) == (
        "draft", 1, {}, {}, {}, None, None)


@pytest.mark.parametrize("over", [{"workplace_mode": "warehouse"}, {"status": "open"},
                                  {"lane": "fast"}])
def test_a_ticket_value_outside_the_vocabulary_is_refused(pg_conn, over):
    _refused(pg_conn, lambda: _intake(pg_conn, **over), psycopg.errors.CheckViolation)


def test_drafts_share_a_null_code_but_a_code_is_unique(pg_conn):
    _intake(pg_conn, "wi_0000000000000001")
    _intake(pg_conn, "wi_0000000000000002")
    _intake(pg_conn, "wi_0000000000000003", code="OS-0001", status="submitted")
    pg_conn.commit()
    _refused(pg_conn, lambda: _intake(pg_conn, "wi_0000000000000004", code="OS-0001"),
             psycopg.errors.UniqueViolation)


def test_an_event_or_attachment_outside_the_vocabulary_is_refused(pg_conn):
    _intake(pg_conn)
    pg_conn.commit()

    def event(actor_kind: str, kind: str, intake_id: str = "wi_0000000000000001"):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO work_intake_events (event_id, intake_id, tenant_id, "
                        "actor_sub, actor_kind, kind, created_at) VALUES "
                        "('wie_x', %s, %s, 'a', %s, %s, NOW())",
                        (intake_id, TENANT, actor_kind, kind))

    def attachment(role: str, size: int, status: str = "active"):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO work_intake_attachments (attachment_id, intake_id, "
                        "tenant_id, role, object_key, file_name, content_type, size_bytes, "
                        "sha256, status, created_at) VALUES ('wia_x', "
                        "'wi_0000000000000001', %s, %s, 'k', 'f', 't', %s, 'ab', %s, NOW())",
                        (TENANT, role, size, status))

    _refused(pg_conn, lambda: event("bot", "reply"), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: event("team", "deleted"), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: event("team", "reply", "wi_missing"),
             psycopg.errors.ForeignKeyViolation)
    _refused(pg_conn, lambda: attachment("sample", 1), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: attachment("input", -1), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: attachment("input", 1, "gone"), psycopg.errors.CheckViolation)
    attachment("input", 1, "expired")


def test_applying_twice_is_a_no_op(pg_conn):
    before = _signature(pg_conn)
    work_intake.apply_postgres(pg_conn)
    work_intake.apply_postgres(pg_conn)
    assert _signature(pg_conn) == before


def test_workplace_chain_is_added_to_a_database_created_before(pg_conn):
    """#3322: an existing ``work_intake`` gets the nullable column from the same statements."""
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE work_intake DROP COLUMN workplace_chain")
    work_intake.apply_postgres(pg_conn)
    assert "workplace_chain" in _columns(pg_conn, "work_intake")
    _intake(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT workplace_chain FROM work_intake")
        assert cur.fetchone()["workplace_chain"] is None


def test_submitter_domains_is_added_to_a_database_created_before_and_twice_is_fine(pg_conn):
    """#3358 (D44): an existing ``work_intake`` gets the column, empty on old rows."""
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE work_intake DROP COLUMN submitter_domains")
    work_intake.apply_postgres(pg_conn)
    work_intake.apply_postgres(pg_conn)
    assert "submitter_domains" in _columns(pg_conn, "work_intake")
    _intake(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT submitter_domains FROM work_intake")
        assert cur.fetchone()["submitter_domains"] == []


def test_a_non_positive_dimension_fails_loud():
    with pytest.raises(ValueError):
        work_intake.statements(0)
