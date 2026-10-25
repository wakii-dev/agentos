"""Spec cowork-chat-sessions H1 §1 — the schema, on real Postgres.

* the three tables exist with their columns, named CHECKs from ``_status_vocab`` and the
  declarative tenant policy;
* a value outside a vocabulary, a duplicate ``seq`` and a non-array ``cards`` are refused;
* applying the step twice changes nothing (idempotent).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import _status_vocab as vocab
from services.runtime.migrations._steps_platform import (
    _apply_cowork_chat_sessions_postgres as apply_step,
)

TENANT = "t_cowork_mig"
TABLES: dict[str, set[str]] = {
    "cowork_conversations": {
        "conversation_id", "tenant_id", "owner_id", "title", "title_source", "status",
        "kb_conversation_id", "created_at", "updated_at", "last_turn_at"},
    "cowork_turns": {
        "turn_id", "conversation_id", "tenant_id", "seq", "role", "text", "cards", "answers_turn_id",
        "created_at"},
    "cowork_conversation_links": {
        "conversation_id", "tenant_id", "kind", "ref_id", "turn_id", "created_at"},
}
CHECKS = (("cowork_conversations", "title_source"), ("cowork_conversations", "status"),
          ("cowork_turns", "role"), ("cowork_conversation_links", "kind"))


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


def _refused(conn, sql: str, params: tuple, error: type[Exception]) -> None:
    with pytest.raises(error):
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(sql, params)


def _conversation(conn, cid: str = "conv_00000000000a") -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO cowork_conversations (conversation_id, tenant_id, owner_id) "
                    "VALUES (%s, %s, 'owner')", (cid, TENANT))


@pytest.mark.parametrize("table", sorted(TABLES))
def test_every_table_has_its_columns_and_a_tenant_policy(pg_conn, table):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s", (table,))
        assert {r["column_name"] for r in cur.fetchall()} == TABLES[table]
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = %s", (table,))
        assert {r["policyname"] for r in cur.fetchall()} == {f"{table}_tenant"}
        cur.execute("SELECT relrowsecurity FROM pg_class WHERE relname = %s", (table,))
        assert cur.fetchone()["relrowsecurity"] is True


def test_every_check_is_the_vocabulary(pg_conn):
    for table, column in CHECKS:
        with pg_conn.cursor() as cur:
            cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                        "WHERE conname = %s", (vocab.constraint_name(table, column),))
            row = cur.fetchone()
        assert row is not None, (table, column)
        for value in vocab.values(table, column):
            assert f"'{value}'" in row["d"], (table, column, value)


def test_defaults_are_auto_active_and_timestamps(pg_conn):
    _conversation(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT title, title_source, status, kb_conversation_id, created_at, "
                    "last_turn_at FROM cowork_conversations")
        row = cur.fetchone()
    assert (row["title"], row["title_source"], row["status"]) == ("", "auto", "active")
    assert row["kb_conversation_id"] is None and row["last_turn_at"] is not None


@pytest.mark.parametrize("sql,params", [
    ("INSERT INTO cowork_conversations (conversation_id, tenant_id, owner_id, status) "
     "VALUES ('conv_00000000000b', %s, 'o', 'deleted')", (TENANT,)),
    ("INSERT INTO cowork_conversations (conversation_id, tenant_id, owner_id, title_source) "
     "VALUES ('conv_00000000000c', %s, 'o', 'llm')", (TENANT,)),
    ("INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role) "
     "VALUES ('ctu_1', 'conv_00000000000a', %s, 1, 'system')", (TENANT,)),
    ("INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role, cards) "
     "VALUES ('ctu_2', 'conv_00000000000a', %s, 1, 'user', '{}'::jsonb)", (TENANT,)),
    ("INSERT INTO cowork_conversation_links (conversation_id, tenant_id, kind, ref_id) "
     "VALUES ('conv_00000000000a', %s, 'approval', 'x')", (TENANT,)),
])
def test_a_value_outside_the_vocabulary_is_refused(pg_conn, sql, params):
    _conversation(pg_conn)
    pg_conn.commit()
    _refused(pg_conn, sql, params, psycopg.errors.CheckViolation)


def test_seq_is_unique_per_conversation(pg_conn):
    _conversation(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role) "
                    "VALUES ('ctu_a', 'conv_00000000000a', %s, 1, 'user')", (TENANT,))
    pg_conn.commit()
    _refused(pg_conn,
             "INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role) "
             "VALUES ('ctu_b', 'conv_00000000000a', %s, 1, 'assistant')", (TENANT,),
             psycopg.errors.UniqueViolation)


def test_a_turn_needs_its_conversation(pg_conn):
    _refused(pg_conn,
             "INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role) "
             "VALUES ('ctu_c', 'conv_0000000000ff', %s, 1, 'user')", (TENANT,),
             psycopg.errors.ForeignKeyViolation)


def test_applying_the_step_twice_changes_nothing(pg_conn):
    before = _signature(pg_conn)
    apply_step(pg_conn)
    apply_step(pg_conn)
    pg_conn.commit()
    assert _signature(pg_conn) == before
