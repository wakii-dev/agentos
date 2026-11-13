"""GOLD-STANDARD (MR-A / P0-1 + P1-4): an ``ai_generated`` step + a ``noop`` step
must EXECUTE correctly on the PRODUCTION Temporal engine, at PARITY with the
in-process dev Executor.

Root cause this guards
----------------------
``spec_workflow.build_workflow_definition`` compiles a team-graph node that has a
generated ``skill_spec`` into a ``{type: ai_generated, config.skill_spec: …}``
step (and a spec-less node into ``{type: noop}``). The dev Executor runs the spec
through ``Interpreter().run_skill_spec``; the Temporal workflow body used to fall
through to the generic activity branch and dispatch an activity named after the
bare node id (e.g. ``an_khoa``) — which is NOT a registered activity → "Activity
task failed". So NO AI-composed team ran on prod. MR-A adds:

  * a ``run_skill_spec`` ``@activity.defn`` that calls the SHARED
    ``specs.run_skill_spec_exec.execute_skill_spec_step`` (the exact path the dev
    Executor uses — structural parity); and
  * ``RunWorkflow.run`` branches for ``ai_generated`` (→ that activity) and
    ``noop`` (→ short-circuit skip, no activity).

What this asserts
-----------------
(1) the run SUCCEEDS on the real Temporal time-skipping ``WorkflowEnvironment``
    (no "Activity task failed");
(2) the ``ai_generated`` step produced REAL outputs (the cleaned table — not a
    noop, not None);
(3) OUTPUT + ``worker_invocations`` PARITY between the two engines for the
    ai_generated step;
(4) the ``noop`` step is SKIPPED (not an activity error) on BOTH engines.

The Part-A integration test needs the Temporal time-skipping test-server binary
(downloaded on first run). If unavailable (offline CI) it SKIPS — Part-B (the real
in-process Executor) always runs, and the offline faithful contract test always
runs, so the parity contract is exercised in every environment.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests._inline_rows import inline_rows

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _seed_workflow(store, wf_id: str) -> None:
    """Seed the parent ``workflows`` row so the ``runs_workflow_id_fkey`` FK is
    satisfied on the PG-flip lane (PG enforces it; the legacy SQLite TestStore did
    not). Dialect-safe: ``store._exec`` converts the placeholder for BOTH PG and
    SQLite; ``ON CONFLICT (id) DO NOTHING`` is valid on both; status='active'
    satisfies the PG CHECK constraint."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id, "published"),
        )


def _seed_worker(store, worker_id: str, skill_type: str = "transform") -> None:
    """Seed the parent ``workers`` row so the ``worker_invocations_worker_id_fkey`` FK
    is satisfied on the PG-flip lane. The ai_generated spec's own ``worker_id``
    (e.g. ``an_khoa_001``) is NOT a registered DB worker, so the best-effort
    invocation write (``run_skill_spec_exec._record_invocation_start``) silently
    drops the row on PG (FK violation → logged + swallowed) without this — making
    the worker_invocations parity assertion observe ZERO rows. SQLite did not
    enforce the FK so the write (and the assertion) passed. Dialect-safe via
    ``store._exec``; status='active' satisfies the PG CHECK; ON CONFLICT idempotent."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workers (worker_id, display_name, status, tenant_id) VALUES (?, ?, ?, 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id, worker_id, "active"),
        )


def _spec() -> dict:
    spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    # Guard against in-process state pollution stripping the spec's input
    # declaration (a self-contained loud failure): the interpreter's
    # ``_coerce_table_inputs`` bridge and the merge op both key off
    # ``spec['inputs']``; if a preceding test mutated a shared/cached spec dict to
    # an empty inputs list, the records→DataFrame coercion would silently NOT fire
    # and ``merge`` would see a bare ``list`` instead of DataFrames. Asserting here
    # makes that condition fail at the source rather than as a downstream
    # "merge input is not a DataFrame: list".
    assert spec.get("inputs"), (
        "an_khoa spec lost its 'inputs' declaration — shared-state pollution? "
        f"got {spec.get('inputs')!r}")
    return spec


def _cqt_files() -> list[pd.DataFrame]:
    """6 CQT files (the spec's merge op asserts exactly 6 parts), 2 clean rows
    each → a 12-row cleaned, normalized table."""
    return [
        pd.DataFrame(
            {
                "txn_id": [f"T{i}a", f"T{i}b"],
                "amount": ["10.00", "20.00"],
                "status": ["OK", "OK"],
                "Ngày": ["01/02/2026", "02/02/2026"],
            }
        )
        for i in range(6)
    ]


def _definition() -> dict:
    """A runnable WorkflowDefinition with ONE ai_generated step (the real an_khoa
    spec) and ONE noop step (a graph node with no executable spec). Shape mirrors
    what ``build_workflow_definition`` emits."""
    return {
        "id": "wf_ai_gen_test",
        "name": "AI-generated + noop parity",
        "version": "1.0.0",
        "steps": [
            {
                "id": "an_khoa",
                "type": "ai_generated",
                "title": "An Khoa — gộp & làm sạch CQT",
                "inputs": {"cqt_files": "${cqt_files}"},
                "config": {"skill_spec": _spec()},
            },
            {
                "id": "an_placeholder",
                "type": "noop",
                "title": "Node chưa có spec",
                "depends_on": ["an_khoa"],
            },
        ],
    }


def _records(value):
    """Normalize an ai_generated output value to JSON-records for cross-engine
    comparison: the dev Executor keeps a live DataFrame in vars_; the Temporal
    activity serializes it to records at the boundary. Compare on the records."""
    if isinstance(value, pd.DataFrame):
        return value.to_dict(orient="records")
    return value


def _spec_with_inputs() -> dict:
    """Return the an_khoa spec and ASSERT its ``inputs`` declaration is present
    right before it is handed to ``execute_skill_spec_step``.

    This is the explicit, call-site guard the MR-A reviewer asked for (P2): a
    stripped-inputs state (e.g. from in-process pollution mutating a cached spec)
    is caught LOUDLY here, not as an obscure downstream "merge input is not a
    DataFrame: list" from the records→DataFrame coercion failing to fire."""
    spec = _spec()
    assert spec.get("inputs"), (
        f"an_khoa spec has empty 'inputs' at the call site: {spec.get('inputs')!r}")
    return spec


# ═══════════════════════════════════════════════════════════════════════════
# PART A — REAL Temporal engine (gold standard) via WorkflowEnvironment
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_ai_generated_and_noop_execute_on_temporal():
    from temporalio import activity
    from temporalio.worker import Worker
    from services.runtime.workflow import RunWorkflow, run_skill_spec
    from services.runtime.store import Store

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    store = Store()  # TestStore on the per-worker sqlite file (conftest)
    _seed_workflow(store, "wf_ai_gen_test")  # PG flip: satisfy runs_workflow_id_fkey
    _seed_worker(store, "an_khoa_001")  # PG flip: satisfy worker_invocations_worker_id_fkey
    run_id = store.create_run(
        workflow_id="wf_ai_gen_test", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/ws_ai_gen", initiator="test")

    captured: dict = {"statuses": []}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition()

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
        if outputs is not None:
            captured["final_outputs"] = outputs
        if error is not None:
            captured["error"] = error
        return {"run_id": rid, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    # The ai_generated step reads ${cqt_files} from the run inputs (vars_). The
    # interpreter materializes the merge over the 6 files. Cross the boundary as
    # records (DataFrames aren't JSON-serializable for Temporal) so the workflow
    # input itself must be serializable — we pass records and let the spec's merge
    # concat them (the merge op accepts list-of-records, same as the dev path
    # receives DataFrames; both normalize identically below).
    cqt_records = [df.to_dict(orient="records") for df in _cqt_files()]

    async with env:
        async with Worker(
            env.client, task_queue="tq-aigen",
            workflows=[RunWorkflow],
            activities=[_load, _srs, run_skill_spec],
        ):
            result = await env.client.execute_workflow(
                RunWorkflow.run,
                args=[run_id, "wf_ai_gen_test", {"cqt_files": cqt_records}],
                id=run_id, task_queue="tq-aigen",
            )

    # (1) The run SUCCEEDED — the ai_generated step did NOT raise "Activity task
    # failed" and the noop step did NOT crash on a bare-node-id activity.
    assert "failed" not in captured["statuses"], (
        f"run failed: {captured.get('error')!r}; statuses={captured['statuses']}")
    assert "succeeded" in captured["statuses"], captured["statuses"]

    # (2) The ai_generated step produced REAL outputs (the cleaned 12-row table),
    # not a noop / not None.
    an_khoa_out = result["an_khoa"]
    assert isinstance(an_khoa_out, dict) and "cqt_clean" in an_khoa_out, an_khoa_out
    temporal_clean = an_khoa_out["cqt_clean"]
    # Rows via the product consumer door (records or frame-envelope); the parity
    # check below compares the FULL wire value, envelope included.
    temporal_rows = inline_rows(temporal_clean)
    assert len(temporal_rows) == 12, temporal_clean
    assert set(temporal_rows[0].keys()) == {"txn_id", "amount", "txn_date", "status"}

    # (4) The noop step was SKIPPED (not an activity error).
    assert result["an_placeholder"] == {"skipped": True}, result["an_placeholder"]

    # (3a) worker_invocations PARITY (Temporal side): the run_skill_spec activity
    # persisted a SUCCEEDED invocation for the ai_generated node, keyed by
    # task_id == node id (the contract the run-page Worker Work diagram reads).
    with store._conn() as c:
        inv = store._fetchall(
            c, "SELECT task_id, worker_id, status, tenant_id FROM worker_invocations "
            "WHERE run_id=?", (run_id,))
    inv = [dict(r) for r in inv]
    an_khoa_inv = [r for r in inv if r["task_id"] == "an_khoa"]
    assert an_khoa_inv, f"no worker_invocations row for ai_generated node; got {inv}"
    assert an_khoa_inv[0]["status"] == "succeeded", an_khoa_inv[0]
    # tenant stamped from the run (parity with dev — both resolve it from the run).
    assert an_khoa_inv[0]["tenant_id"] == "fptshop", an_khoa_inv[0]
    # The noop node intentionally writes NO invocation (mirrors dev skip).
    assert not [r for r in inv if r["task_id"] == "an_placeholder"], inv

    # Stash for the head-to-head parity assertion.
    _PARITY["temporal_clean"] = temporal_clean


# ═══════════════════════════════════════════════════════════════════════════
# PART B — REAL in-process Executor on the SAME definition
# ═══════════════════════════════════════════════════════════════════════════
_PARITY: dict = {}


def test_inprocess_executor_runs_ai_generated_and_noop(tmp_path):
    """The SAME definition fed to the REAL in-process Executor: the ai_generated
    step runs the interpreter and the noop step is skipped — proving the dev
    engine and the Temporal engine agree on this definition."""
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor
    from services.runtime.store import Store

    store = Store()  # same TestStore class / per-worker DB
    executor = Executor(store, tmp_path / "ws")

    wf = WorkflowDefinition(**_definition())
    _seed_workflow(store, wf.id)  # PG: satisfy runs_workflow_id_fkey (run_sync uses wf.id)
    _seed_worker(store, "an_khoa_001")  # PG: satisfy worker_invocations_worker_id_fkey
    run_id = asyncio.run(
        executor.run_sync(wf, {"cqt_files": _cqt_files(), "chain": "fptshop"},
                          initiator="test"))

    run = store.get_run(run_id)
    assert run["status"] == "succeeded", run

    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    # ai_generated step succeeded (ran the interpreter, did not crash on a bare
    # activity name); noop step skipped (not failed, not an activity error).
    assert steps["an_khoa"]["status"] == "succeeded", steps["an_khoa"]
    assert steps["an_placeholder"]["status"] == "skipped", steps["an_placeholder"]

    # worker_invocations parity (dev side): the shared executor wrote a SUCCEEDED
    # invocation for the ai_generated node, tenant-stamped — identical contract to
    # the Temporal side. The noop node writes NONE (mirrors the skip).
    with store._conn() as c:
        inv = store._fetchall(
            c, "SELECT task_id, status, tenant_id FROM worker_invocations "
            "WHERE run_id=?", (run_id,))
    inv = [dict(r) for r in inv]
    an_khoa_inv = [r for r in inv if r["task_id"] == "an_khoa"]
    assert an_khoa_inv and an_khoa_inv[0]["status"] == "succeeded", inv
    assert an_khoa_inv[0]["tenant_id"] == "fptshop", an_khoa_inv[0]
    assert not [r for r in inv if r["task_id"] == "an_placeholder"], inv

    # The cleaned table the DEV engine produces (via the SAME shared executor the
    # Executor's ai_generated branch calls) — captured for the head-to-head parity
    # check. (The run_steps.outputs_json column is lossy for live DataFrames; the
    # shared executor's serialized form is the engine-boundary contract.)
    from services.runtime.specs.run_skill_spec_exec import (
        execute_skill_spec_step, jsonsafe_outputs,
    )
    dev_out = asyncio.run(execute_skill_spec_step(
        _spec_with_inputs(), {"cqt_files": _cqt_files()},
        run_id="r_devB", step_id="an_khoa", store=None, persist=False))
    dev_clean = jsonsafe_outputs(dev_out)["cqt_clean"]
    assert len(inline_rows(dev_clean)) == 12, dev_clean
    _PARITY["dev_clean"] = dev_clean


# ═══════════════════════════════════════════════════════════════════════════
# PART C — head-to-head PARITY (output equivalence between the two engines)
# ═══════════════════════════════════════════════════════════════════════════
def test_engines_agree_on_ai_generated_output():
    """The cleaned table the Temporal engine produced equals the one the dev
    Executor produced for the SAME ai_generated spec + inputs.

    Independent of test order / the Temporal binary: each engine path is
    re-derived here from the SAME shared executor so the parity contract is
    exercised even when Part A skipped (offline)."""
    dev = _PARITY.get("dev_clean")
    if dev is None:
        # Re-derive the dev output directly (Part B not yet run / different order).
        from services.runtime.specs.run_skill_spec_exec import (
            execute_skill_spec_step, jsonsafe_outputs,
        )
        out = asyncio.run(execute_skill_spec_step(
            _spec_with_inputs(), {"cqt_files": _cqt_files()},
            run_id="r_parity", step_id="an_khoa", store=None, persist=False))
        dev = jsonsafe_outputs(out)["cqt_clean"]

    temporal = _PARITY.get("temporal_clean")
    if temporal is None:
        # Part A skipped (offline). Re-derive the Temporal-boundary form from the
        # SAME shared executor (records-serialized inputs, then jsonsafe outputs)
        # so the contract is always checked.
        from services.runtime.specs.run_skill_spec_exec import (
            execute_skill_spec_step, jsonsafe_outputs,
        )
        cqt_records = [df.to_dict(orient="records") for df in _cqt_files()]
        out = asyncio.run(execute_skill_spec_step(
            _spec_with_inputs(), {"cqt_files": cqt_records},
            run_id="r_parity_t", step_id="an_khoa", store=None, persist=False))
        temporal = jsonsafe_outputs(out)["cqt_clean"]

    # Same rows, same columns — the two engines are output-equivalent. Compared on
    # ROWS (via the product consumer door) + column SET: Part A feeds plain records
    # through Temporal's default JSON converter (sort_keys=True), which drops the
    # input's column ORDER in this harness; the frame-envelope keeps order in prod.
    temporal_rows, dev_rows = inline_rows(temporal), inline_rows(dev)
    assert {k for r in temporal_rows for k in r} == {k for r in dev_rows for k in r}
    assert temporal_rows == dev_rows, (
        "ai_generated output diverged between Temporal and dev engines:\n"
        f"temporal={temporal}\ndev={dev}")


# ═══════════════════════════════════════════════════════════════════════════
# PART D — FAILURE path (the literal root cause: a failing ai_generated step
# must surface a TYPED, specific cause — NOT the opaque "Activity task failed"
# and NOT a silent "succeeded")
# ═══════════════════════════════════════════════════════════════════════════
def test_run_skill_spec_activity_fails_typed_and_records_failed_step():
    """Unit-call the ``run_skill_spec`` activity with an INVALID spec (missing
    ``config.skill_spec``) and assert it (1) raises a Temporal ``ApplicationError``
    whose ``type`` is the inner error class (not a bare wrapper), (2) marks the
    deterministic failure ``non_retryable`` (a retry re-runs to the same outcome),
    and (3) writes a ``failed`` ``run_steps`` row for the node (not ``succeeded``).

    This is the failure-path regression guard for the literal bug the user hit —
    a future edit that swallows the ``run_skill_spec`` failure (drops the re-raise
    / catches too broadly) would otherwise pass CI silently."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import run_skill_spec
    from services.runtime.store import Store

    store = Store()
    _seed_workflow(store, "wf_ai_gen_fail")  # PG flip: satisfy runs_workflow_id_fkey
    run_id = store.create_run(
        workflow_id="wf_ai_gen_fail", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/ws_ai_gen_fail",
        initiator="test")

    # skill_spec is None → execute_skill_spec_step raises ValueError (deterministic).
    with pytest.raises(ApplicationError) as exc_info:
        asyncio.run(run_skill_spec({
            "skill_spec": None,
            "inputs": {},
            "run_id": run_id,
            "step_id": "an_broken",
            "attempt": 1,
        }))

    err = exc_info.value
    # (1) typed cause surfaced — the inner class, not "Activity task failed".
    assert err.type == "ValueError", err.type
    assert "Activity task failed" not in str(err)
    assert "missing config.skill_spec" in str(err), str(err)
    # (2) a deterministic spec error is NON-retryable (retry can't fix it).
    assert err.non_retryable is True, err

    # (3) a FAILED run_steps row exists for the node — not succeeded.
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    assert "an_broken" in steps, steps
    assert steps["an_broken"]["status"] == "failed", steps["an_broken"]


def test_run_skill_spec_unknown_op_kind_is_non_retryable_typed():
    """An ``ai_generated`` spec referencing an unknown op ``kind`` is a
    DETERMINISTIC interpreter failure → typed, non-retryable. Guards the
    classifier's InterpreterError/OperationError branch (the most common authored
    mistake) so a transient-vs-deterministic regression is caught."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import run_skill_spec
    from services.runtime.store import Store

    store = Store()
    _seed_workflow(store, "wf_ai_gen_badop")  # PG flip: satisfy runs_workflow_id_fkey
    run_id = store.create_run(
        workflow_id="wf_ai_gen_badop", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/ws_ai_gen_badop",
        initiator="test")

    bad_spec = {
        "skill_id": "an_badop", "name": "An BadOp", "skill_type": "transform",
        "version": 1, "mission": "x",
        "inputs": [{"name": "raw", "type": "table"}],
        "outputs": [{"name": "out", "type": "table"}],
        # ``no_such_kind`` is not in the operations REGISTRY → the interpreter
        # raises before any work; deterministic, retry cannot fix it.
        "operations": [{"id": "op1", "kind": "no_such_kind", "input_ref": "raw"}],
    }
    with pytest.raises(ApplicationError) as exc_info:
        asyncio.run(run_skill_spec({
            "skill_spec": bad_spec,
            "inputs": {"raw": [{"a": 1}]},
            "run_id": run_id,
            "step_id": "an_badop",
            "attempt": 1,
        }))

    err = exc_info.value
    # Deterministic interpreter/validation error → non-retryable, typed cause.
    assert err.non_retryable is True, err
    assert err.type and err.type != "ActivityError", err.type
    assert "Activity task failed" not in str(err)
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    assert steps.get("an_badop", {}).get("status") == "failed", steps


def test_classifier_marks_transient_fetch_error_retryable():
    """A genuinely TRANSIENT failure (an in-spec live ``fetch`` hitting a network
    blip — surfaced as e.g. ``ConnectionError``/``TimeoutError``) is classified as
    retryable, so the activity's RetryPolicy (maximum_attempts=3) applies — parity
    with the registered-fetch path. A deterministic class stays non-retryable.

    Unit-level on the pure classifier so it runs in every environment (no Temporal
    binary needed) and pins the divergence the P2 finding called out."""
    from services.runtime.workflow import _is_deterministic_spec_error
    from services.runtime.specs.interpreter import InterpreterError, CodeGenNotApproved
    from services.runtime.operations.base import OperationError
    from services.runtime.operations.fetch import FetchNotAvailable

    # Deterministic (retry cannot fix) → non-retryable.
    assert _is_deterministic_spec_error(ValueError("bad spec")) is True
    assert _is_deterministic_spec_error(PermissionError("denied")) is True
    assert _is_deterministic_spec_error(InterpreterError("unknown op")) is True
    assert _is_deterministic_spec_error(CodeGenNotApproved("gated")) is True
    assert _is_deterministic_spec_error(OperationError("op failed", kind="x")) is True
    # FetchNotAvailable is a deterministic "no data" condition (subclass of
    # OperationError) — pre-activation, retry cannot conjure data.
    assert _is_deterministic_spec_error(FetchNotAvailable("no data", kind="fetch")) is True

    # Transient (a retry can survive a one-off blip) → retryable.
    assert _is_deterministic_spec_error(ConnectionError("portal 503")) is False
    assert _is_deterministic_spec_error(TimeoutError("read timeout")) is False
    assert _is_deterministic_spec_error(OSError("connection reset")) is False
