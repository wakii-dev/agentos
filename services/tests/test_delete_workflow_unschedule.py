"""Harness-hardening D3 (plan: docs/plans/harness-hardening-2026-06-19.html) —
deleting a workflow UNSCHEDULES its Temporal schedule(s).

Before this change ``delete_workflow`` only set ``status=archived`` — the Temporal
Schedule survived and kept firing ``ScheduledRunWorkflow`` against a workflow that no
longer resolves (the orphan-schedule class draining the worker). Now it deletes the
live Temporal Schedule (best-effort, idempotent) and removes the
``workflow_schedules`` row so zero live schedules remain.

Real PG via ``pg_store`` (the route reads the app store, which we monkeypatch to the
clone); the Temporal client is MOCKED. The route is called directly as a coroutine
with a hand-built Principal (no auth round-trip needed). No commit/push; no sqlite.
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

from services.api.auth import Principal


def _principal(tenant_id: str = "fptshop") -> Principal:
    """A human principal scoped to ``tenant_id`` (the hard isolation boundary that
    ``tenant_of`` reads from the verified token's chain claim)."""
    return Principal(
        username="tester", email="tester@local", name="Tester",
        roles=["platform.admin"], groups=["platform.admin"], tenant_id=tenant_id)


def _seed_workflow(store, wf_id: str, tenant_id: str) -> None:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (wf_id, "WF", "1.0.0", "published", "seed", tenant_id),
        )


def _seed_schedule(store, *, sched_id: str, wf_id: str, temporal_schedule_id) -> None:
    """Seed a workflow_schedules row (mirrors the create_schedule endpoint's INSERT)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflow_schedules "
            "(id, workflow_id, cron_expression, timezone, enabled, default_inputs, "
            "temporal_schedule_id, created_by, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'frt')",
            (sched_id, wf_id, "0 8 * * *", "Asia/Ho_Chi_Minh", True,
             store._json({}), temporal_schedule_id, "seed"),
        )


def _mock_temporal_client():
    """A mock Temporal client whose schedule handle exposes an awaitable delete()."""
    handle = MagicMock()
    handle.delete = AsyncMock()
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    return client, handle


def test_delete_workflow_with_schedule_unschedules_and_removes_row(monkeypatch, pg_store):
    from services.api import routes_workflows as rw

    wf_id = "finance.del_with_sched"
    tsid = "agentos-sched_del1"
    _seed_workflow(pg_store, wf_id, "fptshop")
    _seed_schedule(pg_store, sched_id="sched_del1", wf_id=wf_id, temporal_schedule_id=tsid)

    # Route reads the app store + a module-level Temporal client wrapper — point both
    # at the clone / a mock.
    monkeypatch.setattr(rw, "_get_store", lambda: pg_store)
    client, handle = _mock_temporal_client()
    monkeypatch.setattr(rw, "_get_temporal_client", AsyncMock(return_value=client))

    result = asyncio.run(rw.delete_workflow(wf_id, p=_principal("fptshop")))

    # (1) the workflow is archived (existing behaviour preserved).
    assert result == {"id": wf_id, "status": "archived"}, result
    # (2) the live Temporal Schedule was deleted by its stored id.
    client.get_schedule_handle.assert_called_once_with(tsid)
    handle.delete.assert_awaited_once_with()
    # (3) the workflow_schedules row is gone → zero live schedules for this workflow.
    with pg_store._conn() as c:
        cnt = pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_schedules WHERE workflow_id=?", (wf_id,))
    assert ((dict(cnt).get("n") if cnt else 0) or 0) == 0, "schedule row not removed"
    # And the workflow row itself is archived in the DB.
    with pg_store._conn() as c:
        wrow = pg_store._fetchone(c, "SELECT status FROM workflows WHERE id=?", (wf_id,))
    assert dict(wrow)["status"] == "archived", wrow


def test_delete_workflow_without_schedule_still_archives(monkeypatch, pg_store):
    from services.api import routes_workflows as rw

    wf_id = "finance.del_no_sched"
    _seed_workflow(pg_store, wf_id, "fptshop")

    monkeypatch.setattr(rw, "_get_store", lambda: pg_store)
    # If the route ever touched Temporal with no schedule row it would be a bug; make
    # the client observable so we can assert it is NOT used.
    client, handle = _mock_temporal_client()
    monkeypatch.setattr(rw, "_get_temporal_client", AsyncMock(return_value=client))

    result = asyncio.run(rw.delete_workflow(wf_id, p=_principal("fptshop")))

    assert result == {"id": wf_id, "status": "archived"}, result
    # No schedule rows → the Temporal handle is never looked up (no crash, no orphan).
    client.get_schedule_handle.assert_not_called()
    handle.delete.assert_not_awaited()
    with pg_store._conn() as c:
        wrow = pg_store._fetchone(c, "SELECT status FROM workflows WHERE id=?", (wf_id,))
    assert dict(wrow)["status"] == "archived", wrow


def test_delete_workflow_keeps_schedule_row_when_temporal_delete_fails(monkeypatch, pg_store):
    """Orphan-schedule guard: if deleting the live Temporal Schedule RAISES, the
    ``workflow_schedules`` row is KEPT (not dropped) so a later idempotent archive
    retries — dropping it would strand a live Schedule firing against an archived
    workflow with no DB record left to reconcile from."""
    from services.api import routes_workflows as rw

    wf_id = "finance.del_temporal_fail"
    tsid = "agentos-sched_fail1"
    _seed_workflow(pg_store, wf_id, "fptshop")
    _seed_schedule(pg_store, sched_id="sched_fail1", wf_id=wf_id, temporal_schedule_id=tsid)

    monkeypatch.setattr(rw, "_get_store", lambda: pg_store)
    client, handle = _mock_temporal_client()
    handle.delete = AsyncMock(side_effect=RuntimeError("temporal unavailable"))
    monkeypatch.setattr(rw, "_get_temporal_client", AsyncMock(return_value=client))

    result = asyncio.run(rw.delete_workflow(wf_id, p=_principal("fptshop")))

    # Ordering preserved: the workflow is archived even though schedule cleanup failed.
    assert result == {"id": wf_id, "status": "archived"}, result
    handle.delete.assert_awaited_once_with()
    # The row SURVIVES for idempotent retry (not orphaned-and-forgotten).
    with pg_store._conn() as c:
        cnt = pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_schedules WHERE workflow_id=?", (wf_id,))
    assert ((dict(cnt).get("n") if cnt else 0) or 0) == 1, \
        "schedule row must be kept when the Temporal delete fails (retry, don't orphan)"


def test_delete_workflow_keeps_schedule_row_when_temporal_client_unavailable(monkeypatch, pg_store):
    """If the Temporal client is unavailable, a schedule carrying a live Temporal id is
    KEPT (never dropped-and-orphaned); archive_workflow retries on the next invoke."""
    from services.api import routes_workflows as rw

    wf_id = "finance.del_temporal_none"
    _seed_workflow(pg_store, wf_id, "fptshop")
    _seed_schedule(pg_store, sched_id="sched_none1", wf_id=wf_id,
                   temporal_schedule_id="agentos-sched_none1")

    monkeypatch.setattr(rw, "_get_store", lambda: pg_store)
    monkeypatch.setattr(rw, "_get_temporal_client", AsyncMock(return_value=None))

    result = asyncio.run(rw.delete_workflow(wf_id, p=_principal("fptshop")))

    assert result == {"id": wf_id, "status": "archived"}, result
    with pg_store._conn() as c:
        cnt = pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_schedules WHERE workflow_id=?", (wf_id,))
    assert ((dict(cnt).get("n") if cnt else 0) or 0) == 1, \
        "schedule row must be kept when the Temporal client is unavailable"
