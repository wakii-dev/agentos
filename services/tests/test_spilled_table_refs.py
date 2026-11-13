"""#1886 — a reference INTO a spilled table resolves, whatever the size of the data.

Real CI (run_72445925a04a4118, run_8b381f261e014603, wf_ams_log_trace 1.7.0): s07a_shown
succeeded, its ``rows_derived`` crossed the threshold and came back as a ``TableRef``, and the
run failed with ``unresolved required reference ${s07a_shown.rows_derived.0.shown} — … missing/
None``. The same pack on a smaller order passed. Worse, ``${….view_rows || 0}`` on the same
handle silently resolved to the fallback.

Pinned (each red when the fix is reverted, see the spec's Reviewer Log):
  * the real ``RunWorkflow`` body, a table above the real threshold: required, ``||`` and
    embedded references and a guard read the true value; the whole-table reference stays a
    handle; the run replays from its own history;
  * a run without the patch issues no read and fails naming the spilled table, not "missing";
  * a Parquet list cell is a list, not a numpy array or its text, with or without lineage;
    numpy scalars and a Timestamp in a lineage table keep their existing form;
  * an amended step's new table is read before the re-check, the new card and on_approve;
  * too large a selection and a missing object fail loud, a re-run step's new table is re-read.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import table_cells as tc
from services.runtime.perf import table_transport as tt
from services.runtime.refs import TABLE_CELLS_KEY, TABLE_REF_KIND, UnresolvedReferenceError
from services.runtime.specs import formula_lineage as fl
from services.runtime.specs.guard import eval_guard_tristate
from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs
from services.runtime.workflow_resolve import _resolve
from services.runtime.workflow_table_cells import plan_table_cell_reads
from services.tests.test_perf_table_transport import fake_s3  # noqa: F401 - shared fixture

ACTIONS = [{"id": "log-1", "status": 200}, {"id": "log-2", "status": 400}]
#: Above ``table_spill_threshold_bytes`` (512 000, services/api/config.py), the real default.
FILLER = "x" * 600_000


def _big_row(**cells) -> pd.DataFrame:
    return pd.DataFrame([{"all_rows": FILLER, "shown": ACTIONS, "view_rows": 7, **cells}])


def _spill(frame: pd.DataFrame, step="s1") -> dict:
    out = jsonsafe_outputs({"rows": frame}, run_id="run-1", step_id=step)["rows"]
    assert out["__kind__"] == TABLE_REF_KIND, "the frame must really spill for this test"
    return out


def _board(table: dict) -> dict:
    return {"s1": {"rows": table}, TABLE_CELLS_KEY: {}}


def test_the_literal_kind_matches_the_transport():
    assert TABLE_REF_KIND == tt.TABLE_REF_KIND


def test_a_step_reads_the_cells_it_names_and_only_those(fake_s3):  # noqa: F811
    table = _spill(_big_row())
    board = _board(table)
    step = {"id": "s2", "guard": "s1.rows.0 and s1.rows.0.view_rows > 1",
            "inputs": {"a": "${s1.rows.0.shown}", "b": "${s1.rows.0.view_rows || 0}",
                       "whole": "${s1.rows}", "meta": "${s1.rows.uri}", "gone": "${nope.0.x}"},
            "config": {"skill_spec": {"note": "${s1.rows.0.all_rows}"}}}
    plan = plan_table_cell_reads(step, board)
    assert list(plan) == [table["uri"]]
    assert plan[table["uri"]]["paths"] == ["0.shown", "0.view_rows"]
    assert plan_table_cell_reads(step, {"s1": {"rows": table}}) == {}, "un-patched run: no read"


def test_cells_resolve_through_every_reference_form(fake_s3):  # noqa: F811
    table = _spill(_big_row())
    board = _board(table)
    board[TABLE_CELLS_KEY][table["uri"]] = tc.read_cells(table, ["0.shown", "0.view_rows"])
    assert _resolve("${s1.rows.0.shown}", board, fail_loud=True) == ACTIONS
    assert _resolve("${s1.rows.0.view_rows || 0}", board) == 7, "the fallback must not win"
    assert _resolve("n=${s1.rows.0.view_rows}", board) == "n=7"
    assert _resolve("${s1.rows}", board) == table, "a whole-table reference stays the handle"
    assert eval_guard_tristate("s1.rows.0.view_rows > 1", board) is True


def test_a_projection_reads_the_column_of_every_row(fake_s3):  # noqa: F811
    frame = pd.DataFrame({"k": ["a", "b", "a", ""], "pad": [FILLER] * 4})
    assert tc.read_cells(_spill(frame), ["*.k", "1.k", "9.k"]) == {
        "*.k": ["a", "b"], "1.k": "b", "9.k": None}


def test_a_cell_that_is_really_empty_stays_missing(fake_s3):  # noqa: F811
    table = _spill(_big_row(note=None))
    board = _board(table)
    board[TABLE_CELLS_KEY][table["uri"]] = tc.read_cells(table, ["0.note"])
    with pytest.raises(UnresolvedReferenceError, match="missing/None"):
        _resolve("${s1.rows.0.note}", board, fail_loud=True)


def test_a_run_without_the_read_names_the_spilled_table_not_missing(fake_s3):  # noqa: F811
    table = _spill(_big_row())
    with pytest.raises(UnresolvedReferenceError) as err:
        _resolve("${s1.rows.0.shown}", {"s1": {"rows": table}}, fail_loud=True)
    assert "spilled" in str(err.value) and table["uri"] in str(err.value)
    assert "missing/None" not in str(err.value)
    assert "a new run is needed" in str(err.value) and "report it as a defect" in str(err.value)


def test_a_parquet_list_cell_keeps_the_inline_shape(fake_s3):  # noqa: F811
    """Parquet hands a list cell back as a numpy array; it must not reach a step as its text."""
    table = _spill(pd.DataFrame([{"shown": ["a", "b"], "pad": FILLER}]))
    assert table["format"] == "parquet"
    assert tc.read_cells(table, ["0.shown"]) == {"0.shown": ["a", "b"]}
    assert jsonsafe_outputs({"v": [np.array([1, 2]), np.array([[1], [2]])]}) == {
        "v": [[1, 2], [[1], [2]]]}


def _with_lineage(frame: pd.DataFrame) -> pd.DataFrame:
    fl.attach_lineage(frame, fl.ColumnLineage(
        {"n": fl.FormulaSpec(kind="binary", op="+", operands=("n", "n"))}))
    return frame


def test_a_parquet_list_cell_of_a_table_with_lineage_is_a_list_not_text(fake_s3):  # noqa: F811
    """Senior review of !348 (P1): a table with column lineage crosses as an envelope, whose
    records skipped the array conversion, so the step received the text "['a' 'b']"."""
    table = _spill(_with_lineage(pd.DataFrame(
        [{"shown": ["a", "b"], "nested": [{"k": "v"}], "n": 1, "pad": FILLER}])))
    assert table["format"] == "parquet" and table.get("_column_lineage")
    assert tc.read_cells(table, ["0.shown", "0.nested", "0.n"]) == {
        "0.shown": ["a", "b"], "0.nested": [{"k": "v"}], "0.n": 1}


def test_an_inline_lineage_table_only_changes_its_array_cells():
    """A Timestamp in an envelope stays ISO text (the plain records path now gives the same
    text, #1997; NaT is None on both), so every workflow with lineage keeps its output."""
    ts = pd.Timestamp("2026-11-03T03:00:00")
    got = jsonsafe_outputs({"t": _with_lineage(pd.DataFrame(
        [{"n": 1, "ts": ts, "tags": np.array(["a"]), "when": np.array([ts], "datetime64[ns]")}]))})
    assert got["t"]["__kind__"] == tt.FRAME_ENVELOPE_KIND
    row = got["t"]["records"][0]
    assert row["ts"] == "2026-11-03 03:00:00"
    assert row["tags"] == ["a"]
    assert row["when"] == ["2026-11-03T03:00:00.000000000"]


def test_numpy_scalars_keep_their_form_and_datetime_arrays_are_not_integers():
    """Review of !348 (P2): a generic ``tolist`` changed every workflow's output types."""
    when = "2026-11-03T03:00:00.000000000"
    got = jsonsafe_outputs({"i": np.int64(3), "b": np.bool_(False), "f": np.float64(1.5),
                            "dt": np.datetime64(when),
                            "arr": np.array([when], dtype="datetime64[ns]")})
    assert got == {"i": "3", "b": "False", "f": 1.5, "dt": when, "arr": [when]}


def test_too_large_a_selection_fails_loud_with_the_real_cause(fake_s3, monkeypatch):  # noqa: F811
    table = _spill(_big_row())
    monkeypatch.setattr(tc, "MAX_CELLS_BYTES", 10)
    with pytest.raises(ApplicationError) as err:
        tc.read_cells(table, ["0.shown"])
    assert err.value.non_retryable and err.value.type == "TableCellsTooLarge"
    assert table["uri"] in str(err.value)


def test_a_missing_object_fails_loud(fake_s3):  # noqa: F811
    table = _spill(_big_row())
    fake_s3.clear()
    with pytest.raises(FileNotFoundError):
        tc.read_cells(table, ["0.shown"])


def test_a_rerun_step_reads_its_new_table(fake_s3):  # noqa: F811
    """Cells are keyed by the content-addressed uri (an amended step re-runs: new rows)."""
    old, new = _spill(_big_row(view_rows=1)), _spill(_big_row(view_rows=2))
    board = _board(new)
    board[TABLE_CELLS_KEY][old["uri"]] = {"0.view_rows": 1}
    assert _resolve("${s1.rows.0.view_rows || 0}", board) == 0
    assert plan_table_cell_reads({"inputs": {"a": "${s1.rows.0.view_rows}"}}, board)


def test_the_resolution_closure_reads_the_same_cells(fake_s3, monkeypatch):  # noqa: F811
    """The second caller of the resolver: it re-runs a step on the run's blackboard, already
    inside an activity. Red when ``resolution_backend`` resolves on the bare variables."""
    from services.runtime.resolution_backend import CanonicalResolutionBackend
    from services.runtime.specs.run_skill_spec_exec import WorkerStepExecution
    from services.tests.test_resolution_backend import _Repository

    calls = []

    async def fake_execute(spec, inputs, **kwargs):
        calls.append(inputs)
        return WorkerStepExecution(outputs={"ok": 1}, operations=(), op_outputs={})

    monkeypatch.setattr(
        "services.runtime.specs.run_skill_spec_exec.execute_skill_spec_step_detailed", fake_execute)
    variables = {"s1": {"rows": _spill(_big_row())}}
    step = {"id": "producer", "type": "ai_generated", "inputs": {"a": "${s1.rows.0.shown}"},
            "config": {"skill_spec": {"skill_id": "x"}}}
    backend = CanonicalResolutionBackend(_Repository(), object())
    assert asyncio.run(backend.execute_step("res-1", step, variables)) == {"ok": 1}
    assert calls == [{"a": ACTIONS}]
    assert TABLE_CELLS_KEY not in variables


def test_the_default_worker_serves_the_read():
    """A body command no worker serves would hang every run with a large table."""
    from services.runtime import worker

    assert worker.read_table_cells is tc.read_table_cells
    source = Path(worker.__file__).read_text(encoding="utf-8")
    assert re.search(r"activities=all_activities\(store=worker_store\) \+ \[[^\]]*"
                     r"\bread_table_cells,", source)


@pytest.mark.asyncio
async def test_the_workflow_body_runs_a_spilled_table_to_the_next_step(fake_s3):  # noqa: F811
    """The CI failure, on the real ``RunWorkflow`` body with the real spill and read."""
    from temporalio import activity
    from temporalio.worker import Replayer, Worker

    from services.runtime.workflow import RunWorkflow

    seen: dict[str, dict] = {}
    statuses: list[tuple] = []
    steps = [
        {"id": "s1", "type": "ai_generated", "inputs": {}, "config": {"skill_spec": {}}},
        {"id": "s2", "type": "ai_generated", "depends_on": ["s1"],
         "guard": "s1.rows.0.view_rows > 1",
         "inputs": {"actions": "${s1.rows.0.shown}", "views": "${s1.rows.0.view_rows || 0}",
                    "text": "n=${s1.rows.0.view_rows}", "whole": "${s1.rows}"},
         "config": {"skill_spec": {}}},
        {"id": "s3", "type": "ai_generated", "depends_on": ["s1"],
         "guard": "s1.rows.0.view_rows > 100",
         "inputs": {"x": "${s1.rows.0.view_rows}"}, "config": {"skill_spec": {}}},
    ]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": steps}

    @activity.defn(name="run_skill_spec")
    async def _run(payload: dict) -> dict:
        seen[payload["step_id"]] = payload["inputs"]
        if payload["step_id"] != "s1":
            return {"ok": True}
        return jsonsafe_outputs({"rows": _big_row()}, run_id=payload["run_id"], step_id="s1")

    @activity.defn(name="set_run_status")
    async def _status(run_id, status, outputs=None, error=None) -> dict:
        statuses.append((status, error))
        return {"run_id": run_id, "status": status}

    try:
        from temporalio.testing import WorkflowEnvironment
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    wf_id = f"run-{uuid.uuid4().hex}"
    async with env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _run, _status, tc.read_table_cells]):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[wf_id, "wf-1", {}], id=wf_id, task_queue="tq")
            await handle.result()
            history = await handle.fetch_history()

    assert not [e for s, e in statuses if s == "failed"], statuses
    inputs = seen["s2"]
    assert inputs["actions"] == ACTIONS
    assert inputs["views"] == 7
    assert inputs["text"] == "n=7"
    assert inputs["whole"]["__kind__"] == TABLE_REF_KIND
    assert "s3" not in seen, "a false guard on a spilled cell skips the step"
    await Replayer(workflows=[RunWorkflow]).replay_workflow(history)


@pytest.mark.asyncio
async def test_an_amended_step_table_is_read_before_recheck_card_and_on_approve(fake_s3):  # noqa: F811
    """Review of !348 (P2). An approver's amendment re-runs a step: its table gets a NEW uri.
    Without a read after the re-run, the re-check is unevaluable (and passes) and the new card
    and on_approve resolve to None. Here "bad" must re-open the card and "good" must reach it."""
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    steps = [
        {"id": "s1", "type": "ai_generated", "inputs": {"group": "${group}"},
         "config": {"skill_spec": {}}},
        {"id": "gate", "type": "approval", "approver_role": "a", "depends_on": ["s1"],
         "guard": "s1.rows.0.ok == 1", "editable_inputs": ["group"],
         "payload": {"summary": "x", "value": "${s1.rows.0.value}"},
         "on_approve": {"activity": "do_write", "inputs": {"value": "${s1.rows.0.value}"}}},
    ]
    cards: list[dict] = []
    written: list[dict] = []
    amendments = [{"group": "bad"}, {"group": "good"}]

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id, "steps": steps}

    @activity.defn(name="run_skill_spec")
    async def _run(payload: dict) -> dict:
        group = payload["inputs"]["group"]
        frame = _big_row(value=group, ok=0 if group == "bad" else 1)
        return jsonsafe_outputs({"rows": frame}, run_id=payload["run_id"], step_id="s1")

    @activity.defn(name="set_run_status")
    async def _status(run_id, status, outputs=None, error=None) -> dict:
        return {"run_id": run_id, "status": status}

    @activity.defn(name="record_governed_approval_step")
    async def _card(run_id, step_id, role, summary, auto_skip, amount, payload) -> dict:
        cards.append(payload)
        return {"approval_id": f"a{len(cards)}", "auto_skip": auto_skip}

    @activity.defn(name="approval_is_terminal")
    async def _terminal(approval_id: str) -> dict:
        return {"terminal": True, "status": "approved",
                "amendments": amendments.pop(0) if amendments else {}}

    @activity.defn(name="do_write")
    async def _write(payload: dict) -> dict:
        written.append(payload)
        return {"ok": True}

    @activity.defn(name="finish_approval_step")
    async def _finish(run_id, step_id, status, outputs=None) -> dict:
        return {}

    @activity.defn(name="emit_pre_action_audit")
    async def _audit(*_args) -> dict:
        return {"blocked": False}

    from temporalio.testing import WorkflowEnvironment
    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    wf_id = f"run-{uuid.uuid4().hex}"
    async with env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _run, _status, _card, _terminal, _write, _finish,
                                      _audit, tc.read_table_cells]):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[wf_id, "wf-1", {"group": "first"}], id=wf_id,
                task_queue="tq")
            for n in (1, 2):
                while len(cards) < n and len(written) == 0:
                    await asyncio.sleep(0.02)
                await handle.signal(RunWorkflow.approve, {"approval_id": f"a{n}"})
            await asyncio.wait_for(handle.result(), timeout=30)

    assert [c["value"] for c in cards] == ["first", "bad"], cards
    assert "amendment_problem" in cards[1], "the cleanly false re-check re-opens the card"
    assert [w["value"] for w in written] == ["good"]
