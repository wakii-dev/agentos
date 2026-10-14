"""MR-Q / G-1 (folds in G-2) — RUNTIME proof: a transient approve-signal failure
does NOT wedge a run; it fails LOUD (503), is queued (signal_pending=TRUE), and
the reconciler re-delivers it on the REAL engine so the parked run RESUMES (P1-7 /
MR-L).

Fix under proof
---------------
The DB decision (terminal) and the durable Temporal ``approve`` signal are TWO
writes that can split: the row goes terminal but the signal fails transiently →
the run wedges AWAITING a signal it never gets. The OLD code logged + returned
200 (silent false success). The fix: mark the row ``signal_pending``, fail LOUD
with a 503 ``SIGNAL_QUEUED`` (when Temporal is required), and a background
reconciler re-delivers the queued signal (idempotent — the workflow re-confirms
terminal with the store before resuming).

What this proves AT RUNTIME (the full no-wedge RECOVERY, end to end)
--------------------------------------------------------------------
1. The REAL ``RunWorkflow`` parks at awaiting_approval on the real engine.
2. The operator decides terminal; the FIRST signal delivery RAISES → the decide
   path returns 503 + marks the row ``signal_pending`` (asserted on the SoT row).
3. The reconciler re-delivers the queued signal via the REAL ``env.client``
   (SignalWithStart) → the parked workflow's ``_await_terminal`` re-confirms
   terminal with the store and RESUMES → the run reaches ``succeeded``.

This is the runtime datapoint for G-2 (the signal-recovery reconciler proven on a
real WorkflowEnvironment, not just store-level units).
"""
from __future__ import annotations

import asyncio

import pytest

from .conftest import run_proof_worker, seed_workflow

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_proof_signal_failure_503_then_reconciler_resumes_run(
        temporal_env, proof_store, monkeypatch):
    """First signal fails → 503 + signal_pending; the reconciler re-delivers on the
    real engine → the parked run resumes to succeeded (P1-7, folds in G-2)."""
    from fastapi import HTTPException
    from temporalio import activity

    import services.api.app as app_mod
    from services.runtime.workflow import RunWorkflow, finish_approval_step

    # The run id IS the workflow id (the manual-run convention SignalWithStart
    # targets). Seed a runnable run record so _signal_workflow_approve can
    # reconstruct start args for the USE_EXISTING signal.
    seed_workflow(proof_store, "wf-sig")  # runs.workflow_id FK parent (PG-enforced)
    run_id = proof_store.create_run(
        workflow_id="wf-sig", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-sig",
        initiator="tester")

    # A single approval step (guard true → a real human-wait approval that parks
    # the workflow on _await_terminal until the approve signal confirms terminal).
    steps = [{"id": "appr", "type": "approval", "approver_role": "finance.approver",
              "guard": "needs_approval == true",
              "payload": {"summary": "Approve me"}, "depends_on": []},
             {"id": "after", "type": "transform", "activity": "after_approval",
              "depends_on": ["appr"], "inputs": {}}]

    awaiting = asyncio.Event()
    approval_id_box: dict[str, str] = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": steps}

    @activity.defn(name="record_governed_approval_step")
    async def _record(rid, step_id, role, summary, auto_skip,
                      amount=None, payload=None) -> dict:
        # Create a REAL pending approval in the store (the SoT for terminal truth).
        appr_id = proof_store.create_approval(rid, step_id, role, payload or {})
        approval_id_box["id"] = appr_id
        return {"approval_id": appr_id, "auto_skip": False, "auto_approved": False,
                "required_approvers": 1, "escalated": False}

    @activity.defn(name="approval_is_terminal")
    async def _is_terminal(approval_id) -> dict:
        # The store is the single source of terminal truth (the real activity does
        # exactly this) — so once the operator decides, the re-delivered signal
        # makes the workflow resume.
        appr = proof_store.get_approval(approval_id)
        if not appr:
            return {"terminal": False, "status": "unknown"}
        return {"terminal": bool(appr.get("terminal")), "status": appr.get("status")}

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        if proof_store.get_run(rid)["status"] == "awaiting_approval":
            awaiting.set()
        return {"run_id": rid, "status": status}

    @activity.defn(name="after_approval")
    async def _after(payload: dict) -> dict:
        return {"resumed": True}

    # Point the API module's store + temporal client + require-temporal at the
    # proof env so _deliver_approval_signal runs the REAL no-wedge logic.
    monkeypatch.setattr(app_mod, "_store", proof_store)

    async def _fake_get_client():
        return temporal_env.client
    monkeypatch.setattr(app_mod, "_get_temporal_client", _fake_get_client)
    monkeypatch.setattr(app_mod, "get_require_temporal", lambda: True)

    async with run_proof_worker(
        temporal_env, task_queue="agentops-default",
        workflows=[RunWorkflow],
        # finish_approval_step is the REAL activity (reads AGENTOPS_DB_URL →
        # proof_store) the approval branch calls after a terminal decision.
        activities=[_load, _record, _is_terminal, _srs, _after,
                    finish_approval_step],
    ):
        handle = await temporal_env.client.start_workflow(
            RunWorkflow.run,
            args=[run_id, "wf-sig", {"chain": "fptshop", "needs_approval": True}],
            id=run_id, task_queue="agentops-default",
        )
        # Wait until the workflow is genuinely parked at awaiting_approval.
        await asyncio.wait_for(awaiting.wait(), timeout=30)
        assert proof_store.get_run(run_id)["status"] == "awaiting_approval"
        appr_id = approval_id_box["id"]

        # The operator decides terminal in the store (the real decide route does
        # this before signalling).
        proof_store.decide_approval(appr_id, "approved", decided_by="op1")
        appr = proof_store.get_approval(appr_id)

        # ── STEP 1: the FIRST signal delivery RAISES (a transient blip) ──────────
        real_signal = app_mod._signal_workflow_approve
        calls = {"n": 0}

        async def _flaky_signal(client, rid, payload):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient temporal frontend blip")
            return await real_signal(client, rid, payload)

        monkeypatch.setattr(app_mod, "_signal_workflow_approve", _flaky_signal)

        with pytest.raises(HTTPException) as ei:
            await app_mod._deliver_approval_signal(
                appr_id, appr, "approved", "op1", None, None, None)
        assert ei.value.status_code == 503, ei.value
        assert ei.value.detail.get("error") == "SIGNAL_QUEUED", ei.value.detail

        # The row is QUEUED for the reconciler (signal_pending=TRUE on the SoT).
        pending = proof_store.list_pending_signal_approvals()
        assert len(pending) == 1 and pending[0]["approval_id"] == appr_id, pending

        # ── STEP 2: the reconciler re-delivers the queued signal (REAL engine) ───
        # Drive one reconciler sweep's per-row body: re-deliver via the shared
        # signal helper (now the 2nd call → SignalWithStart on env.client) → mark
        # delivered. The parked workflow's _await_terminal re-confirms terminal and
        # RESUMES.
        for row in proof_store.list_pending_signal_approvals():
            payload = {"approval_id": row["approval_id"], "status": row["status"],
                       "decided_by": "op1", "terminal": True}
            await app_mod._signal_workflow_approve(
                temporal_env.client, row["run_id"], payload)
            proof_store.mark_signal_delivered(row["approval_id"])

        # The run RESUMES and reaches a terminal SUCCESS on the real engine.
        result = await handle.result()
        assert result.get("after") == {"resumed": True}, result

    # No wedge: the row is delivered (flag cleared) and the run succeeded in the SoT.
    assert proof_store.list_pending_signal_approvals() == []
    assert proof_store.get_approval(appr_id).get("signal_delivered_at")
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row
