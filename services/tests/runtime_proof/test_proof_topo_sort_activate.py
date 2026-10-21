"""W4 / T-4.4 — RUNTIME proof: the ACTIVATE-TIME topo-sort (``build_workflow_definition``)
alone makes a ``depends_on``-out-of-order team execute in DEPENDENCY ORDER on the REAL
Temporal engine — even under the LEGACY linear loop (the run-time frontier scheduler
FORCED OFF).

Fix under proof (T-4.4)
-----------------------
The Temporal prod engine runs steps in plain array order (``for step in
wf_def["steps"]``) on the legacy linear path; it ignores ``depends_on`` for ordering.
So a fan-in consumer listed BEFORE its producers reads EMPTY upstream vars → corrupt
data (the latent P1 divergence recorded in [[project_temporal_dag_divergence]]).
``build_workflow_definition`` is the single activate-time chokepoint that compiles a
team graph into the runnable ``WorkflowDefinition``; T-4.4 makes it TOPOLOGICALLY
SORT ``steps`` so every step is EMITTED after all of its ``depends_on``.

Why this proof is distinct from the existing ones
-------------------------------------------------
``test_temporal_dag_order_divergence.py`` proves the RUN-TIME frontier scheduler
(``intra-run-parallel-frontier-v1``) reorders an already-out-of-order ``steps`` array
at execution time. ``test_spec_workflow_topo_sort.py`` proves the activate-time sort
as a pure-Python unit test. NEITHER drives the activate-time-sorted definition through
the REAL ``RunWorkflow`` body on the LEGACY linear engine. This proof closes that gap:
with the frontier patch FORCED OFF, the linear loop is the ONLY ordering authority, so
a correct result can ONLY come from the activate-time topo-sort.

What it asserts (all on a live time-skipping ``WorkflowEnvironment``)
--------------------------------------------------------------------
  1. POSITIVE — an out-of-order fan-in GRAPH (consumer node listed FIRST) compiled by
     ``build_workflow_definition`` runs to SUCCESS on the REAL engine under the LEGACY
     linear loop, and the consumer receives the CORRECT upstream output (not empty) —
     proving the activate-time sort fixed the ordering.
  2. CONTROL (same engine, same linear loop) — feeding the IDENTICAL steps in RAW
     (un-sorted) graph-node order makes the consumer read an EMPTY upstream → the
     divergence. This is the head-to-head that isolates the topo-sort as the cause.
  3. CYCLE — a cyclic graph is REJECTED by ``build_workflow_definition`` with a clear
     ``ValueError`` (fail loud), so a corrupt team never reaches the engine at all.

Determinism: the sort runs at ACTIVATE time (pure Python), never in the workflow body,
so no wall-clock/random is introduced on the Temporal path.
"""
from __future__ import annotations

import pytest

from services.tests._inline_rows import inline_rows

from .conftest import run_proof_worker, seed_workers, seed_workflow

pytestmark = pytest.mark.integration


# ── A minimal VALID ai_generated skill_spec (mirrors test_proof_ai_generated) ──
def _skill_spec(skill_id: str) -> dict:
    """A transform that derives a boolean ``flag`` column from its ``rows`` table
    input (pure, deterministic — no LLM/network) and emits it as ``clean``.
    Identical shape to the proven ``test_proof_ai_generated`` fixture so the proof
    rests on a known-good executable, isolating the ORDERING as the variable."""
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


def _out_of_order_graph() -> dict:
    """A 2-node team where the CONSUMER is listed BEFORE its producer in ``nodes``
    (the exact non-topological shape the legacy linear loop mis-executes).

      nodes order : [consumer, producer]   ← out of topo order
      edges       : producer → consumer    (consumer depends_on producer)

    ``build_workflow_definition`` must re-emit ``steps`` as [producer, consumer]."""
    return {
        "nodes": [
            {"id": "consumer", "data": {"label": "Consumer"}},
            {"id": "producer", "data": {"label": "Producer"}},
        ],
        "edges": [
            {"source": "producer", "target": "consumer"},
        ],
    }


def _specs() -> list[dict]:
    return [_skill_spec("producer"), _skill_spec("consumer")]


# ═══════════════════════════════════════════════════════════════════════════
# PROOF 1 (POSITIVE) — activate-time topo-sort makes the out-of-order team run
# correctly on the REAL engine under the LEGACY linear loop.
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_proof_activate_topo_sort_fixes_out_of_order_on_legacy_linear_engine(
        temporal_env, proof_store, monkeypatch):
    """Drive the REAL ``RunWorkflow`` body over a definition that
    ``build_workflow_definition`` compiled from an OUT-OF-ORDER graph, with the
    run-time frontier scheduler FORCED OFF (legacy linear loop is the only ordering
    authority). The consumer must still receive the producer's REAL output — which
    is only possible because the activate-time topo-sort emitted producer BEFORE
    consumer."""
    from temporalio import activity
    from services.runtime import workflow as wf_mod
    from services.runtime.workflow import RunWorkflow, run_skill_spec
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.dsl import parse_workflow

    # Force the LEGACY linear loop: with the frontier patch OFF, ordering is decided
    # SOLELY by the steps-array order — i.e. by the activate-time topo-sort. (Same
    # control knob test_fetch_queue_routing.py uses; here we set it to False.)
    monkeypatch.setattr(wf_mod.workflow, "patched", lambda name: False)

    # ── ACTIVATE-TIME chokepoint: compile the out-of-order graph. ──
    definition = build_workflow_definition(
        _out_of_order_graph(), _specs(), workflow_id="wf-topo", name="Topo team")
    # The chokepoint MUST have reordered the steps so producer precedes consumer.
    ids = [s["id"] for s in definition["steps"]]
    assert ids == ["producer", "consumer"], (
        f"build_workflow_definition did not topo-sort the steps: {ids}")
    parse_workflow(definition)  # still a valid runnable definition

    # The activate-time builder wired the producer's free input to ``${rows}`` (the
    # run-level input it derived) and the consumer's ``rows`` to ``${clean}`` (the
    # producer's sole output, name-divergence resolved across the dependency). So the
    # run supplies the producer's seed under ``rows``; the consumer's table flows from
    # the producer's REAL output — the genuine fan-in this proof exercises.
    assert any(i["name"] == "rows" for i in definition["inputs"]), definition["inputs"]
    consumer_step = next(s for s in definition["steps"] if s["id"] == "consumer")
    assert consumer_step["inputs"]["rows"] == "${clean}", consumer_step["inputs"]

    seed_workflow(proof_store, "wf-topo")  # runs.workflow_id FK parent (PG-enforced)
    seed_workers(proof_store, ["producer", "consumer"])  # worker_invocations FK parents
    run_id = proof_store.create_run(
        workflow_id="wf-topo", workflow_version="1.0.0",
        inputs={}, workspace="/tmp/proof-topo", initiator="tester")
    tenant = "fptshop"
    seed_rows = [{"amount": 50}, {"amount": 150}]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # Serve the ACTIVATE-TIME-compiled definition (the steps the chokepoint emitted).
        return definition

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    async with run_proof_worker(
        temporal_env, task_queue="tq-topo",
        workflows=[RunWorkflow],
        activities=[_load, run_skill_spec, _srs],
    ):
        result = await temporal_env.client.execute_workflow(
            RunWorkflow.run,
            args=[run_id, "wf-topo", {"chain": tenant, "rows": seed_rows}],
            id=run_id, task_queue="tq-topo",
        )

    # (a) The run reached SUCCESS in the SoT (real DB row, not an in-memory dict).
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] == "succeeded", row

    # (b) BOTH nodes produced output, and the consumer consumed the producer's REAL
    # output (derive ran end-to-end on the producer's rows: amount>100 → flag True).
    assert "producer" in result and "consumer" in result, result
    consumer_rows = inline_rows(result["consumer"]["clean"])
    assert consumer_rows, (
        "consumer produced no rows — it ran BEFORE the producer (topo-sort failed)")
    flags = {r["amount"]: r["flag"] for r in consumer_rows}
    assert flags == {50: False, 150: True}, (
        f"consumer did not see the producer's REAL upstream rows: {flags}")

    # (c) Two real worker_invocations rows — one per node — on the REAL engine.
    with proof_store._conn() as c:
        inv = proof_store._fetchall(
            c, "SELECT task_id, status FROM worker_invocations WHERE run_id=? "
            "ORDER BY task_id", (run_id,))
    node_ids = sorted(dict(r)["task_id"] for r in inv)
    assert node_ids == ["consumer", "producer"], node_ids
    for r in inv:
        assert dict(r)["status"] == "succeeded", dict(r)


# ═══════════════════════════════════════════════════════════════════════════
# PROOF 2 (CONTROL) — the SAME steps fed in RAW (un-sorted) order on the SAME
# linear engine make the consumer read an EMPTY upstream → the divergence. This
# isolates the activate-time topo-sort as the cause of the correct result above.
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_proof_unsorted_order_diverges_on_legacy_linear_engine(
        temporal_env, proof_store, monkeypatch):
    """Same definition, same legacy-linear engine — but the ``steps`` array is fed in
    RAW graph order ([consumer, producer]). The linear loop runs consumer FIRST, so it
    resolves ``${producer.clean}`` to None and the run FAILS (the producer's table is
    absent). This is the negative control proving the ordering — not luck — is what the
    topo-sort fixes."""
    from temporalio import activity
    from services.runtime import workflow as wf_mod
    from services.runtime.workflow import RunWorkflow, run_skill_spec
    from services.runtime.ai.spec_workflow import build_workflow_definition

    monkeypatch.setattr(wf_mod.workflow, "patched", lambda name: False)

    # Compile via the chokepoint (so the wiring/${refs} are identical to PROOF 1) …
    definition = build_workflow_definition(
        _out_of_order_graph(), _specs(), workflow_id="wf-raw", name="Raw team")
    # … then DELIBERATELY un-sort it back to raw graph-node order to simulate the
    # PRE-FIX behaviour (consumer first). This is the array a NON-topo-sorting builder
    # would have emitted.
    by_id = {s["id"]: s for s in definition["steps"]}
    definition = dict(definition)
    definition["steps"] = [by_id["consumer"], by_id["producer"]]

    seed_workflow(proof_store, "wf-raw")  # runs.workflow_id FK parent (PG-enforced)
    seed_workers(proof_store, ["producer", "consumer"])  # worker_invocations FK parents
    run_id = proof_store.create_run(
        workflow_id="wf-raw", workflow_version="1.0.0",
        inputs={}, workspace="/tmp/proof-raw", initiator="tester")
    seed_rows = [{"amount": 150}]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return definition

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        proof_store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    with pytest.raises(Exception):
        # The consumer runs first; its ``rows`` input ``${producer.clean}`` resolves to
        # None → the interpreter fails closed (no silent green) → the activity fails →
        # the run fails. The exact exception type is the Temporal workflow failure.
        async with run_proof_worker(
            temporal_env, task_queue="tq-raw",
            workflows=[RunWorkflow],
            activities=[_load, run_skill_spec, _srs],
        ):
            await temporal_env.client.execute_workflow(
                RunWorkflow.run,
                args=[run_id, "wf-raw", {"rows": seed_rows}],
                id=run_id, task_queue="tq-raw",
            )

    # SoT row reflects the divergence: the run did NOT succeed (failed via the
    # workflow body's terminal set_run_status, or never reached succeeded).
    row = proof_store.get_run(run_id)
    assert row is not None and row["status"] != "succeeded", row


# ═══════════════════════════════════════════════════════════════════════════
# PROOF 3 (CYCLE) — a cyclic graph is rejected at the chokepoint, fail-loud, so a
# corrupt team never reaches the Temporal engine. (No engine needed — the guard is
# the activate-time builder; kept here so the T-4.4 proof is self-contained.)
# ═══════════════════════════════════════════════════════════════════════════
def test_proof_cyclic_graph_rejected_before_engine():
    """A 2-node cycle a<->b must RAISE a clear ``ValueError`` from
    ``build_workflow_definition`` — it never compiles to a runnable definition, so the
    corrupt team can NEVER be dispatched to Temporal. The builder does NOT silently
    drop an edge to break the cycle (no hidden data-flow change)."""
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {
        "nodes": [{"id": "a"}, {"id": "b"}],
        "edges": [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "a"},
        ],
    }
    specs = [_skill_spec("a"), _skill_spec("b")]
    with pytest.raises(ValueError, match="cycle"):
        build_workflow_definition(graph, specs, workflow_id="wf-cycle", name="Cyclic")
