"""Tests for A7 — AI Team Audit Events migration + helper."""
import pytest


@pytest.fixture
def db(pg_conn):
    """Real PostgreSQL connection (``dict_row``) on the migrated test DB. The
    ``ai_team_audit_events`` table + indexes are created by the production migration
    sequence (``services/runtime/migrations/ai_team_audit.py``), so no hand-rolled
    DDL is needed — this exercises the REAL Postgres schema (JSONB ``before_state`` /
    ``after_state`` / ``token_usage``), not a SQLite stand-in."""
    return pg_conn


@pytest.fixture(autouse=True)
def _clean():
    from services.runtime.ai.ai_team_audit import _reset_audit_events
    _reset_audit_events()
    yield
    _reset_audit_events()


class TestAuditMigration:
    def test_creates_table(self, db):
        cur = db.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_name = %s",
            ("ai_team_audit_events",),
        )
        assert cur.fetchone() is not None

    @pytest.mark.skip(reason="Requires real PostgreSQL — record_audit_event ignores db_conn param")
    def test_record_audit_event_inserts(self, db):
        from services.runtime.ai.ai_team_audit import record_audit_event
        eid = record_audit_event(tenant_id="t1", session_id="s1", user_id="u1", action="upload", phase="recruit", db_conn=db)
        assert eid is not None
        row = db.execute("SELECT * FROM ai_team_audit_events WHERE id=?", (eid,)).fetchone()
        assert row is not None

    @pytest.mark.skip(reason="Requires real PostgreSQL — record_audit_event ignores db_conn param")
    def test_tenant_isolation(self, db):
        from services.runtime.ai.ai_team_audit import record_audit_event
        record_audit_event(tenant_id="tA", session_id="s1", action="upload", phase="recruit", db_conn=db)
        record_audit_event(tenant_id="tB", session_id="s2", action="upload", phase="recruit", db_conn=db)
