"""Tests for the R-9/R-10 scaled-topology DB handling (``db_scaling``) + the
PgBouncer-safe ``prepare_threshold`` wiring in ``db_pool`` (T-3/T-4).

All unit / routing tests — no live Postgres needed. They monkeypatch the connect
seams (``db_pool.pooled_connection``, ``get_db_url``, ``resolve_read_dsn``) and assert
which DSN each path targets, the fail-safe degrade-to-primary, and that a caller error
is never swallowed. The live PgBouncer path (no "prepared statement does not exist"
through a real pooler) is exercised at Stage-2 E2E on kind, not here.
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from services.runtime import db_pool, db_scaling


# ── R-9: PgBouncer DSN marker + prepare_threshold ────────────────────────────

class TestSplitPgbouncerMarker:
    def test_plain_dsn_unchanged_not_detected(self):
        assert db_scaling.split_pgbouncer_marker("postgresql://u:p@h:5432/db") == (
            "postgresql://u:p@h:5432/db", False)

    def test_marker_true_is_stripped_and_detected(self):
        clean, behind = db_scaling.split_pgbouncer_marker(
            "postgresql://u:p@h:6432/db?pgbouncer=true")
        assert behind is True
        assert "pgbouncer" not in clean  # libpq would reject the unknown keyword

    def test_marker_preserves_other_query_params(self):
        clean, behind = db_scaling.split_pgbouncer_marker(
            "postgresql://u:p@h:6432/db?sslmode=require&pgbouncer=true")
        assert behind is True
        assert "sslmode=require" in clean and "pgbouncer" not in clean

    def test_host_named_pgbouncer_is_detected_without_stripping(self):
        clean, behind = db_scaling.split_pgbouncer_marker(
            "postgresql://u:p@pgbouncer.ns.svc:6432/db")
        assert behind is True
        assert clean == "postgresql://u:p@pgbouncer.ns.svc:6432/db"

    def test_transaction_pooling_alias_detected(self):
        _, behind = db_scaling.split_pgbouncer_marker(
            "postgresql://u:p@h/db?transaction_pooling=1")
        assert behind is True

    def test_marker_false_value_not_detected_but_still_stripped(self):
        clean, behind = db_scaling.split_pgbouncer_marker(
            "postgresql://u:p@h/db?pgbouncer=false")
        assert behind is False
        assert "pgbouncer" not in clean  # dropped regardless (libpq-unknown keyword)

    def test_non_postgres_dsn_never_detected(self):
        assert db_scaling.split_pgbouncer_marker("sqlite:///x")[1] is False
        assert db_scaling.split_pgbouncer_marker("")[1] is False


class TestPrepareThreshold:
    """``prepare_threshold=None`` ONLY behind a pooler; the default (absent) otherwise
    so direct-PG deploys + the test suite are byte-for-byte unchanged."""

    def test_plain_dsn_keeps_psycopg_default(self):
        assert "prepare_threshold" not in db_pool._connect_kwargs("postgresql://u:p@h/db")

    def test_pgbouncer_marker_disables_prepared_statements(self):
        kw = db_pool._connect_kwargs("postgresql://u:p@h:6432/db?pgbouncer=true")
        assert kw["prepare_threshold"] is None

    def test_pgbouncer_host_disables_prepared_statements(self):
        kw = db_pool._connect_kwargs("postgresql://u:p@pgbouncer:6432/db")
        assert kw["prepare_threshold"] is None

    def test_noarg_keeps_default(self):
        # The self-test / size-budget call with no DSN must not change behaviour.
        assert "prepare_threshold" not in db_pool._connect_kwargs()

    def test_identity_and_row_factory_still_present_behind_pooler(self):
        kw = db_pool._connect_kwargs("postgresql://u:p@h/db?pgbouncer=true")
        assert kw["application_name"] == db_pool.APPLICATION_NAME
        assert "row_factory" in kw


# ── R-10: read_connection routing / fallback / degrade ───────────────────────

def _recording_pooled(calls):
    @contextmanager
    def fake(dsn):
        calls.append(dsn)
        yield ("conn", dsn)
    return fake


_PRIMARY = "postgresql://u:p@primary:5432/db"
_REPLICA = "postgresql://u:p@replica:5432/db"


class TestReadConnection:
    def test_no_replica_uses_primary(self, monkeypatch):
        """settings.db_read_url empty ⇒ reads go to the primary DSN (the documented
        fallback)."""
        calls: list[str] = []
        monkeypatch.setattr(db_scaling, "resolve_read_dsn", lambda: "")
        monkeypatch.setattr(db_pool, "pooled_connection", _recording_pooled(calls))
        import services.api.config as cfg
        monkeypatch.setattr(cfg, "get_db_url", lambda default="": _PRIMARY)

        with db_scaling.read_connection() as con:
            assert con == ("conn", _PRIMARY)
        assert calls == [_PRIMARY]

    def test_replica_configured_targets_replica(self, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr(db_scaling, "resolve_read_dsn", lambda: _REPLICA)
        monkeypatch.setattr(db_pool, "pooled_connection", _recording_pooled(calls))
        import services.api.config as cfg
        monkeypatch.setattr(cfg, "get_db_url", lambda default="": _PRIMARY)

        with db_scaling.read_connection() as con:
            assert con == ("conn", _REPLICA)
        assert calls == [_REPLICA]

    def test_replica_equal_to_primary_is_single_path(self, monkeypatch):
        """A read URL identical to the primary must not open two connections."""
        calls: list[str] = []
        monkeypatch.setattr(db_scaling, "resolve_read_dsn", lambda: _PRIMARY)
        monkeypatch.setattr(db_pool, "pooled_connection", _recording_pooled(calls))
        import services.api.config as cfg
        monkeypatch.setattr(cfg, "get_db_url", lambda default="": _PRIMARY)

        with db_scaling.read_connection() as con:
            assert con == ("conn", _PRIMARY)
        assert calls == [_PRIMARY]

    def test_replica_unreachable_degrades_to_primary(self, monkeypatch):
        """Replica down at CONNECT time ⇒ degrade to the primary (+ metric), never
        break retrieval (R-10 failover window)."""
        calls: list[str] = []
        degrades = {"n": 0}
        monkeypatch.setattr(db_scaling, "resolve_read_dsn", lambda: _REPLICA)
        monkeypatch.setattr(db_scaling, "_note_read_replica_degrade",
                            lambda: degrades.__setitem__("n", degrades["n"] + 1))
        import services.api.config as cfg
        monkeypatch.setattr(cfg, "get_db_url", lambda default="": _PRIMARY)

        @contextmanager
        def fake(dsn):
            if "replica" in dsn:
                raise OSError("replica down")  # raised inside __enter__ (before yield)
            calls.append(dsn)
            yield ("conn", dsn)

        monkeypatch.setattr(db_pool, "pooled_connection", fake)

        with db_scaling.read_connection() as con:
            assert con == ("conn", _PRIMARY)
        assert calls == [_PRIMARY]
        assert degrades["n"] == 1

    def test_caller_error_propagates_not_swallowed(self, monkeypatch):
        """An error from the caller's body must propagate (never turned into a silent
        fallback) after the connection is released."""
        released = {"n": 0}
        monkeypatch.setattr(db_scaling, "resolve_read_dsn", lambda: _REPLICA)
        import services.api.config as cfg
        monkeypatch.setattr(cfg, "get_db_url", lambda default="": _PRIMARY)

        @contextmanager
        def fake(dsn):
            try:
                yield ("conn", dsn)
            finally:
                released["n"] += 1

        monkeypatch.setattr(db_pool, "pooled_connection", fake)

        with pytest.raises(ValueError, match="boom"):
            with db_scaling.read_connection():
                raise ValueError("boom")
        assert released["n"] == 1  # replica connection still released


class TestResolveReadDsn:
    def test_reads_settings_attribute(self, monkeypatch):
        from services.api import config as cfg
        monkeypatch.setattr(cfg.settings, "db_read_url", "  postgresql://u:p@r/db  ",
                            raising=False)
        assert db_scaling.resolve_read_dsn() == "postgresql://u:p@r/db"

    def test_empty_when_unset(self, monkeypatch):
        from services.api import config as cfg
        monkeypatch.setattr(cfg.settings, "db_read_url", "", raising=False)
        assert db_scaling.resolve_read_dsn() == ""
