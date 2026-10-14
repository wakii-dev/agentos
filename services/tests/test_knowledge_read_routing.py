"""Tests for R-10 read-replica routing in ``knowledge.hybrid`` retrieval (T-4).

Pure routing tests (no live Postgres): they stub ``_run_search`` (the leg runner) to
record WHICH connection it is handed, and stub ``read_connection`` so no replica is
needed. They prove: no replica configured ⇒ caller connection (byte-identical to
pre-R-10); replica configured ⇒ a replica connection with the tenant RLS scope set on
it; replica open failure ⇒ fail-safe fall back to the caller connection.
"""
from __future__ import annotations

from contextlib import contextmanager

from services.runtime.knowledge import hybrid


def _record_run_search(seen):
    def rec(conn, **kwargs):
        seen["conn"] = conn
        seen["kwargs"] = kwargs
        return []
    return rec


_KW = dict(tenant_id="t1", query_text="nghỉ phép", query_vector=[0.1, 0.2],
           groups=["g"], roles=["r"])


def test_uses_caller_conn_when_no_replica(monkeypatch):
    monkeypatch.setattr(hybrid, "_read_replica_configured", lambda: False)
    seen: dict = {}
    monkeypatch.setattr(hybrid, "_run_search", _record_run_search(seen))

    caller = object()
    out = hybrid.hybrid_search(caller, **_KW)

    assert out == []
    assert seen["conn"] is caller  # ran on the caller's connection, unchanged


def test_uses_read_conn_when_replica_configured(monkeypatch):
    monkeypatch.setattr(hybrid, "_read_replica_configured", lambda: True)
    read_conn = object()

    @contextmanager
    def fake_read_connection():
        yield read_conn

    monkeypatch.setattr("services.runtime.db_scaling.read_connection", fake_read_connection)
    scoped: dict = {}
    monkeypatch.setattr("services.runtime.knowledge.rls.set_tenant_scope",
                        lambda conn, tenant: scoped.update(conn=conn, tenant=tenant))
    seen: dict = {}
    monkeypatch.setattr(hybrid, "_run_search", _record_run_search(seen))

    caller = object()
    out = hybrid.hybrid_search(caller, **_KW)

    assert out == []
    assert seen["conn"] is read_conn            # legs ran on the REPLICA connection
    assert scoped["conn"] is read_conn          # RLS scope set on the replica too
    assert scoped["tenant"] == "t1"


def test_falls_back_to_caller_conn_when_replica_open_fails(monkeypatch):
    monkeypatch.setattr(hybrid, "_read_replica_configured", lambda: True)

    @contextmanager
    def boom_read_connection():
        raise OSError("replica unreachable")
        yield  # pragma: no cover - makes this a generator function

    monkeypatch.setattr("services.runtime.db_scaling.read_connection", boom_read_connection)
    seen: dict = {}
    monkeypatch.setattr(hybrid, "_run_search", _record_run_search(seen))

    caller = object()
    out = hybrid.hybrid_search(caller, **_KW)

    assert out == []
    assert seen["conn"] is caller  # fail-safe: degraded to the caller connection


def test_empty_tenant_still_fails_closed(monkeypatch):
    """Replica routing must not weaken the fail-closed tenant guard."""
    monkeypatch.setattr(hybrid, "_read_replica_configured", lambda: True)
    import pytest
    with pytest.raises(ValueError, match="tenant_id"):
        hybrid.hybrid_search(object(), tenant_id="", query_text="q",
                             query_vector=[0.1], groups=[], roles=[])
