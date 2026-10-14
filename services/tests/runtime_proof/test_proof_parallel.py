"""MR-Q / G-1 — RUNTIME proof: the frontier scheduler runs independent steps with
TRUE intra-run parallelism (P1-3 / MR-N).

Fix under proof
---------------
The Temporal ``RunWorkflow`` body used to execute steps in a LINEAR loop (array
order). MR-N added the gated ``intra-run-parallel-frontier-v1`` scheduler:
independent producers on the ``depends_on`` frontier run CONCURRENTLY
(``asyncio.gather``) and a fan-in consumer runs only AFTER all its producers.

What this proves AT RUNTIME (true OVERLAP, not just reorder)
------------------------------------------------------------
Two no-dep producers each RENDEZVOUS — producer A blocks until B has started and
vice-versa — so the run can ONLY complete if the frontier dispatched them
CONCURRENTLY. A linearized scheduler would deadlock the first producer until its
activity timeout. The successful fan-in merge proves genuine overlap on the REAL
engine. (Mirrors test_temporal_dag_order_divergence.py Part 3, re-stated in the
proof harness as the canonical P1-3 runtime datapoint.)
"""
from __future__ import annotations

import asyncio

import pytest

from .conftest import run_proof_worker, seed_workflow

pytestmark = pytest.mark.integration


def _overlap_steps() -> list[dict]:
    """Two independent producers (no deps → one parallel frontier batch) + a sink
    that fans them in. The producers' activities implement the rendezvous; the sink
    proves the run completed."""
    return [
        {"id": "prod_a", "type": "transform", "activity": "rendezvous_a",
         "depends_on": [], "inputs": {}},
        {"id": "prod_b", "type": "transform", "activity": "rendezvous_b",
         "depends_on": [], "inputs": {}},
        {"id": "sink", "type": "transform", "activity": "sink_merge",
         "depends_on": ["prod_a", "prod_b"],
         "inputs": {"a": "${prod_a.ok}", "b": "${prod_b.ok}"}},
    ]


@pytest.mark.asyncio
async def test_proof_frontier_true_intra_run_parallelism(temporal_env, proof_store):
    """Two producers complete ONLY if dispatched concurrently → the run SUCCEEDS in
    the SoT, proving true intra-run parallelism (P1-3)."""
    from temporalio import activity
    from services.runtime.workflow import RunWorkflow

    seed_workflow(proof_store, "wf-par")  # runs.workflow_id FK parent (PG-enforced)
    run_id = proof_store.create_run(
        workflow_id="wf-par", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-par", initiator="tester")

    started = {"a": asyncio.Event(), "b": asyncio.Event()}

    async def _rendezvous(which: str, other: str) -> dict:
        started[which].set()
        try:
            # Only resolvable if BOTH producers run concurrently.
            await asyncio.wait_for(started[other].wait(), timeout=10.0)
        except asyncio.TimeoutError:
            raise RuntimeError(
                f"producer {which} timed out waiting for {other} — NOT concurrent")
        return {"ok": which}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": _overlap_steps()}

    @activity.defn(name="rendezvous_a")
    async def _ra(payload: dict) -> dict:
        return await _rendezvous("a", "b")

    @activity.defn(name="rendezvous_b")
    async def _rb(payload: dict) -> dict:
        return await _rendezvous("b", "a")

    @activity.defn(name="sink_merge")
    async def _sink(payload: dict) -> dict:
        return {"merged": f"{payload.get('a')}+{payload.get('b')}"}

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    async with run_proof_worker(
        temporal_env, task_queue="tq-par",
        workflows=[RunWorkflow],
        activities=[_load, _ra, _rb, _sink, _srs],
        # BOTH producer activities must be allowed to run at once for the rendezvous.
        max_concurrent_activities=4,
    ):
        result = await temporal_env.client.execute_workflow(
            RunWorkflow.run, args=[run_id, "wf-par", {"chain": "fptshop"}],
            id=run_id, task_queue="tq-par",
        )

    # Both rendezvous completed → the producers OVERLAPPED in time; the sink merged
    # their real outputs.
    assert result["prod_a"] == {"ok": "a"}, result
    assert result["prod_b"] == {"ok": "b"}, result
    assert result["sink"]["merged"] == "a+b", result

    # The run reached SUCCESS in the SoT (the parallel batch ran to completion).
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row
