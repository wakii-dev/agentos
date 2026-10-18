"""Harness-hardening D6 (plan: docs/plans/harness-hardening-2026-06-19.html) — the
ORPHAN-SCHEDULE operability probe: deleting a workflow leaves ZERO live schedules,
and a scheduled fire whose workflow was deleted SELF-HEALS instead of storming.

Why this exists (the harness gap it closes)
--------------------------------------------
The deployed cluster accumulated ≥6 orphan Temporal schedules (workflow deleted /
never persisted) that kept firing ``ScheduledRunWorkflow`` since 2026-06-15 —
each fire FK-violated ``runs_workflow_id_fkey`` (attempt 3439) / hit "def not
found" (attempt 3592) and, under the old retry policy, retried FOREVER → worker
drain → real user runs starved. No test exercised delete→unschedule or the
orphan-fire self-heal. This probe does both, end-to-end on real PG:

  • D3/D6 — DELETE → UNSCHEDULE: create + publish + schedule + delete a workflow through the
    REAL product routes (``create_workflow`` / ``publish_workflow`` / ``create_schedule`` /
    ``delete_workflow``). After delete: the live Temporal schedule is deleted (by its
    stored id) AND the ``workflow_schedules`` row is gone — zero live schedules for
    the workflow.
  • D1/D2/D6 — SELF-HEAL on fire: the REAL ``create_scheduled_run`` activity, run on
    real PG against a MISSING workflow, REAPS its deterministic schedule
    (``sched_<wid>``) via the REAL reaper, raises a NON-RETRYABLE ``WorkflowNotFound``
    (fail once, not 3439×), and mints NO run row (the FK insert is avoided).

Temporal env note (Context7-verified, Temporal Python SDK 1.27): the time-skipping
test server (``WorkflowEnvironment.start_time_skipping``) hosts workflow EXECUTION
+ time-skipping but has NO Schedule service, so a full schedule lifecycle cannot be
driven on it. Per the plan's documented fallback we assert the invariant on REAL
PostgreSQL (``proof_store``) with a MOCKED Temporal client — the same pattern the
sibling unit tests (``test_delete_workflow_unschedule`` / ``test_orphan_schedule_
reaper``) use, but here through the REAL create→schedule→delete routes and the REAL
``create_scheduled_run`` + reaper. No commit/push; no sqlite.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from temporalio.exceptions import ApplicationError

from services.tests._workflow_owner_support import give_workflow_an_owner

pytestmark = pytest.mark.integration

_TENANT = "fptshop"


def _principal(tenant_id: str = _TENANT):
    from services.api.auth import Principal
    return Principal(
        username="orphan.tester", email="orphan@local", name="Orphan Tester",
        roles=["platform.admin"], groups=["platform.admin"], tenant_id=tenant_id)


def _mock_temporal_client():
    """A mock Temporal client whose schedule handle exposes awaitable
    ``delete()``/``create_schedule()`` (the time-skipping test server has no
    Schedule service — see module docstring)."""
    handle = MagicMock()
    handle.delete = AsyncMock()
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    client.create_schedule = AsyncMock()
    return client, handle


@pytest.mark.asyncio
async def test_proof_delete_workflow_leaves_zero_live_schedules(monkeypatch, proof_store):
    """D3/D6: create → schedule → delete via the REAL routes on real PG. After delete,
    the live Temporal schedule is deleted by its stored id AND the workflow_schedules
    row is removed — zero live schedules remain for the workflow (no orphan)."""
    from services.api import routes_workflows as rw
    from services.api.routes_workflows import (
        ScheduleCreateBody, WorkflowCreateBody, create_schedule, create_workflow,
        delete_workflow, publish_workflow,
    )

    # Routes read the app store + a module-level Temporal client wrapper — point both
    # at the isolated PG clone / a mock (the time-skipping env can't host Schedules).
    monkeypatch.setattr(rw, "_get_store", lambda: proof_store)
    client, handle = _mock_temporal_client()
    monkeypatch.setattr(rw, "_get_temporal_client", AsyncMock(return_value=client))

    p = _principal()

    # CREATE + SCHEDULE the workflow the way the product does (NO seed).
    created = await create_workflow(
        WorkflowCreateBody(
            name="Proof Orphan WF", domain="finance",
            definition={"steps": [{"id": "n1", "type": "noop", "depends_on": []}]}),
        p)
    wf_id = created["id"]
    # O-7 (spec v3-teach-byot, handoff v3-teach-byot-byot-done.md IR-3): publish now
    # refuses a process with no owning digital employee, and the product assigns that
    # owner at activation (POST /teach/{sid}/activate — required worker_id). This
    # probe is about delete→unschedule, so it stands in for that writer rather than
    # re-proving the gate (pinned in test_workflow_lifecycle_api.py).
    give_workflow_an_owner(proof_store, wf_id)
    await publish_workflow(wf_id, p)

    sched = await create_schedule(
        wf_id, ScheduleCreateBody(cron_expression="0 8 * * *", enabled=True), p)
    tsid = sched["temporal_schedule_id"]
    assert tsid, f"create_schedule minted no Temporal schedule id: {sched}"
    # The live Temporal schedule was actually created by the route.
    client.create_schedule.assert_awaited_once()

    # The schedule row exists in real PG before the delete.
    with proof_store._conn() as c:
        n_before = dict(proof_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_schedules WHERE workflow_id=?",
            (wf_id,)))["n"]
    assert n_before == 1, "create_schedule did not persist a workflow_schedules row"

    # DELETE the workflow via the real delete path (D3).
    result = await delete_workflow(wf_id, p)
    assert result["status"] == "archived", result

    # (1) the live Temporal schedule was deleted by its STORED id → no live schedule
    #     remains for the workflow (the orphan-fire source is removed at delete time).
    client.get_schedule_handle.assert_called_once_with(tsid)
    handle.delete.assert_awaited_once_with()
    # (2) the workflow_schedules row is gone — zero schedule rows for the workflow.
    with proof_store._conn() as c:
        n_after = dict(proof_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_schedules WHERE workflow_id=?",
            (wf_id,)))["n"]
    assert n_after == 0, "delete_workflow left an orphan workflow_schedules row"


@pytest.mark.asyncio
async def test_proof_orphan_fire_self_heals_via_reaper(monkeypatch, proof_store):
    """D1/D2/D6: a scheduled fire whose workflow was DELETED self-heals. The REAL
    ``create_scheduled_run`` activity on real PG detects the missing workflow, REAPS
    its deterministic schedule (``sched_<wid>``) via the REAL reaper, raises a
    NON-RETRYABLE ``WorkflowNotFound`` (fail once — not the 3439× FK storm), and mints
    NO run row."""
    from services.runtime import workflow as wf

    missing_id = "wf_orphan_d6_missing"
    # This fresh clone has no such workflow; assert the absence explicitly.
    with proof_store._conn() as c:
        proof_store._exec(c, "DELETE FROM workflows WHERE id=?", (missing_id,))

    # The REAL reaper connects its OWN client via temporalio.client.Client.connect.
    # Set a host (read live by get_temporal_host) + mock the connect so the reaper
    # actually runs and we can capture the deleted schedule id.
    monkeypatch.setenv("AGENTOS_TEMPORAL_HOST", "localhost:7233")
    handle = MagicMock()
    handle.delete = AsyncMock()
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    monkeypatch.setattr(
        "temporalio.client.Client.connect", AsyncMock(return_value=client))

    # The REAL activity body (reads AGENTOS_DB_URL → this clone) finds no workflow.
    with pytest.raises(ApplicationError) as ei:
        await wf.create_scheduled_run(missing_id, {"department_scope": ["finance"]})
    exc = ei.value

    # (1) typed + NON-RETRYABLE WorkflowNotFound — NOT a psycopg FK error, fail once.
    assert exc.type == "WorkflowNotFound", exc.type
    assert exc.non_retryable is True, (
        "a missing workflow must fail once (non-retryable), not storm 3439×")

    # (2) the reaper deleted the DETERMINISTIC sched_<wid> so the orphan never fires
    #     again (self-heal: one more fire, then silence).
    client.get_schedule_handle.assert_called_once_with(f"sched_{missing_id}")
    handle.delete.assert_awaited_once_with()

    # (3) NO phantom run row was minted (the runs_workflow_id_fkey insert was avoided).
    with proof_store._conn() as c:
        n = dict(proof_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM runs WHERE workflow_id=?", (missing_id,)))["n"]
    assert n == 0, f"orphan fire minted a run row (FK storm): {n}"
