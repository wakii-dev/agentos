"""MR-Q / G-1 — RUNTIME proof: a 4-step ``ai_generated`` team runs to SUCCESS on
the REAL Temporal engine and writes REAL ``worker_invocations`` + run-output rows
(P0-1).

Fix under proof
---------------
An AI-authored (``ai_generated``) team node used to fall through the Temporal
workflow body's GENERIC branch and dispatch an activity named after the bare node
id (unregistered) → "Activity task failed". So an LLM-composed team — the whole
point of the product — could not run on prod. The fix routes every
``ai_generated`` step through the dedicated ``run_skill_spec`` activity, which
calls the SAME shared executor (``execute_skill_spec_step``) the dev engine uses
→ parity, and persists the real ``worker_invocations`` row the run-page Worker Work
diagram reads.

The live usecase6 k8s success is the canonical datapoint; this replicates the
engine assertion IN-ENV: drive the REAL ``RunWorkflow`` body + the REAL
``run_skill_spec`` activity over a 4-node ai_generated chain on a time-skipping
``WorkflowEnvironment`` and assert (a) the run reaches SUCCESS with the terminal
output, and (b) FOUR ``worker_invocations`` rows — one per node, keyed on the REAL
node id, status ``succeeded`` with a non-NULL ``output_json``.
"""
from __future__ import annotations

import pytest

from services.tests._inline_rows import inline_rows

from .conftest import run_proof_worker, seed_workers, seed_workflow

pytestmark = pytest.mark.integration


def _skill_spec(skill_id: str) -> dict:
    """A minimal VALID ``ai_generated`` worker spec: a transform that derives a
    boolean ``flag`` column from the input table (pure, deterministic, no LLM /
    network) — so the interpreter produces a real, re-readable output."""
    return {
        "skill_id": skill_id,
        "name": f"Worker {skill_id}",
        "version": 1,
        "skill_type": "transform",
        "inputs": [{"name": "rows", "type": "table", "source": "const"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [{
            "id": "op_0", "kind": "transform", "input_ref": "rows",
            "params": {"rules": [
                {"type": "derive", "field": "flag", "value": "expr: amount > 100"},
            ]},
        }],
    }


def _four_step_ai_team() -> list[dict]:
    """A 4-node ai_generated CHAIN: n1 → n2 → n3 → n4. n1 reads the run's seed
    table; each downstream node reads the prior node's ``clean`` output (a real
    ${ref} data-flow across the depends_on frontier on the prod engine)."""
    steps = []
    for i in range(1, 5):
        nid = f"n{i}"
        if i == 1:
            inputs = {"rows": "${seed_rows}"}
            depends = []
        else:
            inputs = {"rows": f"${{n{i-1}.clean}}"}
            depends = [f"n{i-1}"]
        steps.append({
            "id": nid, "type": "ai_generated", "depends_on": depends,
            "inputs": inputs,
            "config": {"skill_spec": _skill_spec(f"worker_{nid}")},
        })
    return steps


@pytest.mark.asyncio
async def test_proof_four_step_ai_generated_team_succeeds_on_real_engine(
        temporal_env, proof_store):
    """A 4-step ai_generated team runs to SUCCESS on the REAL engine via the REAL
    ``run_skill_spec`` activity and leaves 4 real ``worker_invocations`` rows + a
    real run output (P0-1)."""
    from temporalio import activity
    from services.runtime.workflow import RunWorkflow, run_skill_spec

    seed_workflow(proof_store, "wf-ai")  # runs.workflow_id FK parent (PG-enforced)
    seed_workers(proof_store, [f"worker_n{i}" for i in range(1, 5)])  # worker_invocations FK
    run_id = proof_store.create_run(
        workflow_id="wf-ai", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-ai", initiator="tester")
    tenant = "fptshop"

    steps = _four_step_ai_team()
    seed_rows = [{"amount": 50}, {"amount": 150}, {"amount": 250}]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": steps}

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        # Drive the REAL guarded store write — the run row reflects the engine.
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    async with run_proof_worker(
        temporal_env, task_queue="tq-ai",
        workflows=[RunWorkflow],
        # run_skill_spec is the REAL activity (interpreter + worker_invocations
        # persistence → proof_store via AGENTOS_DB_URL).
        activities=[_load, run_skill_spec, _srs],
    ):
        result = await temporal_env.client.execute_workflow(
            RunWorkflow.run,
            args=[run_id, "wf-ai", {"chain": tenant, "seed_rows": seed_rows}],
            id=run_id, task_queue="tq-ai",
        )

    # (a) The run reached SUCCESS in the SoT (not an in-memory dict).
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row
    # The terminal node's output flowed through the whole chain.
    assert "n4" in result, result
    # Read rows via the product consumer door (records or frame-envelope).
    n4_rows = inline_rows(result["n4"]["clean"])
    assert n4_rows, "terminal ai node produced no output rows"
    # The derive ran end-to-end: amount>100 → flag True.
    flags = {r["amount"]: r["flag"] for r in n4_rows}
    assert flags == {50: False, 150: True, 250: True}, flags

    # (b) FOUR real worker_invocations rows — one per node, keyed on the REAL node
    # id, succeeded, with a non-NULL re-readable output_json.
    with proof_store._conn() as c:
        inv = proof_store._fetchall(
            c,
            "SELECT task_id, status, output_json, tenant_id "
            "FROM worker_invocations WHERE run_id=? ORDER BY task_id",
            (run_id,))
    rows = [dict(r) for r in inv]
    node_ids = sorted(r["task_id"] for r in rows)
    assert node_ids == ["n1", "n2", "n3", "n4"], node_ids
    for r in rows:
        assert r["status"] == "succeeded", r
        assert r["output_json"], f"node {r['task_id']} has NULL output_json (P0-5)"
        assert r["tenant_id"] == tenant, r
