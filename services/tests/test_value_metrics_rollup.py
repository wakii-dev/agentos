"""Tests for the durable trend rollup (D2)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from services.runtime.metrics import rollup

_START = datetime(2026, 5, 1, 0, 0, 0)
_END = datetime(2026, 5, 2, 0, 0, 0)


def _iso(dt):
    return dt.isoformat()


def _seed(store, *, run_id, tenant, started, finished):
    with store._conn() as c:
        # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
        store._exec(c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING", ("wf.a", "wf.a"))
        store._exec(c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, finished_at, inputs_json, workspace, initiator, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (run_id, "wf.a", "1.0.0", "succeeded", _iso(started), _iso(finished),
             '{"chain": "%s"}' % tenant, "/tmp", "t", tenant))
        store._exec(c,
            "INSERT INTO run_steps (run_id, step_id, step_type, status, started_at, tenant_id) "
            "VALUES (?,?,?,?,?, 'frt')", (run_id, "s1", "worker", "succeeded", _iso(started)))


@pytest.fixture
def store(pg_store):
    """Real ``PgStore`` on an isolated cloned PG DB (was: per-test SQLite file)."""
    return pg_store


def test_rollup_writes_snapshot_rows(store):
    _seed(store, run_id="r1", tenant="fptshop",
          started=_START + timedelta(hours=2), finished=_START + timedelta(hours=2, minutes=5))
    n = rollup.rollup_period(store, tenant_id="fptshop",
                             period_start=_START, period_end=_END)
    assert n > 0
    with store._conn() as c:
        rows = store._fetchall(c,
            "SELECT metric_name, metric_value FROM business_outcomes "
            "WHERE tenant_id = ? AND metric_name = ?", ("fptshop", "automation_rate"))
    assert len(rows) == 1
    assert dict(rows[0])["metric_value"] == pytest.approx(1.0)


def test_rollup_is_idempotent(store):
    _seed(store, run_id="r1", tenant="fptshop",
          started=_START + timedelta(hours=1), finished=_START + timedelta(hours=1, minutes=3))
    rollup.rollup_period(store, tenant_id="fptshop", period_start=_START, period_end=_END)
    rollup.rollup_period(store, tenant_id="fptshop", period_start=_START, period_end=_END)
    with store._conn() as c:
        rows = store._fetchall(c,
            "SELECT metric_name FROM business_outcomes "
            "WHERE tenant_id = ? AND metric_name = ? AND period_start = ?",
            ("fptshop", "automation_rate", _iso(_START)))
    assert len(rows) == 1  # re-run overwrites, no duplicate


def test_rollup_all_tenants(store):
    _seed(store, run_id="a1", tenant="fptshop",
          started=_START + timedelta(hours=1), finished=_START + timedelta(hours=1, minutes=2))
    _seed(store, run_id="b1", tenant="long_chau",
          started=_START + timedelta(hours=1), finished=_START + timedelta(hours=1, minutes=2))
    result = rollup.rollup_all_tenants(store, period_start=_START, period_end=_END)
    assert set(result.keys()) == {"fptshop", "long_chau"}
    assert all(v > 0 for v in result.values())


def test_closed_period_day():
    now = datetime(2026, 5, 31, 9, 30, tzinfo=rollup._TZ)
    start, end = rollup._closed_period("day", now=now)
    assert start.date().isoformat() == "2026-05-30"
    assert end.date().isoformat() == "2026-05-31"
