"""Tests for the teams/new chat-transcript store (T-1.3a).

Covers BOTH backends:

* ``InMemoryTeamsChatStore`` — the fallback the test harness resolves via
  ``get_teams_chat_store()`` (conftest sets a sqlite:// DSN, not postgres).
* ``TeamsChatStore`` (production Postgres SQL) — exercised against a REAL
  PostgreSQL connection (the ``pg_store`` fixture / migrated ``team_chat_messages``
  table), so native ``now()`` ordering and ``Json`` JSONB round-trips are real.

Properties under test: append/list roundtrip, "limit = most-recent window in
ascending ts order", hard tenant isolation (cross-tenant reads are EMPTY, never
an error leaking existence), per-turn analysis-snapshot roundtrip for undo, and
uniform role validation.
"""
from __future__ import annotations

import pytest

from services.api.teams_chat_store import (
    InMemoryTeamsChatStore,
    TeamsChatStore,
    get_teams_chat_store,
)


def _append_n(store, n, session_id="ts_sess1", tenant_id="fptshop", **kw):
    ids = []
    for i in range(n):
        ids.append(store.append_message(
            session_id, tenant_id, "user", f"msg-{i}",
            kw.get("phase", "recruit"), kw.get("turn_id", f"turn-{i}"),
        ))
    return ids


# ---------------------------------------------------------------------------
# In-memory backend (what the test harness resolves)
# ---------------------------------------------------------------------------

class TestInMemoryTeamsChatStore:

    def test_singleton_resolves_in_memory_under_test_harness(self, monkeypatch):
        # The PG-only test harness pins AGENTOS_DB_URL to a postgresql:// DSN, so
        # get_teams_chat_store() resolves to the PG-backed TeamsChatStore. This
        # asserts the FALLBACK contract instead: a non-postgres DB URL → InMemory.
        # Force a non-PG url + reset the singleton so the fallback branch resolves.
        import services.api.config as _cfg
        import services.api.teams_chat_store as _tcs
        monkeypatch.setattr(_cfg, "get_db_url", lambda: "", raising=False)
        _tcs.reset_store()
        try:
            store = get_teams_chat_store()
            assert isinstance(store, InMemoryTeamsChatStore)
        finally:
            _tcs.reset_store()

    def test_append_and_list_roundtrip(self):
        store = InMemoryTeamsChatStore()
        store.append_message("ts_s1", "fptshop", "user", "hello", "recruit", "t1")
        store.append_message(
            "ts_s1", "fptshop", "assistant", "hi there", "recruit", "t1",
            tool_calls=[{"name": "list_workers", "summary_vi": "Xem danh sách nhân viên số"}],
        )
        msgs = store.list_messages("ts_s1", "fptshop")
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert msgs[0]["content"] == "hello"
        assert msgs[1]["tool_calls"] == [{"name": "list_workers", "summary_vi": "Xem danh sách nhân viên số"}]
        assert all(m["phase"] == "recruit" and m["turn_id"] == "t1" for m in msgs)
        assert all(m["ts"] for m in msgs)

    def test_list_limit_returns_most_recent_window_ascending(self):
        store = InMemoryTeamsChatStore()
        _append_n(store, 5)
        msgs = store.list_messages("ts_sess1", "fptshop", limit=3)
        # The 3 MOST RECENT (msg-2..msg-4), oldest of the window first.
        assert [m["content"] for m in msgs] == ["msg-2", "msg-3", "msg-4"]

    def test_tenant_isolation_cross_tenant_is_empty(self):
        store = InMemoryTeamsChatStore()
        store.append_message("ts_s1", "fptshop", "user", "tenant-a-private", "recruit", "t1",
                             analysis_snapshot={"objective": "x"})
        assert store.list_messages("ts_s1", "long_chau") == []
        assert store.get_snapshot("ts_s1", "long_chau", "t1") is None
        # Same tenant still sees its own data.
        assert len(store.list_messages("ts_s1", "fptshop")) == 1

    def test_session_isolation(self):
        store = InMemoryTeamsChatStore()
        store.append_message("ts_s1", "fptshop", "user", "a", "recruit", "t1")
        store.append_message("ts_s2", "fptshop", "user", "b", "recruit", "t2")
        msgs = store.list_messages("ts_s1", "fptshop")
        assert [m["content"] for m in msgs] == ["a"]

    def test_snapshot_roundtrip_and_has_snapshot_flag(self):
        store = InMemoryTeamsChatStore()
        # Vietnamese VALUE on purpose: snapshots carry user-facing VN analysis
        # text — the roundtrip must preserve unicode exactly.
        snapshot = {"objective": "đối soát hoá đơn", "rules": ["r1", "r2"]}
        store.append_message("ts_s1", "fptshop", "user", "change objective", "recruit", "t1")
        store.append_message("ts_s1", "fptshop", "assistant", "updated", "recruit", "t1",
                             analysis_snapshot=snapshot)
        assert store.get_snapshot("ts_s1", "fptshop", "t1") == snapshot
        msgs = store.list_messages("ts_s1", "fptshop")
        assert [m["has_snapshot"] for m in msgs] == [False, True]

    def test_get_snapshot_missing_returns_none(self):
        store = InMemoryTeamsChatStore()
        store.append_message("ts_s1", "fptshop", "assistant", "plain reply", "recruit", "t1")
        assert store.get_snapshot("ts_s1", "fptshop", "t1") is None
        assert store.get_snapshot("ts_s1", "fptshop", "nope") is None
        assert store.get_snapshot("ts_s1", "fptshop", "") is None

    def test_invalid_role_rejected(self):
        store = InMemoryTeamsChatStore()
        with pytest.raises(ValueError, match="role"):
            store.append_message("ts_s1", "fptshop", "system", "x", "recruit", "t1")
        with pytest.raises(ValueError, match="tenant_id"):
            store.append_message("ts_s1", "", "user", "x", "recruit", "t1")
        with pytest.raises(ValueError, match="session_id"):
            store.append_message("", "fptshop", "user", "x", "recruit", "t1")

    def test_tool_role_accepted(self):
        store = InMemoryTeamsChatStore()
        mid = store.append_message("ts_s1", "fptshop", "tool", "{}", "recruit", "t1")
        assert mid.startswith("tcm_")
        assert store.list_messages("ts_s1", "fptshop")[0]["role"] == "tool"


# ---------------------------------------------------------------------------
# Postgres backend (production SQL on a REAL PostgreSQL connection)
# ---------------------------------------------------------------------------


@pytest.fixture
def pg_chat_store(pg_store):
    """Production Postgres ``TeamsChatStore`` pointed at the migrated ``pg_store``
    DB (table ``team_chat_messages`` is already present from the production
    migration). Each store op opens a fresh psycopg connection
    (``_conn`` → ``psycopg.connect(dsn, row_factory=dict_row)``) and commits —
    so cross-connection persistence + native ``now()`` ordering + ``Json`` JSONB
    round-trips are exercised for real (no SQLite shims)."""
    return TeamsChatStore(pg_store.dsn)


class TestPgTeamsChatStore:

    def test_append_and_list_roundtrip(self, pg_chat_store):
        pg_chat_store.append_message("ts_s1", "fptshop", "user", "hello", "recruit", "t1")
        pg_chat_store.append_message(
            "ts_s1", "fptshop", "assistant", "hi there", "recruit", "t1",
            tool_calls=[{"name": "list_portals", "summary_vi": "Xem cổng dữ liệu"}],
        )
        msgs = pg_chat_store.list_messages("ts_s1", "fptshop")
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert msgs[0]["content"] == "hello"
        # JSONB roundtrip through TEXT storage is normalized back to objects.
        assert msgs[1]["tool_calls"] == [{"name": "list_portals", "summary_vi": "Xem cổng dữ liệu"}]
        assert msgs[0]["ts"] < msgs[1]["ts"]

    def test_list_limit_returns_most_recent_window_ascending(self, pg_chat_store):
        _append_n(pg_chat_store, 5)
        msgs = pg_chat_store.list_messages("ts_sess1", "fptshop", limit=3)
        assert [m["content"] for m in msgs] == ["msg-2", "msg-3", "msg-4"]

    def test_tenant_isolation_cross_tenant_is_empty(self, pg_chat_store):
        pg_chat_store.append_message("ts_s1", "fptshop", "user", "tenant-a-private", "recruit", "t1",
                                     analysis_snapshot={"objective": "x"})
        assert pg_chat_store.list_messages("ts_s1", "long_chau") == []
        assert pg_chat_store.get_snapshot("ts_s1", "long_chau", "t1") is None
        assert len(pg_chat_store.list_messages("ts_s1", "fptshop")) == 1

    def test_snapshot_roundtrip_and_has_snapshot_flag(self, pg_chat_store):
        # Vietnamese VALUE on purpose: unicode must survive the JSONB-as-TEXT
        # roundtrip through the sqlite adapter exactly.
        snapshot = {"objective": "đối soát hoá đơn", "rules": ["r1", "r2"]}
        pg_chat_store.append_message("ts_s1", "fptshop", "user", "change objective", "recruit", "t1")
        pg_chat_store.append_message("ts_s1", "fptshop", "assistant", "updated", "recruit", "t1",
                                     analysis_snapshot=snapshot)
        assert pg_chat_store.get_snapshot("ts_s1", "fptshop", "t1") == snapshot
        msgs = pg_chat_store.list_messages("ts_s1", "fptshop")
        assert [m["has_snapshot"] for m in msgs] == [False, True]

    def test_get_snapshot_missing_returns_none(self, pg_chat_store):
        pg_chat_store.append_message("ts_s1", "fptshop", "assistant", "plain reply", "recruit", "t1")
        assert pg_chat_store.get_snapshot("ts_s1", "fptshop", "t1") is None
        assert pg_chat_store.get_snapshot("ts_s1", "fptshop", "") is None

    def test_invalid_role_rejected_before_sql(self, pg_chat_store):
        with pytest.raises(ValueError, match="role"):
            pg_chat_store.append_message("ts_s1", "fptshop", "robot", "x", "recruit", "t1")
        assert pg_chat_store.list_messages("ts_s1", "fptshop") == []

    def test_persistence_across_connections(self, pg_chat_store):
        # Each store op opens a fresh psycopg connection — rows must survive (the
        # in-memory-only failure mode the dedicated table exists to prevent).
        pg_chat_store.append_message("ts_s1", "fptshop", "user", "durable", "recruit", "t1")
        assert [m["content"] for m in pg_chat_store.list_messages("ts_s1", "fptshop")] == ["durable"]
