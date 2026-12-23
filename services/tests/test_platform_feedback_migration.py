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
        "created_at", "updated_at", "reporter_domains"},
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


# ── R-16: the ``expired`` attachment status + converging an existing DB ─────────

ATT_CHECK = vocab.constraint_name("platform_feedback_attachments", "status")


def _attachment_row(conn, status: str, attachment_id: str = "fba_s") -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO platform_feedback_attachments (attachment_id, feedback_id, "
                    "tenant_id, kind, object_key, file_name, content_type, size_bytes, "
                    "sha256, status, created_at) VALUES (%s, 'fb_0000000000000001', %s, "
                    "'file', 'k', 'a.log', 'text/plain', 1, 'ab', %s, NOW())",
                    (attachment_id, TENANT, status))


def test_expired_is_an_attachment_status(pg_conn):
    assert vocab.values("platform_feedback_attachments", "status") == (
        "active", "removed", "expired")
    _feedback(pg_conn)
    _attachment_row(pg_conn, "expired")
    _refused(pg_conn, lambda: _attachment_row(pg_conn, "deleted", "fba_t"),
             psycopg.errors.CheckViolation)


def test_a_db_created_before_expired_is_converged_once(pg_conn):
    """Simulate a phase-1 DB (CHECK without ``expired``): apply converges it; a second
    apply is catalog-identical (no ALTER on a converged DB)."""
    with pg_conn.cursor() as cur:
        cur.execute(f"ALTER TABLE platform_feedback_attachments DROP CONSTRAINT {ATT_CHECK}")
        cur.execute(f"ALTER TABLE platform_feedback_attachments ADD CONSTRAINT {ATT_CHECK} "
                    "CHECK (status IN ('active', 'removed'))")
    pg_conn.commit()
    _feedback(pg_conn)
    _refused(pg_conn, lambda: _attachment_row(pg_conn, "expired"),
             psycopg.errors.CheckViolation)
    platform_feedback.apply_postgres(pg_conn)
    converged = _signature(pg_conn)
    _attachment_row(pg_conn, "expired")
    pg_conn.commit()
    assert platform_feedback.converge_checks(pg_conn) == []
    platform_feedback.apply_postgres(pg_conn)
    assert _signature(pg_conn) == converged


class _FakeCursor:
    """Catalog double: ``defs`` = constraint name → ``pg_get_constraintdef`` text."""

    def __init__(self, defs: dict[str, str], log: list[str]) -> None:
        self.defs, self.log, self._row = defs, log, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        if sql.startswith("SELECT"):
            found = self.defs.get(params[1])
            self._row = {"d": found} if found is not None else None
        else:
            self.log.append(sql)

    def fetchone(self):
        return self._row


class _FakeConn:
    def __init__(self, defs: dict[str, str]) -> None:
        self.defs, self.log, self.commits = defs, [], 0

    def cursor(self):
        return _FakeCursor(self.defs, self.log)

    def commit(self):
        self.commits += 1


def _live(table: str, column: str, values: tuple[str, ...]) -> str:
    items = ", ".join(f"'{v}'::text" for v in values)
    return f"CHECK (({column} = ANY (ARRAY[{items}])))"


def _current_defs() -> dict[str, str]:
    return {vocab.constraint_name(t, c): _live(t, c, vocab.values(t, c))
            for t in platform_feedback.TABLES for c in vocab.VOCAB.get(t, {})}


def test_converge_is_a_no_op_on_a_current_catalog():
    conn = _FakeConn(_current_defs())
    assert platform_feedback.converge_checks(conn) == []
    assert conn.log == [] and conn.commits == 0


def test_converge_rewrites_only_the_drifted_check():
    defs = _current_defs()
    defs[ATT_CHECK] = _live("platform_feedback_attachments", "status", ("active", "removed"))
    conn = _FakeConn(defs)
    assert platform_feedback.converge_checks(conn) == [
        ("platform_feedback_attachments", "status")]
    assert conn.log == [
        f"ALTER TABLE platform_feedback_attachments DROP CONSTRAINT IF EXISTS {ATT_CHECK}",
        "ALTER TABLE platform_feedback_attachments ADD "
        + vocab.check_clause("platform_feedback_attachments", "status")]
    assert conn.commits == 1


def test_converge_adds_a_missing_check():
    defs = _current_defs()
    del defs[ATT_CHECK]
    assert platform_feedback.converge_checks(_FakeConn(defs)) == [
        ("platform_feedback_attachments", "status")]


def test_converge_never_narrows_a_wider_check():
    """Review 1b #2: a live CHECK admitting MORE than the vocabulary (an older/newer image
    whose vocabulary dropped a value rows may still hold) is left alone — no DROP/ADD."""
    defs = _current_defs()
    defs[ATT_CHECK] = _live("platform_feedback_attachments", "status",
                            (*vocab.values("platform_feedback_attachments", "status"),
                             "legacy_value"))
    conn = _FakeConn(defs)
    assert platform_feedback.converge_checks(conn) == []
    assert conn.log == [] and conn.commits == 0


def test_converge_keeps_an_extra_live_value_while_adding_a_missing_one():
    """Review 1b pass 2 #3: live CHECK lacks ``expired`` AND holds ``legacy_value`` (two
    branches, blue/green) ⇒ rewritten to wanted ∪ live — the extra value survives."""
    defs = _current_defs()
    defs[ATT_CHECK] = _live("platform_feedback_attachments", "status",
                            ("active", "removed", "legacy_value"))
    conn = _FakeConn(defs)
    assert platform_feedback.converge_checks(conn) == [
        ("platform_feedback_attachments", "status")]
    added = conn.log[-1]
    for value in (*vocab.values("platform_feedback_attachments", "status"), "legacy_value"):
        assert f"'{value}'" in added
    assert conn.commits == 1


def test_a_non_identifier_live_value_is_never_re_emitted_into_ddl():
    defs = _current_defs()
    defs[ATT_CHECK] = _live("platform_feedback_attachments", "status",
                            ("active", "x); DROP TABLE t; --"))
    conn = _FakeConn(defs)
    platform_feedback.converge_checks(conn)
    assert "DROP TABLE t" not in conn.log[-1]


def test_the_probe_reads_check_constraints_in_the_current_schema_only():
    seen: list[str] = []

    class _Spy(_FakeCursor):
        def execute(self, sql, params=None):
            seen.append(sql)
            super().execute(sql, params)

    conn = _FakeConn(_current_defs())
    conn.cursor = lambda: _Spy(conn.defs, conn.log)
    platform_feedback.converge_checks(conn)
    assert seen and all("contype = 'c'" in s and "current_schema()" in s for s in seen)


def test_the_retention_index_is_declared():
    """Review 1b #7: the sweep's ``status='active'`` keyset has a supporting index."""
    assert ("CREATE INDEX IF NOT EXISTS idx_platform_feedback_attachments_status_created "
            "ON platform_feedback_attachments (status, created_at, attachment_id)"
            ) in platform_feedback.STATEMENTS


def test_the_retention_index_exists(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname = "
                    "'idx_platform_feedback_attachments_status_created'")
        row = cur.fetchone()
    assert row and "(status, created_at, attachment_id)" in row["indexdef"]


# ── 1c (R-18, AD-33): reporter_domains ──────────────────────────────────────

def test_reporter_domains_is_declared_idempotent_and_unindexed():
    """Added in place (``ADD COLUMN IF NOT EXISTS``), and no index names it (B 2026-11-17)."""
    assert ("ALTER TABLE platform_feedback ADD COLUMN IF NOT EXISTS reporter_domains "
            "TEXT[] NOT NULL DEFAULT '{}'") in platform_feedback.STATEMENTS
    assert not any("INDEX" in s and "reporter_domains" in s
                   for s in platform_feedback.STATEMENTS)


def test_a_db_created_before_1c_gains_reporter_domains_defaulting_empty(pg_conn):
    _feedback(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE platform_feedback DROP COLUMN reporter_domains")
    pg_conn.commit()
    platform_feedback.apply_postgres(pg_conn)
    platform_feedback.apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT reporter_domains FROM platform_feedback")
        assert cur.fetchone()["reporter_domains"] == []
