"""R-10 / R-14 (teams-unified-flow Lane G2) — RUNTIME proof: the operator
KILL-SWITCH force-serializes the parallel frontier WITHOUT breaking determinism.

Fix under proof
---------------
``workflow._run_frontier`` accepts ``parallel_enabled`` (frozen onto the loaded def
as ``_parallel_frontier_enabled`` by ``load_workflow_def``, mirroring
``_fetch_task_queue``). When False, the parallelizable batch's coroutines are
awaited ONE AT A TIME in array order instead of via ``asyncio.gather`` — an operator
throttle. Because gather itself issues child commands in start order (== array
order), serializing produces an IDENTICAL command stream, so replay stays
byte-identical and NO ``workflow.patched`` gate is needed.

What this proves AT RUNTIME
---------------------------
Two no-dep producers that would OVERLAP under gather (test_proof_parallel) are here
run with the flag OFF and assert SEQUENTIAL execution: producer B's activity body
observes that producer A has ALREADY COMPLETED before B starts (and vice-versa is
impossible) — only true if the frontier dispatched them one-at-a-time. The fan-in
sink still merges both real outputs, proving the serialized run is otherwise
identical to the parallel one (same outputs, same SoT success).
"""
from __future__ import annotations

import pytest

from .conftest import run_proof_worker, seed_workflow

pytestmark = pytest.mark.integration


def _overlap_steps() -> list[dict]:
    """Two independent producers (one frontier batch) + a fan-in sink."""
    return [
        {"id": "prod_a", "type": "transform", "activity": "ks_a",
         "depends_on": [], "inputs": {}},
        {"id": "prod_b", "type": "transform", "activity": "ks_b",
         "depends_on": [], "inputs": {}},
        {"id": "sink", "type": "transform", "activity": "ks_sink",
         "depends_on": ["prod_a", "prod_b"],
         "inputs": {"a": "${prod_a.ok}", "b": "${prod_b.ok}"}},
    ]


@pytest.mark.asyncio
async def test_kill_switch_serializes_parallel_batch(temporal_env, proof_store):
    """Flag OFF → the two producers run SEQUENTIALLY (B sees A already done), and the
    run still SUCCEEDS in the SoT with both outputs merged — serialization is a
    throttle, not a behaviour change."""
    from temporalio import activity
    from services.runtime.workflow import RunWorkflow

    seed_workflow(proof_store, "wf-ks")
    run_id = proof_store.create_run(
        workflow_id="wf-ks", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-ks", initiator="tester")

    # Shared, in-process completion ledger (activities run in-process in the test
    # env). Each producer records whether its peer had ALREADY finished when it began.
    done: set[str] = set()
    observed: dict[str, bool] = {}

    async def _producer(which: str, peer: str) -> dict:
        observed[which] = peer in done  # was the peer already complete when I started?
        done.add(which)
        return {"ok": which}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # Freeze the KILL-SWITCH OFF onto the loaded def, exactly as the real
        # ``load_workflow_def`` activity stamps ``get_parallel_frontier_enabled()``.
        return {"id": workflow_def_id, "steps": _overlap_steps(),
                "_parallel_frontier_enabled": False}

    @activity.defn(name="ks_a")
    async def _ka(payload: dict) -> dict:
        return await _producer("a", "b")

    @activity.defn(name="ks_b")
    async def _kb(payload: dict) -> dict:
        return await _producer("b", "a")

    @activity.defn(name="ks_sink")
    async def _sink(payload: dict) -> dict:
        return {"merged": f"{payload.get('a')}+{payload.get('b')}"}

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    async with run_proof_worker(
        temporal_env, task_queue="tq-ks",
        workflows=[RunWorkflow],
        activities=[_load, _ka, _kb, _sink, _srs],
        # Even though the worker COULD run both at once, the kill-switch must keep
        # them sequential — so the slack here would only HELP a parallel bug surface.
        max_concurrent_activities=4,
    ):
        result = await temporal_env.client.execute_workflow(
            RunWorkflow.run, args=[run_id, "wf-ks", {"chain": "fptshop"}],
            id=run_id, task_queue="tq-ks",
        )

    # SEQUENTIAL: the producer that ran SECOND observed its peer already done; the
    # one that ran FIRST observed it NOT done. Exactly one of each → no overlap.
    assert observed.get("a") != observed.get("b"), observed
    assert sorted(observed.values()) == [False, True], observed
    # Determinism: the frontier runs the LOWER array-index step first → prod_a, so
    # prod_a started first (peer not done) and prod_b saw prod_a done.
    assert observed["a"] is False and observed["b"] is True, observed

    # Otherwise identical to the parallel run: both outputs present, sink merged.
    assert result["prod_a"] == {"ok": "a"}, result
    assert result["prod_b"] == {"ok": "b"}, result
    assert result["sink"]["merged"] == "a+b", result

    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row
