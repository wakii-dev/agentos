"""Spec cowork-sheet-row-enrich H8/H9/H10 — the schema half (Stage 0), on real Postgres.

* ``chat_attachments`` / ``device_site_grants`` exist with their columns, the named
  CHECKs rendered from ``_status_vocab`` and the declarative tenant policy;
* each CHECK refuses a value outside its vocabulary, a grant origin with a path and a
  negative attachment size;
* one LIVE grant per (tenant, person, origin), and a fresh grant after a revoke;
* ``runs.status`` admits ``partially_failed`` — on a fresh schema AND on a database
  created before the widening (the ``run_awaiting_login`` DROP/ADD converges it);
* applying the step twice is a no-op.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import _status_vocab as vocab
from services.runtime.migrations import run_awaiting_login
from services.runtime.migrations._steps_platform import (
    _apply_cowork_sheet_row_enrich_postgres as apply_step,
)

TENANT = "t_row_enrich_mig"

NEW_TABLES: dict[str, set[str]] = {
    "chat_attachments": {
        "attachment_id", "tenant_id", "user_sub", "conversation_id", "object_key",
        "filename", "bytes", "sha256", "created_at", "status"},
    "device_site_grants": {
        "grant_id", "tenant_id", "user_sub", "origin", "scope", "granted_at",
        "revoked_at"},
}
NEW_CHECKS = (("chat_attachments", "status"), ("device_site_grants", "scope"))


def _columns(conn, table: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s", (table,))
        return {r["column_name"] for r in cur.fetchall()}


def _constraint_def(conn, name: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                    "WHERE conname = %s", (name,))
        row = cur.fetchone()
    return row["d"] if row else None


def _signature(conn) -> dict[str, list]:
    tables = list(NEW_TABLES)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_schema = 'public' "
            "AND table_name = ANY(%s) ORDER BY 1, 2", (tables,))
        columns = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute(
            "SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) "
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


def _attachment(conn, attachment_id: str, *, status: str = "active", size: int = 10) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO chat_attachments (attachment_id, tenant_id, user_sub, "
            "conversation_id, object_key, filename, bytes, sha256, status) VALUES "
            "(%s, %s, 'owner', 'conv_1', 'tenant/uploads/x.xlsx', 'links.xlsx', %s, "
            "'ab12', %s)", (attachment_id, TENANT, size, status))


def _grant(conn, grant_id: str, origin: str, *, scope: str = "read") -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin, scope) "
            "VALUES (%s, %s, 'owner', %s, %s)", (grant_id, TENANT, origin, scope))


# ── shape ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("table", sorted(NEW_TABLES))
def test_every_new_table_has_its_columns_and_a_tenant_policy(pg_conn, table):
    assert _columns(pg_conn, table) == NEW_TABLES[table]
    with pg_conn.cursor() as cur:
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = %s", (table,))
        assert {r["policyname"] for r in cur.fetchall()} == {f"{table}_tenant"}
        cur.execute("SELECT relrowsecurity FROM pg_class WHERE relname = %s", (table,))
        assert cur.fetchone()["relrowsecurity"] is True


def test_every_new_check_is_the_vocabulary(pg_conn):
    for table, column in NEW_CHECKS:
        definition = _constraint_def(pg_conn, vocab.constraint_name(table, column))
        assert definition is not None, (table, column)
        for value in vocab.values(table, column):
            assert f"'{value}'" in definition, (table, column, value)


def test_the_lookup_indexes_exist(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT indexname, indexdef FROM pg_indexes WHERE tablename = ANY(%s)",
                    (list(NEW_TABLES),))
        defs = {r["indexname"]: r["indexdef"] for r in cur.fetchall()}
    assert "(tenant_id, user_sub, conversation_id)" in defs[
        "idx_chat_attachments_owner_conversation"]
    live = defs["uq_device_site_grants_active"]
    assert "UNIQUE" in live and "(tenant_id, user_sub, origin)" in live
    assert "revoked_at IS NULL" in live


def test_defaults_are_active_and_read(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO chat_attachments (attachment_id, tenant_id, user_sub, "
            "conversation_id, object_key, filename, bytes, sha256) VALUES "
            "('att_00000000000000d1', %s, 'owner', 'conv_1', 'k', 'f.xlsx', 1, 'ab')",
            (TENANT,))
        cur.execute("INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin) "
                    "VALUES ('dsg_00000000000000d1', %s, 'owner', 'https://example.com')",
                    (TENANT,))
        cur.execute("SELECT status FROM chat_attachments WHERE attachment_id = "
                    "'att_00000000000000d1'")
        assert cur.fetchone()["status"] == "active"
        cur.execute("SELECT scope, revoked_at, granted_at FROM device_site_grants "
                    "WHERE grant_id = 'dsg_00000000000000d1'")
        row = cur.fetchone()
    assert row["scope"] == "read" and row["revoked_at"] is None
    assert row["granted_at"] is not None


# ── refusals (fail loud at write time) ───────────────────────────────────────

@pytest.mark.parametrize("sql,params", [
    ("INSERT INTO chat_attachments (attachment_id, tenant_id, user_sub, conversation_id, "
     "object_key, filename, bytes, sha256, status) VALUES "
     "('att_00000000000000e1', %s, 'o', 'c', 'k', 'f', 1, 'ab', 'deleted')", (TENANT,)),
    ("INSERT INTO chat_attachments (attachment_id, tenant_id, user_sub, conversation_id, "
     "object_key, filename, bytes, sha256) VALUES "
     "('att_00000000000000e2', %s, 'o', 'c', 'k', 'f', -1, 'ab')", (TENANT,)),
    ("INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin, scope) "
     "VALUES ('dsg_00000000000000e1', %s, 'o', 'https://example.com', 'write')", (TENANT,)),
])
def test_a_value_outside_the_vocabulary_is_refused(pg_conn, sql, params):
    _refused(pg_conn, sql, params, psycopg.errors.CheckViolation)


@pytest.mark.parametrize("origin", [
    "https://example.com/posts/1", "https://example.com?x=1", "https://example.com#a",
    "ftp://example.com", "example.com", "https://", "https://exa mple.com",
])
def test_a_grant_origin_must_be_exactly_scheme_host_port(pg_conn, origin):
    _refused(pg_conn,
             "INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin) "
             "VALUES ('dsg_00000000000000f1', %s, 'o', %s)", (TENANT, origin),
             psycopg.errors.CheckViolation)


@pytest.mark.parametrize("origin", ["https://www.example.com", "http://localhost:8080"])
def test_a_plain_origin_is_accepted(pg_conn, origin):
    _grant(pg_conn, "dsg_00000000000000f2", origin)


def test_one_live_grant_per_person_and_origin_and_a_fresh_one_after_revoke(pg_conn):
    _grant(pg_conn, "dsg_0000000000000001", "https://example.com")
    pg_conn.commit()
    _refused(pg_conn,
             "INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin) "
             "VALUES ('dsg_0000000000000002', %s, 'owner', 'https://example.com')",
             (TENANT,), psycopg.errors.UniqueViolation)
    # Another person, or another origin, is a different consent.
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin) "
                    "VALUES ('dsg_0000000000000003', %s, 'someone', 'https://example.com')",
                    (TENANT,))
        cur.execute("UPDATE device_site_grants SET revoked_at = NOW() "
                    "WHERE grant_id = 'dsg_0000000000000001'")
    _grant(pg_conn, "dsg_0000000000000004", "https://example.com")
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM device_site_grants WHERE tenant_id = %s "
                    "AND user_sub = 'owner'", (TENANT,))
        assert cur.fetchone()["n"] == 2, "the revoked grant must stay (soft-delete)"


def test_a_removed_attachment_keeps_its_row(pg_conn):
    _attachment(pg_conn, "att_0000000000000001")
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE chat_attachments SET status = 'removed' "
                    "WHERE attachment_id = 'att_0000000000000001'")
        cur.execute("SELECT status FROM chat_attachments "
                    "WHERE attachment_id = 'att_0000000000000001'")
        assert cur.fetchone()["status"] == "removed"


# ── runs.status ⊕ partially_failed ───────────────────────────────────────────

def _run_with_status(conn, run_id: str, status: str) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name) VALUES (%s, %s, 'm') "
                    "ON CONFLICT (id) DO NOTHING", (f"wf_{run_id}", TENANT))
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
                    "VALUES (%s, %s, %s, %s)", (run_id, TENANT, f"wf_{run_id}", status))


def test_a_fresh_schema_admits_partially_failed(pg_conn):
    assert "partially_failed" in vocab.values("runs", "status")
    _run_with_status(pg_conn, "run_pf_fresh", "partially_failed")
    _refused(pg_conn,
             "INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
             "VALUES ('run_pf_bad', %s, 'wf_run_pf_fresh', 'half_done')", (TENANT,),
             psycopg.errors.CheckViolation)


def test_a_database_created_before_the_widening_converges(pg_conn):
    narrow = ", ".join(f"'{v}'" for v in vocab.values("runs", "status")
                       if v != "partially_failed")
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE runs DROP CONSTRAINT chk_runs_status")
        cur.execute(f"ALTER TABLE runs ADD CONSTRAINT chk_runs_status "
                    f"CHECK (status IN ({narrow}))")
    pg_conn.commit()
    _refused(pg_conn,
             "INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
             "VALUES ('run_pf_old', %s, 'wf_x', 'partially_failed')", (TENANT,),
             psycopg.errors.CheckViolation)

    run_awaiting_login.apply_postgres(pg_conn)

    assert "'partially_failed'" in _constraint_def(pg_conn, "chk_runs_status")
    _run_with_status(pg_conn, "run_pf_conv", "partially_failed")


# ── idempotency ──────────────────────────────────────────────────────────────

def test_applying_the_step_again_changes_nothing(pg_conn):
    before = _signature(pg_conn)
    apply_step(pg_conn)
    apply_step(pg_conn)
    pg_conn.commit()
    assert _signature(pg_conn) == before
