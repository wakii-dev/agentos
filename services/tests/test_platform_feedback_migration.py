"""Spec platform-feedback T-2 — the ``platform_feedback*`` schema on real PostgreSQL.

* the three tables exist with their columns, the named CHECKs rendered from
  ``_status_vocab`` and the declarative tenant policy (RLS enabled);
* the code sequence exists; ``_schema_assert.REQUIRED_TABLES`` names the tables;
* a value outside a vocabulary / a negative size is refused at write time;
* applying the step again is a no-op (identical catalog signature).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import _schema_assert
from services.runtime.migrations import _status_vocab as vocab
from services.runtime.migrations import platform_feedback

TENANT = "t_feedback_mig"
TABLES: dict[str, set[str]] = {
    "platform_feedback": {
        "feedback_id", "code", "tenant_id", "reporter_sub", "category", "severity",
        "status", "description", "context", "ai_category", "ai_summary", "jira_key",
        "created_at", "updated_at"},
    "platform_feedback_events": {
        "event_id", "feedback_id", "tenant_id", "actor_sub", "actor_kind", "kind",
        "from_status", "to_status", "body", "created_at"},
    "platform_feedback_attachments": {
        "attachment_id", "feedback_id", "event_id", "tenant_id", "kind", "object_key",
        "file_name", "content_type", "size_bytes", "sha256", "status", "created_at"},
}
CHECKS = (("platform_feedback", "category"), ("platform_feedback", "severity"),
          ("platform_feedback", "status"), ("platform_feedback_events", "actor_kind"),
          ("platform_feedback_events", "kind"), ("platform_feedback_attachments", "kind"),
          ("platform_feedback_attachments", "status"))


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


def _feedback(conn, feedback_id: str = "fb_0000000000000001", **over) -> None:
    values = {"category": "bug", "severity": "minor", "status": "received", **over}
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO platform_feedback (feedback_id, code, tenant_id, reporter_sub, "
            "category, severity, status, description, created_at, updated_at) VALUES "
            "(%s, %s, %s, 'alice', %s, %s, %s, 'd', NOW(), NOW())",
            (feedback_id, "FB-" + feedback_id[-4:], TENANT, values["category"],
             values["severity"], values["status"]))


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


def test_every_check_is_the_vocabulary(pg_conn):
    with pg_conn.cursor() as cur:
        for table, column in CHECKS:
            cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                        "WHERE conname = %s", (vocab.constraint_name(table, column),))
            row = cur.fetchone()
            assert row is not None, (table, column)
            for value in vocab.values(table, column):
                assert f"'{value}'" in row["d"], (table, column, value)


def test_the_code_sequence_and_the_schema_canary_exist(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('platform_feedback_code_seq') IS NOT NULL AS ok")
        assert cur.fetchone()["ok"] is True
    assert set(TABLES) <= set(_schema_assert.REQUIRED_TABLES)
    assert set(platform_feedback.TABLES) == set(TABLES)


def test_defaults_are_received_and_active(pg_conn):
    _feedback(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO platform_feedback_attachments (attachment_id, feedback_id, "
                    "tenant_id, kind, object_key, file_name, content_type, size_bytes, "
                    "sha256, created_at) VALUES ('fba_1', 'fb_0000000000000001', %s, "
                    "'file', 'k', 'a.log', 'text/plain', 1, 'ab', NOW())", (TENANT,))
        cur.execute("SELECT f.status, f.context, a.status AS att FROM platform_feedback f "
                    "JOIN platform_feedback_attachments a USING (feedback_id)")
        row = cur.fetchone()
    assert (row["status"], row["context"], row["att"]) == ("received", {}, "active")


@pytest.mark.parametrize("over", [{"category": "rant"}, {"severity": "urgent"},
                                  {"status": "open"}])
def test_a_report_value_outside_the_vocabulary_is_refused(pg_conn, over):
    _refused(pg_conn, lambda: _feedback(pg_conn, **over), psycopg.errors.CheckViolation)


def test_an_event_or_attachment_outside_the_vocabulary_is_refused(pg_conn):
    _feedback(pg_conn)
    pg_conn.commit()

    def event(actor_kind: str, kind: str):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO platform_feedback_events (event_id, feedback_id, "
                        "tenant_id, actor_sub, actor_kind, kind, created_at) VALUES "
                        "('fbe_x', 'fb_0000000000000001', %s, 'a', %s, %s, NOW())",
                        (TENANT, actor_kind, kind))

    def attachment(kind: str, size: int):
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO platform_feedback_attachments (attachment_id, "
                        "feedback_id, tenant_id, kind, object_key, file_name, content_type, "
                        "size_bytes, sha256, created_at) VALUES ('fba_x', "
                        "'fb_0000000000000001', %s, %s, 'k', 'f', 't', %s, 'ab', NOW())",
                        (TENANT, kind, size))

    _refused(pg_conn, lambda: event("bot", "reply"), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: event("team", "deleted"), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: attachment("audio", 1), psycopg.errors.CheckViolation)
    _refused(pg_conn, lambda: attachment("file", -1), psycopg.errors.CheckViolation)


def test_an_event_needs_an_existing_report(pg_conn):
    def orphan():
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO platform_feedback_events (event_id, feedback_id, "
                        "tenant_id, actor_sub, actor_kind, kind, created_at) VALUES "
                        "('fbe_y', 'fb_missing', %s, 'a', 'team', 'reply', NOW())", (TENANT,))
    _refused(pg_conn, orphan, psycopg.errors.ForeignKeyViolation)


def test_the_code_is_unique(pg_conn):
    _feedback(pg_conn, "fb_000000000000aaaa")
    pg_conn.commit()
    _refused(pg_conn, lambda: _feedback(pg_conn, "fb_000000000001aaaa"),
             psycopg.errors.UniqueViolation)


def test_applying_twice_is_a_no_op(pg_conn):
    before = _signature(pg_conn)
    platform_feedback.apply_postgres(pg_conn)
    platform_feedback.apply_postgres(pg_conn)
    assert _signature(pg_conn) == before
