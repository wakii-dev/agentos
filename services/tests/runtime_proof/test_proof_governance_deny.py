"""MR-Q / G-1 — RUNTIME proof: a governance_gate whose policy DENIES ends the run
FAILED (non-retryable) AND persists a real ``policy_decisions`` row — NOT a green
pass (P1-2 / MR-H + MR-E).

Fix under proof
---------------
A ``governance_gate`` step used to fall through the workflow body's GENERIC
branch → dispatch ``policy_evaluate`` which only RECORDED the decision; the run
PROCEEDED regardless of effect=deny (safety relied on a following approval). And
the OLD ``policy_decisions`` write was SQLite-only with wrong columns → on
Postgres it raised and a bare ``except`` SWALLOWED it, so NO row ever persisted on
prod (the fail-OPEN hole). The fix makes the gate SELF-ENFORCING (deny → typed
non-retryable ApplicationError → the run is FAILED) and persists a real
``policy_decisions`` row keyed on the deterministic invocation_id.

What this proves AT RUNTIME
---------------------------
The REAL ``RunWorkflow`` body runs a ``governance_gate`` step through the REAL
``governance_decide`` activity against a DENY policy (a temp policies dir). The
run ends FAILED in the SoT with a GOVERNANCE_DENIED reason, the protected
downstream step NEVER ran, and a real ``policy_decisions`` row (effect='deny') is
persisted. Not a silent green.
"""
from __future__ import annotations

import json

import pytest

from .conftest import run_proof_worker, seed_workflow

pytestmark = pytest.mark.integration


def _write_deny_policy(tmp_path, action: str) -> str:
    """Write a DENY policy JSON the PolicyEngine resolves for ``action``."""
    policies_dir = tmp_path / "policies"
    policies_dir.mkdir(parents=True, exist_ok=True)
    (policies_dir / "deny_proof.json").write_text(json.dumps({
        "name": "deny_proof_v1",
        "version": "1.0.0",
        "action": action,
        "effect": "deny",
        "required_human_role": "finance.tax_lead",
        "description": "Proof policy: deny the protected action.",
        "conditions": [],
    }), encoding="utf-8")
    return str(policies_dir)


@pytest.mark.asyncio
async def test_proof_governance_deny_fails_run_and_persists_decision(
        temporal_env, proof_store, tmp_path, monkeypatch):
    """A denying governance_gate → run FAILED (non-retryable) + a real
    policy_decisions row; the protected downstream step never runs (P1-2)."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from services.runtime.workflow import RunWorkflow, governance_decide

    action = "resubmit_invoices_proof"
    policies_dir = _write_deny_policy(tmp_path, action)
    # The REAL governance_decide activity resolves get_policies_dir() at call time.
    monkeypatch.setenv("AGENTOPS_POLICIES_DIR", policies_dir)

    seed_workflow(proof_store, "wf-gov")  # runs.workflow_id FK parent (PG-enforced)
    run_id = proof_store.create_run(
        workflow_id="wf-gov", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-gov",
        initiator="tester")

    downstream_ran = {"value": False}

    steps = [
        {"id": "gate", "type": "governance_gate", "depends_on": [],
         "policy": "deny_proof_v1", "action": action, "inputs": {}},
        # The PROTECTED step — it must NOT run when the gate denies.
        {"id": "protected", "type": "transform", "activity": "protected_action",
         "depends_on": ["gate"], "inputs": {}},
    ]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": steps}

    @activity.defn(name="protected_action")
    async def _protected(payload: dict) -> dict:
        downstream_ran["value"] = True
        return {"did": "the protected thing"}

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    async with run_proof_worker(
        temporal_env, task_queue="tq-gov",
        workflows=[RunWorkflow],
        # governance_decide is the REAL activity (policy eval + policy_decisions
        # persistence → proof_store via AGENTOPS_DB_URL).
        activities=[_load, governance_decide, _protected, _srs],
    ):
        with pytest.raises(WorkflowFailureError):
            # The deny raises a non-retryable GOVERNANCE_DENIED → the workflow FAILS.
            await temporal_env.client.execute_workflow(
                RunWorkflow.run,
                args=[run_id, "wf-gov", {"chain": "fptshop"}],
                id=run_id, task_queue="tq-gov",
            )

    # The run ended FAILED in the SoT with a governance reason — not a green pass.
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "failed", row
    assert "GOVERNANCE_DENIED" in (row.get("error") or ""), row

    # The protected downstream step NEVER ran (fail-closed block).
    assert downstream_ran["value"] is False, "protected step ran despite a DENY"

    # A real policy_decisions row was persisted (effect='deny') — the MR-E
    # no-more-silent-no-persist fix.
    with proof_store._conn() as c:
        decisions = proof_store._fetchall(
            c, "SELECT policy_name, effect FROM policy_decisions", ())
    rows = [dict(d) for d in decisions]
    deny_rows = [d for d in rows if d["effect"] == "deny"]
    assert deny_rows, f"no deny policy_decisions row persisted; got {rows}"
    assert deny_rows[0]["policy_name"] == "deny_proof_v1", deny_rows[0]
