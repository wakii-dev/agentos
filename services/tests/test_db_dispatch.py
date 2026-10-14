"""Unit tests for services/runtime/agents/db.py — Postgres-only dialect.

db.py was migrated to Postgres-only in commit ad61890 (feat(d14): migrate
Phase 4A persistence to PostgreSQL). Non-postgres URLs now raise RuntimeError.
"""
import os

import pytest

from services.runtime.agents.db import as_dict, connect, dialect_of, transaction


class TestNonPostgresRejected:
    """Verify that non-postgresql URLs are explicitly rejected with a clear error."""

    def test_memory_url_rejected(self):
        with pytest.raises(RuntimeError, match="postgresql"):
            connect(":memory:")

    def test_empty_string_rejected(self):
        with pytest.raises(RuntimeError, match="postgresql"):
            connect("")

    def test_sqlite_keyword_rejected(self):
        with pytest.raises(RuntimeError, match="postgresql"):
            connect("sqlite")

    def test_file_path_rejected(self, tmp_path):
        db_file = str(tmp_path / "test.db")
        with pytest.raises(RuntimeError, match="postgresql"):
            connect(db_file)


class TestAsDict:
    def test_none(self):
        assert as_dict(None) == {}

    def test_dict_passthrough(self):
        assert as_dict({"a": 1}) == {"a": 1}


@pytest.mark.skipif(
    not os.environ.get("AGENTOPS_TEST_DB_URL"),
    reason="AGENTOPS_TEST_DB_URL not set — skipping Postgres tests",
)
class TestPostgresDispatch:
    def test_connect_postgres(self):
        url = os.environ["AGENTOPS_TEST_DB_URL"]
        conn = connect(url)
        assert dialect_of(conn) == "postgres"
        cur = conn.execute("SELECT 1 AS val")
        row = cur.fetchone()
        assert row == {"val": 1}
        conn.close()

    def test_transaction_commit(self):
        url = os.environ["AGENTOPS_TEST_DB_URL"]
        conn = connect(url)
        conn.execute("CREATE TABLE IF NOT EXISTS _db_test (v TEXT)")
        conn.commit()
        with transaction(conn):
            conn.execute("INSERT INTO _db_test VALUES ('x')")
        cur = conn.execute("SELECT count(*) AS c FROM _db_test")
        assert cur.fetchone()["c"] >= 1
        conn.execute("DROP TABLE _db_test")
        conn.commit()
        conn.close()

    def test_transaction_rollback(self):
        url = os.environ["AGENTOPS_TEST_DB_URL"]
        conn = connect(url)
        conn.execute("CREATE TABLE IF NOT EXISTS _db_test2 (v TEXT)")
        conn.commit()
        with pytest.raises(RuntimeError):
            with transaction(conn):
                conn.execute("INSERT INTO _db_test2 VALUES ('y')")
                raise RuntimeError("boom")
        cur = conn.execute("SELECT count(*) AS c FROM _db_test2")
        assert cur.fetchone()["c"] == 0
        conn.execute("DROP TABLE _db_test2")
        conn.commit()
        conn.close()
