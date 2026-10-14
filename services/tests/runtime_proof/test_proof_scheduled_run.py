"""MR-Q / G-1 — RUNTIME proof: the scheduled (cron) bootstrap leaves a real,
tenant-stamped audit trail (P0-2 + P0-3 + Hazard-1).

Fix under proof
---------------
A Temporal Schedule fires WITHOUT a ``run_id``; the OLD activate_flow started
``RunWorkflow`` with ``args=[payload]`` (one dict) against the 3-arg
``RunWorkflow.run(run_id, workflow_def_id, inputs)`` — an ARITY MISMATCH, and NO
``runs`` row was ever created. A fired scheduled run was malformed AND invisible
(no ``list_runs`` row, no tenant stamp, no audit).

``ScheduledRunWorkflow`` (the fix) runs a real ``create_scheduled_run`` activity
that mints a VISIBLE, tenant-stamped ``runs`` row (tenant inherited from
``workflows.tenant_id``) then starts ``RunWorkflow`` with the CORRECT 3-arg arity.

What this proves AT RUNTIME
---------------------------
Firing ``ScheduledRunWorkflow`` TWICE on a real time-skipping
``WorkflowEnvironment`` (the REAL bootstrap body + the REAL
``create_scheduled_run`` activity) leaves TWO DISTINCT ``runs`` rows in the SoT —
each with ``runs.tenant_id`` resolved from the owning ``workflows.tenant_id`` —
visible via ``store.list_runs``. The cron trail is real, not an in-memory dict.
"""
from __future__ import annotations

import pytest

from .conftest import run_proof_worker, seed_workflow

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_proof_scheduled_run_two_firings_two_tenant_stamped_rows(
        temporal_env, proof_store):
    """Fire ``ScheduledRunWorkflow`` TWICE → TWO distinct ``runs`` rows, each
    tenant-stamped from the owning ``workflows.tenant_id`` (= ``inputs['chain']``),
    both visible in ``store.list_runs`` — the cron audit trail (P0-2/P0-3)."""
    from temporalio import activity
    from services.runtime.workflow import (
        RunWorkflow, ScheduledRunWorkflow, create_scheduled_run,
    )

    wf_id = "wf-sched-proof"
    tenant = "fptshop"
    seed_workflow(proof_store, wf_id, tenant_id=tenant)

    # The child RunWorkflow needs a load_workflow_def + set_run_status it can run
    # against (the noop step + the terminal success write). The bootstrap detaches
    # the child (ParentClosePolicy.ABANDON), so we just let it run to completion.
    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id,
                "steps": [{"id": "noop1", "type": "noop", "depends_on": []}]}

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        # Drive the REAL guarded store write so the run row reflects completion.
        proof_store.set_run_status(run_id, status, outputs=outputs, error=error)
        return {"run_id": run_id, "status": status}

    fired_run_ids: list[str] = []
    async with run_proof_worker(
        temporal_env, task_queue="agentops-default",
        workflows=[ScheduledRunWorkflow, RunWorkflow],
        # create_scheduled_run is the REAL activity (DB I/O → proof_store via
        # AGENTOPS_DB_URL); load/set are minimal child-run activities.
        activities=[create_scheduled_run, _load, _srs],
    ):
        for i in range(2):
            out = await temporal_env.client.execute_workflow(
                ScheduledRunWorkflow.run,
                args=[wf_id, {"department_scope": "finance"}],
                id=f"sched-boot-{i}", task_queue="agentops-default",
            )
            fired_run_ids.append(out["run_id"])

    # TWO firings → TWO DISTINCT runs rows (no malformed/invisible run).
    assert len(set(fired_run_ids)) == 2, fired_run_ids

    # Both rows are real, persisted, and TENANT-STAMPED from the owning workflow.
    for rid in fired_run_ids:
        row = proof_store.get_run(rid)
        assert row is not None, f"scheduled run {rid} has no runs row"
        assert row["tenant_id"] == tenant, (
            f"run {rid} tenant_id={row['tenant_id']!r}, expected {tenant!r}")
        assert row["initiator"] == "scheduler", row
        # The run.created audit row exists (the cron firing is auditable).
        created = [e for e in proof_store.list_audit_for_run(rid)
                   if e["event_type"] == "run.created"]
        assert created, f"run {rid} missing run.created audit"

    # Both are visible in the tenant-scoped list (the operator can SEE the cron
    # runs — they are not invisible).
    items, total = proof_store.list_runs(page=1, page_size=50, tenant_id=tenant)
    listed_ids = {r["run_id"] for r in items}
    for rid in fired_run_ids:
        assert rid in listed_ids, (
            f"scheduled run {rid} not visible in tenant-scoped list_runs")
    assert total >= 2
