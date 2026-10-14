"""Temporal (prod) engine ordering — the ``depends_on`` frontier now executes
correctly, AND data steps run with TRUE intra-run parallelism (MR-N / P1-3).

STATUS (2026-06-10): the P1 latent ordering divergence is now FIXED on TWO
defence layers, both proven below:

  1. ACTIVATE-TIME (MR-G): ``build_workflow_definition`` topo-sorts ``steps`` so a
     fan-in node is never EMITTED before its producers (see
     test_spec_workflow_topo_sort.py — the single chokepoint).
  2. RUN-TIME (MR-N / P1-3): the Temporal ``RunWorkflow`` body, gated by
     ``workflow.patched('intra-run-parallel-frontier-v1')``, schedules steps on the
     ``depends_on`` FRONTIER — independent producers run CONCURRENTLY (asyncio.gather)
     and a fan-in consumer runs only AFTER all its producers, regardless of the raw
     array order. So even an out-of-order ``steps`` array now executes correctly.

What this module proves
-----------------------
  * Part 1 (REAL Temporal engine on a time-skipping ``WorkflowEnvironment``): the
    SAME out-of-order fan-in definition the legacy LINEAR loop mis-executed now runs
    its producers BEFORE the consumer and ``merge`` receives the CORRECT upstream
    inputs — the run-time frontier fix.
  * Part 1b (offline): a FAITHFUL re-implementation of the LEGACY linear
    resolution (the ``else`` branch of the patch, kept for in-flight replay) STILL
    yields empty inputs on the out-of-order array — documenting WHY the gate exists
    (a pre-patch in-flight run replays the legacy behaviour deterministically).
  * Part 2 (REAL in-process Executor / DAGScheduler): the same definition runs in
    topo order — the dev engine the trial uses.
  * Part 3 (NEW, integration): a true-OVERLAP proof — two producers that ONLY both
    complete if they run CONCURRENTLY (each waits on a shared barrier the other
    must reach) — asserting the frontier actually parallelizes, not just reorders.

Run:
    .venv/bin/python -m pytest services/tests/test_temporal_dag_order_divergence.py -v -s

The integration parts need the Temporal time-skipping test-server binary
(downloaded on first run). If unavailable (offline CI) they SKIP; Part 1b + the
divergence-summary always run offline.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest


# ── The out-of-order fan-in definition (shared by both engines) ──────────────
# Topologically correct order would be: fetch_a, fetch_b, merge.
# Here ``merge`` is listed FIRST. ``merge`` depends_on BOTH producers (fan-in) and
# resolves their outputs via ${fetch_a.value} / ${fetch_b.value}.
def _out_of_order_steps() -> list[dict]:
    return [
        {
            # FAN-IN consumer listed BEFORE its producers (out of topo order).
            "id": "merge",
            "type": "transform",
            "activity": "merge_inputs",
            "depends_on": ["fetch_a", "fetch_b"],
            "inputs": {"a": "${fetch_a.value}", "b": "${fetch_b.value}"},
        },
        {
            "id": "fetch_a",
            "type": "fetch",
            "activity": "produce_a",
            "depends_on": [],
            "inputs": {},
        },
        {
            "id": "fetch_b",
            "type": "fetch",
            "activity": "produce_b",
            "depends_on": [],
            "inputs": {},
        },
    ]


# ═══════════════════════════════════════════════════════════════════════════
# PART 1 — REAL Temporal engine (gold standard) via WorkflowEnvironment
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.integration
@pytest.mark.asyncio
async def test_temporal_frontier_engine_executes_out_of_order_fanin_correctly():
    """REAL ``RunWorkflow`` body on a time-skipping ``WorkflowEnvironment``: the
    fan-in ``merge`` step is listed BEFORE its producers, but the MR-N / P1-3
    frontier scheduler (gated 'intra-run-parallel-frontier-v1', active for new
    runs) runs BOTH producers FIRST (they are the ready frontier) and ``merge``
    LAST — so it receives the CORRECT upstream inputs despite the bad array order.
    This is the RUN-TIME fix for the divergence this module used to characterize."""
    from temporalio import activity
    from temporalio.worker import Worker
    from services.runtime.workflow import RunWorkflow
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {"merge_inputs": None, "order": []}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": _out_of_order_steps()}

    @activity.defn(name="produce_a")
    async def _produce_a(payload: dict) -> dict:
        captured["order"].append("fetch_a")
        return {"value": "AAA"}

    @activity.defn(name="produce_b")
    async def _produce_b(payload: dict) -> dict:
        captured["order"].append("fetch_b")
        return {"value": "BBB"}

    @activity.defn(name="merge_inputs")
    async def _merge(payload: dict) -> dict:
        # Record EXACTLY what the frontier engine resolved for the fan-in inputs.
        captured["order"].append("merge")
        captured["merge_inputs"] = {"a": payload.get("a"), "b": payload.get("b")}
        return {"merged": f"{payload.get('a')}+{payload.get('b')}"}

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        captured.setdefault("statuses", []).append(status)
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(
            env.client, task_queue="tq-order",
            workflows=[RunWorkflow],
            activities=[_load, _produce_a, _produce_b, _merge, _srs],
        ):
            result = await env.client.execute_workflow(
                RunWorkflow.run, args=["run-order-1", "wf-order", {}],
                id="run-order-1", task_queue="tq-order",
            )

    # THE FIX, captured from the REAL engine: merge ran LAST, AFTER both producers,
    # because the frontier scheduler only marks merge ready once fetch_a + fetch_b
    # are done — regardless of the array order that listed merge first.
    assert captured["order"][-1] == "merge", (
        f"expected merge to run LAST (after its producers); got {captured['order']}")
    assert set(captured["order"][:2]) == {"fetch_a", "fetch_b"}, captured["order"]
    # And it received the CORRECT upstream inputs (not empty) — the divergence is
    # gone at run time.
    assert captured["merge_inputs"] == {"a": "AAA", "b": "BBB"}, (
        f"merge should have seen the REAL upstream inputs on the frontier engine; "
        f"got {captured['merge_inputs']}")
    assert result["merge"]["merged"] == "AAA+BBB", (
        f"expected correct merged output 'AAA+BBB', got {result['merge']!r}")


# ═══════════════════════════════════════════════════════════════════════════
# PART 1b — FAITHFUL offline simulation of the LEGACY linear resolution path
#           (the ``else`` branch of 'intra-run-parallel-frontier-v1', preserved
#            VERBATIM for in-flight replay). Always runs; no Temporal server.
# ═══════════════════════════════════════════════════════════════════════════
def test_faithful_simulation_of_temporal_linear_resolution():
    """Replays the LEGACY linear generic-activity resolution over the out-of-order
    steps list using the REAL ``_resolve`` from workflow.py. This documents WHY the
    MR-N / P1-3 frontier gate exists: a pre-patch in-flight run replays exactly this
    legacy behaviour (the fan-in consumer gets EMPTY inputs because its upstream
    vars don't exist yet when it runs in array order). New runs take the frontier
    path (Part 1) and execute correctly; this legacy path is kept for replay."""
    from services.runtime.workflow import _resolve  # the REAL resolver

    steps = _out_of_order_steps()
    vars_: dict = {"run_id": "r1"}
    outputs: dict = {}
    merge_resolved_inputs = None
    run_order: list[str] = []

    # Faithful re-implementation of workflow.py:390 linear loop, generic branch.
    for step in steps:
        step_id = step["id"]
        run_order.append(step_id)
        resolved = _resolve(step.get("inputs", {}), vars_)   # workflow.py:574
        if step_id == "merge":
            merge_resolved_inputs = resolved
        # Simulate the activity producing its output (workflow.py:578-588).
        if step_id == "fetch_a":
            result = {"value": "AAA"}
        elif step_id == "fetch_b":
            result = {"value": "BBB"}
        else:  # merge
            result = {"merged": f"{resolved.get('a')}+{resolved.get('b')}"}
        vars_[step_id] = result
        for k, v in result.items():
            vars_.setdefault(k, v)
        outputs[step_id] = result

    # merge ran FIRST (array order) before its producers.
    assert run_order == ["merge", "fetch_a", "fetch_b"]
    # And it resolved MISSING upstream inputs (the bug): a standalone ${ref} that
    # misses returns None (workflow.py:688-690 fullmatch -> _lookup).
    assert merge_resolved_inputs == {"a": None, "b": None}, merge_resolved_inputs
    assert outputs["merge"]["merged"] == "None+None"


# ═══════════════════════════════════════════════════════════════════════════
# PART 2 — REAL in-process Executor (DAGScheduler) on the SAME definition
# ═══════════════════════════════════════════════════════════════════════════
def test_inprocess_executor_dag_handles_out_of_order_fanin_correctly(pg_store, tmp_path):
    """The SAME out-of-order fan-in definition fed to the REAL in-process Executor
    runs through DAGScheduler (because steps have depends_on) → topo order → merge
    sees the CORRECT upstream outputs. This is the contrast: same input, right
    result on the DAG engine, wrong result on the Temporal linear engine."""
    from unittest.mock import patch
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor

    wf = WorkflowDefinition(
        id="wf_order_fanin",
        name="out-of-order fan-in",
        version="1.0.0",
        inputs=[],
        steps=_out_of_order_steps(),
    )

    store = pg_store  # real PgStore on an isolated cloned PG DB (was: per-test SQLite file)
    # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf.id, wf.name))
    executor = Executor(store, tmp_path / "ws")

    run_order: list[str] = []
    merge_resolved_inputs: dict = {}

    def _activity_factory(name):
        async def _fn(ctx, **kwargs):
            run_order.append(name)
            if name == "produce_a":
                return {"value": "AAA"}
            if name == "produce_b":
                return {"value": "BBB"}
            if name == "merge_inputs":
                # Capture exactly what the DAG engine resolved for the fan-in.
                merge_resolved_inputs.update(kwargs)
                return {"merged": f"{kwargs.get('a')}+{kwargs.get('b')}"}
            return {"status": "ok"}
        return _fn

    with patch("services.runtime.executor.get_activity") as mock_get:
        mock_get.side_effect = lambda name: _activity_factory(name)
        run_id = asyncio.run(executor.run_sync(wf, {}, initiator="test"))

    run = store.get_run(run_id)
    assert run["status"] == "succeeded", run

    # The DAG engine ran BOTH producers BEFORE the consumer (topo order), despite
    # the array listing merge first.
    assert run_order.index("merge_inputs") == 2, (
        f"merge must run last on the DAG engine; got order {run_order}")
    assert set(run_order[:2]) == {"produce_a", "produce_b"}, run_order
    # And merge received the CORRECT upstream values (not empty):
    assert merge_resolved_inputs == {"a": "AAA", "b": "BBB"}, merge_resolved_inputs


# ═══════════════════════════════════════════════════════════════════════════
# LEGACY-vs-DAG SUMMARY — the single assertion that the LEGACY linear resolution
# path (preserved for replay) disagrees with the DAG engine on the identical
# out-of-order fan-in definition. This is WHY the run-time frontier fix (Part 1)
# is gated: the legacy path must keep its old (divergent) result on replay.
# ═══════════════════════════════════════════════════════════════════════════
def test_legacy_linear_path_diverges_from_dag_engine(pg_store):
    """One head-to-head check on the LEGACY path: the faithful linear-resolution
    simulation (the gate's ``else`` branch) yields EMPTY merge inputs while the
    real DAG executor yields the CORRECT merge inputs. The live engine no longer
    diverges (Part 1) — only the preserved-for-replay legacy path does."""
    from services.runtime.workflow import _resolve

    # Legacy linear resolution (faithful) → empty inputs.
    steps = _out_of_order_steps()
    vars_: dict = {"run_id": "r1"}
    linear_merge_inputs = None
    for step in steps:
        resolved = _resolve(step.get("inputs", {}), vars_)
        if step["id"] == "merge":
            linear_merge_inputs = resolved
            result = {"merged": f"{resolved.get('a')}+{resolved.get('b')}"}
        elif step["id"] == "fetch_a":
            result = {"value": "AAA"}
        else:
            result = {"value": "BBB"}
        vars_[step["id"]] = result

    # DAG executor → correct inputs.
    import tempfile
    from unittest.mock import patch
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor

    with tempfile.TemporaryDirectory() as td:
        wf = WorkflowDefinition(
            id="wf_div", name="div", version="1.0.0", inputs=[],
            steps=_out_of_order_steps())
        store = pg_store  # real PgStore on an isolated cloned PG DB (was: per-test SQLite file)
        # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                        "ON CONFLICT (id) DO NOTHING", (wf.id, wf.name))
        executor = Executor(store, Path(td) / "ws")
        dag_merge_inputs: dict = {}

        def _factory(name):
            async def _fn(ctx, **kwargs):
                if name == "produce_a":
                    return {"value": "AAA"}
                if name == "produce_b":
                    return {"value": "BBB"}
                dag_merge_inputs.update(kwargs)
                return {"merged": f"{kwargs.get('a')}+{kwargs.get('b')}"}
            return _fn

        with patch("services.runtime.executor.get_activity") as mg:
            mg.side_effect = lambda name: _factory(name)
            asyncio.run(executor.run_sync(wf, {}, initiator="t"))

    # THE LEGACY DIVERGENCE (preserved for replay; the LIVE engine is fixed — Part 1):
    assert linear_merge_inputs == {"a": None, "b": None}  # legacy linear: WRONG
    assert dag_merge_inputs == {"a": "AAA", "b": "BBB"}   # in-process DAG: RIGHT
    assert linear_merge_inputs != dag_merge_inputs, (
        "the legacy linear path must still diverge from the DAG engine on the "
        "identical out-of-order fan-in definition")


# ═══════════════════════════════════════════════════════════════════════════
# PART 3 — TRUE OVERLAP proof (NEW, MR-N / P1-3): two producers complete ONLY if
# they run CONCURRENTLY. Each producer signals it has started, then waits (via a
# bounded workflow timer poll) for the OTHER to have started too. If the frontier
# linearized them, the first would wait forever (deadlock → timeout); they both
# finish ONLY because the frontier dispatched them concurrently via asyncio.gather.
# Needs a real WorkflowEnvironment → @pytest.mark.integration (skips offline).
# ═══════════════════════════════════════════════════════════════════════════
def _overlap_steps() -> list[dict]:
    # Two independent producers (no deps → same empty frontier → one parallel batch)
    # plus a downstream sink that fans them in. The producers' activities implement
    # the rendezvous; the sink just proves the run completed.
    return [
        {"id": "prod_a", "type": "transform", "activity": "rendezvous_a",
         "depends_on": [], "inputs": {}},
        {"id": "prod_b", "type": "transform", "activity": "rendezvous_b",
         "depends_on": [], "inputs": {}},
        {"id": "sink", "type": "transform", "activity": "sink_merge",
         "depends_on": ["prod_a", "prod_b"],
         "inputs": {"a": "${prod_a.ok}", "b": "${prod_b.ok}"}},
    ]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_frontier_runs_independent_steps_concurrently_overlap():
    """REAL ``RunWorkflow`` on a time-skipping ``WorkflowEnvironment``: two no-dep
    producers each RENDEZVOUS — producer A blocks until B has started and vice
    versa — so the run can ONLY complete if the frontier dispatched them
    CONCURRENTLY (asyncio.gather). A linearized scheduler would deadlock the first
    producer until its activity timeout. The successful merge proves true overlap."""
    import asyncio as _aio

    from temporalio import activity
    from temporalio.worker import Worker
    from services.runtime.workflow import RunWorkflow
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    # A shared rendezvous barrier in the WORKER process (activities run in-process
    # in the test env). Each producer reaches the barrier and waits for the other.
    barrier = _aio.Barrier(2) if hasattr(_aio, "Barrier") else None
    started: dict = {"a": _aio.Event(), "b": _aio.Event()}

    async def _rendezvous(which: str, other: str) -> dict:
        started[which].set()
        # Wait for the OTHER producer to have started — only possible if they run
        # concurrently. Bounded so a (buggy) linearized scheduler fails fast.
        try:
            await _aio.wait_for(started[other].wait(), timeout=10.0)
        except _aio.TimeoutError:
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
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(
            env.client, task_queue="tq-overlap",
            workflows=[RunWorkflow],
            activities=[_load, _ra, _rb, _sink, _srs],
            # Must allow BOTH producer activities to run at once for the rendezvous.
            max_concurrent_activities=4,
        ):
            result = await env.client.execute_workflow(
                RunWorkflow.run, args=["run-overlap-1", "wf-overlap", {}],
                id="run-overlap-1", task_queue="tq-overlap",
            )

    # Both rendezvous completed → the producers OVERLAPPED in time, and the sink
    # merged their real outputs.
    assert result["sink"]["merged"] == "a+b", result
    assert result["prod_a"] == {"ok": "a"}, result
    assert result["prod_b"] == {"ok": "b"}, result
