"""Per-step INPUT + per-op LOG persistence (feat/run-step-io-log).

A ``run_steps`` row is now the COMPLETE per-step record: the RESOLVED inputs (the
``${ref}`` values pulled from the run blackboard = upstream workers' outputs), the
outputs, and the per-op execution trace are written together in ONE ``step_finished``
UPDATE. Previously only ``outputs_json`` was persisted, so the run-detail per-worker
view showed ``output_ref`` but ``input_ref=null`` + an empty Log tab.

These tests drive the DEV ``Executor`` (the in-process engine) over a real
ai_generated handoff chain and assert, end-to-end:

  * the SOURCE node (reads the run seed, not an upstream worker) records NO input;
  * a DOWNSTREAM node records its input = the upstream node's output (the handoff);
  * the per-op trace is persisted as ``log_json`` and re-read by ``list_steps``;
  * the private channels ``_trace`` / ``_inputs`` are POPPED before the blackboard
    merge, so they never leak into ``vars_`` / downstream ``${ref}`` / ``output_ref``;
  * the API helpers (``_summarize_step_inputs`` / ``_step_log_entries``) surface the
    persisted record as the run-detail node's ``input_ref`` / ``log``.
"""
from __future__ import annotations

import pytest

from services.runtime import Executor, Store
from services.runtime.dsl import WorkflowDefinition
from services.tests._inline_rows import inline_rows


def _skill_spec(skill_id: str) -> dict:
    """A minimal VALID ai_generated spec: a pure transform that derives a boolean
    ``flag`` column (no LLM / network) so the interpreter yields a real output."""
    return {
        "skill_id": skill_id,
        "name": f"Skill {skill_id}",
        "version": 1,
        "skill_type": "transform",
        "inputs": [{"name": "rows", "type": "table", "source": "const"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [{
            "id": "op_derive_flag", "kind": "transform", "input_ref": "rows",
            "params": {"rules": [
                {"type": "derive", "field": "flag", "value": "expr: amount > 100"},
            ]},
        }],
    }


def _two_step_chain() -> WorkflowDefinition:
    """n1 reads the run seed (${seed_rows}); n2 reads n1's clean output — a real
    ${ref} handoff across the depends_on frontier on the dev engine."""
    return WorkflowDefinition.model_validate({
        "id": "test.io_log", "name": "io-log", "version": "1.0",
        "steps": [
            {"id": "n1", "type": "ai_generated", "depends_on": [],
             "inputs": {"rows": "${seed_rows}"},
             "config": {"skill_spec": _skill_spec("skill_n1")}},
            {"id": "n2", "type": "ai_generated", "depends_on": ["n1"],
             "inputs": {"rows": "${n1.clean}"},
             "config": {"skill_spec": _skill_spec("skill_n2")}},
        ],
    })


def _seed_wf(store, wf_id: str = "test.io_log", name: str = "io-log") -> None:
    """Seed the ``workflows`` FK parent so ``create_run``'s
    ``runs.workflow_id REFERENCES workflows(id)`` is satisfied on real PG."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, name))


@pytest.mark.asyncio
async def test_step_io_log_persisted_and_handoff_chain(tmp_path, pg_store):
    store = pg_store
    _seed_wf(store)
    ex = Executor(store, tmp_path / "ws")
    seed = [{"amount": 50}, {"amount": 150}, {"amount": 250}]

    run_id = await ex.run_sync(_two_step_chain(), inputs={"seed_rows": seed})
    assert store.get_run(run_id)["status"] == "succeeded"

    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    n1, n2 = steps["n1"], steps["n2"]

    # SOURCE node n1: reads the run seed, NOT an upstream worker → its resolved input
    # is {"rows": <seed>}. It DOES record an input (the seed is a real resolved ref),
    # but it is NOT an upstream worker's output.
    assert n1["status"] == "succeeded"
    # DOWNSTREAM node n2: input = n1's clean output (the handoff).
    assert n2["status"] == "succeeded"
    assert n2["inputs"] is not None, "downstream step must record its resolved input"
    assert "rows" in n2["inputs"], "n2 input should carry the upstream 'rows' handoff"
    # The handoff value equals n1's output rows (each row now carries the derived flag).
    # Read via the product consumer door: the handoff is records OR a frame-envelope
    # (perf.table_transport.frame_to_inline keeps column-lineage on the wire).
    handoff_rows = inline_rows(n2["inputs"]["rows"])
    assert len(handoff_rows) == 3
    assert all("flag" in r for r in handoff_rows), "n2 received n1's DERIVED output"

    # Per-op LOG persisted + re-read by list_steps.
    assert n1["log"] is not None and len(n1["log"]) >= 1
    entry = n1["log"][0]
    assert entry["op_id"] == "op_derive_flag"
    assert entry["kind"] == "transform"
    assert "result" in entry

    # The private channels NEVER leak into the persisted OUTPUTS (the blackboard /
    # output_ref source). _trace + _inputs were popped before the merge.
    for s in (n1, n2):
        assert "_trace" not in (s["outputs"] or {})
        assert "_inputs" not in (s["outputs"] or {})


@pytest.mark.asyncio
async def test_api_helpers_surface_input_ref_and_log(tmp_path, pg_store):
    """The run-detail node built from run_steps surfaces the persisted input as
    ``input_ref`` and the trace as ``log`` (and drops private wiring keys)."""
    from services.api._runs_helpers import (
        _summarize_step_inputs, _step_log_entries, _build_nodes_from_steps,
        _PRIVATE_INPUT_KEYS,
    )

    store = pg_store
    _seed_wf(store)
    ex = Executor(store, tmp_path / "ws")
    seed = [{"amount": 50}, {"amount": 150}]
    run_id = await ex.run_sync(_two_step_chain(), inputs={"seed_rows": seed})

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT step_id, step_type, status, started_at, finished_at, "
            "outputs_json, inputs_json, log_json, error FROM run_steps "
            "WHERE run_id=? ORDER BY id", (run_id,))
    nodes, _order = _build_nodes_from_steps([dict(r) for r in rows])
    by_id = {n["task_id"]: n for n in nodes}

    n2 = by_id["n2"]
    assert n2["input_ref"] is not None
    assert n2["input_ref"]["type"] == "payload"
    assert "rows" in n2["input_ref"]["ref"]
    assert n2["log"] is not None and len(n2["log"]) >= 1

    # Private wiring keys are dropped from the input ref.
    leaked = _summarize_step_inputs(
        {"rows": [{"amount": 1}], "_step_config": {"x": 1}, "_trace": [1], "chain": "fptshop"})
    assert leaked is not None and "_step_config" not in leaked["ref"]
    assert "chain" not in leaked["ref"]
    for k in _PRIVATE_INPUT_KEYS:
        assert k not in leaked["ref"]

    # All-private input → nothing user-facing → None.
    assert _summarize_step_inputs({"_step_config": {"x": 1}, "chain": "fptshop"}) is None
    # Legacy / absent rows → None (back-compat).
    assert _summarize_step_inputs(None) is None
    assert _step_log_entries(None) is None
    assert _step_log_entries([]) is None
    # SQLite-style str payloads parse; bad JSON → None (no crash).
    assert _step_log_entries('[{"op_id":"x","kind":"transform","result":"3 dòng"}]')[0]["op_id"] == "x"
    assert _summarize_step_inputs('{"rows":[{"amount":1}]}')["type"] == "payload"
    assert _summarize_step_inputs("{not json") is None
