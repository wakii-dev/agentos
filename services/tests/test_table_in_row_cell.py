"""#1887 — a whole table in ONE CELL of another table works, whatever the size of the data.

``rows: [{actions: ${s04c_timeline.rows_derived}}]`` receives the rows when the table is small
and a ``TableRef`` handle when it spilled. An expression reading the cell took the handle for
rows: ``OperationError`` at derivation ``inb``, with no stated cause. A log about 5 x the CI
run reaches the threshold.

Pinned on the real steps of the pack, compiled as the seed compiles them, on the real
interpreter, with a table above the real threshold (each red when the fix is reverted):
  * s07a_derive, s05c_identity, s01a_scope compute the same as with the inline table;
  * the cell is a real list of dicts: a Parquet list cell is a list, not numpy or its text, and
    a table with lineage gives its rows, not the envelope;
  * too much data and a missing object fail loud; an input without a handle is left untouched;
  * for_each over a whole spilled table names the cause; one column of it is read.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.executor import _resolve_value
from services.runtime.perf import table_transport as tt
from services.runtime.refs import TABLE_CELLS_KEY
from services.runtime import step_for_each as fe
from services.runtime.activities import table_cells as tc
from services.runtime.specs import formula_lineage as fl
from services.runtime.specs.interpreter import Interpreter, _records_to_frame
from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs
from services.runtime.workflow_resolve import _resolve
from services.runtime.workflow_table_cells import plan_table_cell_reads
from services.tests._golden_fake_engine import compile_workflows, load_pack_file
from services.tests.test_perf_table_transport import fake_s3  # noqa: F401 - shared fixture

PACK_FILE = "ams-log-trace.json"
WF, TENANT = "wf_ams_log_trace", "fptshop"
PAD = "p" * 1_400  # a log row is wide; 400 of these are above the 512 000 threshold


def _step(step_id: str) -> dict:
    compiled = compile_workflows(load_pack_file(PACK_FILE), TENANT)
    definition = next(iter(compiled.values())).definition
    return next(s for s in definition["steps"] if s["id"] == step_id)


def _log(rows: int = 400) -> pd.DataFrame:
    """Views (grouped by the step, so none hits the expression ceiling) + one main action.
    ``listed_action``: what s04c_timeline derives on every row and s07a's ``collapse_runs``
    keys on (30643c63, #1915 — a row without a key column fails loud); ``employee_id_type``: the
    type s04_identify gives a code, compared with the expected events' type only (358fce86,
    #1923)."""
    views = [{"id": f"log-{i}", "ts": f"2026-11-03T03:00:{i % 60:02d}.000Z", "method": "GET",
              "path": "/api/v1/order/X1", "status": 200, "direction": "inbound",
              "_join_status": "both", "importance": "view", "employee_code": "NV1",
              "process_step": "xem", "listed_action": "xem",
              "employee_id_type": "order_employee_code", "pad": PAD}
             for i in range(rows - 1)]
    action = {"id": "log-main", "ts": "2026-11-03T02:59:00.000Z", "method": "POST",
              "path": "/api/v1/order/X1/cancel", "status": 200, "direction": "inbound",
              "_join_status": "both", "importance": "change", "employee_code": "",
              "process_step": "huy", "listed_action": "huy",
              "employee_id_type": "order_employee_code", "pad": PAD}
    return pd.DataFrame([action, *views])


def _spill(frame: pd.DataFrame, step: str = "src") -> dict:
    out = jsonsafe_outputs({"rows": frame}, run_id="run-1", step_id=step)["rows"]
    assert tt.is_table_ref(out), "the frame must really spill for this test"
    return out


def _inline(frame: pd.DataFrame):
    """What the same frame is on the wire when it stays below the threshold."""
    return jsonsafe_outputs({"rows": frame})["rows"]


def _derive(step_id: str, board: dict) -> dict:
    """The step as the worker runs it: inputs bound by the body's resolver, then the real spec
    on the real interpreter, one JSON row of output."""
    step = _step(step_id)
    data = _resolve(step["inputs"], board, fail_loud=True)
    result = asyncio.run(Interpreter().run_skill_spec(
        step["config"]["skill_spec"], data, extra={"run_id": "r", "step_id": step_id}))
    rows = jsonsafe_outputs(dict(result.outputs))["rows_derived"]
    return (rows["records"] if tt.is_frame_envelope(rows) else rows)[0]


def test_s07a_derive_computes_the_same_from_a_spilled_table(fake_s3):  # noqa: F811
    log = _log()
    table = _spill(log)
    spilled = _derive("s07a_derive", {"s04c_timeline": {"rows_derived": table}})
    inline = _derive("s07a_derive", {"s04c_timeline": {"rows_derived": _inline(log)}})
    assert spilled == inline
    assert spilled["main_rows"] == 1 and spilled["view_rows"] == 399
    assert [r["id"] for r in spilled["shown"]] == ["log-main"]
    assert spilled["actions"] == _inline(log), "the cell is the rows, not the handle"


def test_s07a_derive_after_the_saved_timeline_fallback(fake_s3):  # noqa: F811
    """The second alternative of the reference, the step skipped on the first."""
    table = _spill(_log())
    got = _derive("s07a_derive", {"s04s_saved_timeline": {"rows_derived": table}})
    assert got["main_rows"] == 1


def _reconciled() -> pd.DataFrame:
    rows = [{"_match": "missing_right", "process_step": "huy", "pad": PAD},
            {"_match": "missing_right", "process_step": "xem", "pad": PAD},
            {"_match": "missing_right", "process_step": "giao", "pad": PAD}]
    return pd.DataFrame(rows + [{"_match": "match", "process_step": "xem", "pad": PAD}] * 400)


def test_s05c_identity_with_both_cells_spilled(fake_s3):  # noqa: F811
    expected, log = _reconciled(), _log()
    board = {"s05_compare": {"reconciled": _spill(expected, "s05")},
             "s04_identify": {"rows_mapped": _spill(log, "s04")}}
    got = _derive("s05c_identity", board)
    assert got == _derive("s05c_identity", {"s05_compare": {"reconciled": _inline(expected)},
                                            "s04_identify": {"rows_mapped": _inline(log)}})
    assert (got["unverifiable_expected"], got["contradicted_expected"],
            got["absent_expected"]) == (1, 1, 1)


def test_s01a_scope_reads_the_saved_table_from_a_spilled_cell(fake_s3):  # noqa: F811
    saved = pd.DataFrame([{"_saved_run_id": "run_old", "_saved_finished_at": "2026-11-01",
                           "pad": PAD}] * 400)
    params = {"order_code": "00000TEST00000005", "as_of": "2026-11-06", "chain": "fptshop"}
    gate = {"s01n_gate": {"rows_derived": [_derive("s01n_gate", params)]}}  # what s01a starts from
    got = _derive("s01a_scope", {**params, **gate, "s00_saved": {"rows": _spill(saved)}})
    assert got == _derive("s01a_scope", {**params, **gate, "s00_saved": {"rows": _inline(saved)}})
    assert got["saved_run_id"] == "run_old" and got["saved_rows"] == 400


def test_the_cell_is_a_real_list_of_dicts(fake_s3):  # noqa: F811
    """Parquet hands a list cell back as a numpy array: it must not arrive as an array or text."""
    table = _spill(pd.DataFrame([{"tags": ["a", "b"], "n": 1, "pad": PAD}] * 400))
    assert table["format"] == "parquet"
    cell = _records_to_frame([{"t": table}]).iloc[0]["t"]
    assert type(cell) is list and type(cell[0]) is dict
    assert type(cell[0]["tags"]) is list and cell[0]["tags"] == ["a", "b"] and cell[0]["n"] == 1


def test_a_table_with_lineage_gives_its_rows_not_the_envelope(fake_s3):  # noqa: F811
    frame = pd.DataFrame([{"n": 1, "tags": ["a"], "pad": PAD}] * 400)
    fl.attach_lineage(frame, fl.ColumnLineage(
        {"n": fl.FormulaSpec(kind="binary", op="+", operands=("n", "n"))}))
    table = _spill(frame)
    assert table.get("_column_lineage")
    cell = _records_to_frame([{"t": table}]).iloc[0]["t"]
    assert type(cell) is list and cell[0]["tags"] == ["a"] and cell[0]["n"] == 1


def test_a_pickle_spill_gives_the_same_shape(fake_s3, monkeypatch):  # noqa: F811
    real = tt._serialize_frame_to_file

    def _pickle(df, path):
        df.to_pickle(path)
        return "pickle"

    monkeypatch.setattr(tt, "_serialize_frame_to_file", _pickle)
    table = _spill(pd.DataFrame([{"tags": ["a"], "pad": PAD}] * 400))
    monkeypatch.setattr(tt, "_serialize_frame_to_file", real)
    assert table["format"] == "pickle"
    cell = _records_to_frame([{"t": table}]).iloc[0]["t"]
    assert type(cell) is list and cell[0]["tags"] == ["a"]


def test_a_handle_nested_in_a_cell_is_read_and_one_table_is_read_once(fake_s3, monkeypatch):  # noqa: F811
    table = _spill(_log())
    reads = []
    real = tt.resolve_ref
    monkeypatch.setattr(tt, "resolve_ref", lambda ref, **kw: reads.append(ref) or real(ref, **kw))
    frame = _records_to_frame([{"a": table, "b": {"inner": [table]}}, {"a": table, "b": None}])
    assert len(reads) == 1
    assert frame.iloc[0]["a"] == _inline(_log())
    assert frame.iloc[0]["b"]["inner"][0] is frame.iloc[0]["a"]
    assert frame.iloc[1]["a"] is frame.iloc[0]["a"]


def test_records_without_a_handle_are_not_touched():
    rows = [{"a": 1, "b": [{"c": 2}]}, {"a": 2, "b": {"__kind__": "other"}}]
    assert tt.inline_cell_tables(rows) is rows


def test_too_large_a_table_stops_the_step_with_the_real_cause(fake_s3, monkeypatch):  # noqa: F811
    table = _spill(_log())
    monkeypatch.setattr(tt, "MAX_TABLES_IN_CELLS_BYTES", table["bytes"] + 1)  # read, then too big
    with pytest.raises(ApplicationError) as err:
        _records_to_frame([{"t": table}])
    assert err.value.non_retryable and err.value.type == "TableCellsTooLarge"
    assert table["uri"] in str(err.value) and "400 rows" in str(err.value)
    assert str(table["bytes"] + 1) in str(err.value)


def test_the_stored_size_spares_reading_a_table_that_cannot_fit(fake_s3, monkeypatch):  # noqa: F811
    table = _spill(_log())
    fake_s3.clear()  # a read would raise FileNotFoundError, not the size error
    monkeypatch.setattr(tt, "MAX_TABLES_IN_CELLS_BYTES", table["bytes"] - 1)
    with pytest.raises(ApplicationError) as err:
        _records_to_frame([{"t": table}])
    assert err.value.type == "TableCellsTooLarge"


def test_the_cap_counts_every_table_of_the_input(fake_s3, monkeypatch):  # noqa: F811
    one, two = _spill(_log(), "a"), _spill(_reconciled(), "b")
    each = max(len(str(_inline(_log()))), len(str(_inline(_reconciled()))))
    monkeypatch.setattr(tt, "MAX_TABLES_IN_CELLS_BYTES", each + 1_000)
    assert len(_records_to_frame([{"a": one}]).iloc[0]["a"]) == 400
    with pytest.raises(ApplicationError, match=two["uri"]):
        _records_to_frame([{"a": one, "b": two}])


def test_the_cap_is_above_the_threshold_where_spilling_starts():
    from services.api.config import settings
    assert tt.MAX_TABLES_IN_CELLS_BYTES >= 10 * settings.table_spill_threshold_bytes


def test_a_missing_object_fails_loud(fake_s3):  # noqa: F811
    table = _spill(_log())
    fake_s3.clear()
    with pytest.raises(FileNotFoundError):
        _records_to_frame([{"t": table}])


def test_the_too_large_error_of_a_cell_read_is_the_same_error(fake_s3, monkeypatch):  # noqa: F811
    table = _spill(_log())
    monkeypatch.setattr(tc, "MAX_CELLS_BYTES", 10)
    with pytest.raises(ApplicationError) as err:
        tc.read_cells(table, ["0.id"])
    assert err.value.non_retryable and err.value.type == "TableCellsTooLarge"


# ── for_each ─────────────────────────────────────────────────────────────────

def _for_each(over: str) -> dict:
    return {"id": "e", "type": "activity", "for_each": {"over": over}}


def test_for_each_over_a_whole_spilled_table_names_the_cause(fake_s3):  # noqa: F811
    table = _spill(_log())
    with pytest.raises(fe.ForEachError) as err:
        fe.resolve_items(_for_each("${s1.rows}"), {"s1": {"rows": table}}, _resolve_value)
    message = str(err.value)
    assert "spilled to the object store" in message and table["uri"] in message
    assert "400 rows" in message and ".*.<column>" in message
    assert "resolved to dict" not in message


def test_for_each_over_one_column_of_a_spilled_table_works(fake_s3):  # noqa: F811
    """What the message above advises, through the plan and the read of ``read_table_cells``."""
    table = _spill(_log())
    step = _for_each("${s1.rows.*.id}")
    board = {"s1": {"rows": table}, TABLE_CELLS_KEY: {}}
    plan = plan_table_cell_reads(step, board)
    assert plan[table["uri"]]["paths"] == ["*.id"]
    board[TABLE_CELLS_KEY][table["uri"]] = tc.read_cells(table, plan[table["uri"]]["paths"])
    step["for_each"]["max_items"] = 200
    with pytest.raises(fe.ForEachError, match="400 items, more than max_items 200"):
        fe.resolve_items(step, board, _resolve_value)
    small = _spill(pd.DataFrame({"id": ["a", "b"], "pad": ["p" * 600_000] * 2}), "small")
    board = {"s1": {"rows": small}, TABLE_CELLS_KEY: {small["uri"]: tc.read_cells(small, ["*.id"])}}
    assert fe.resolve_items(_for_each("${s1.rows.*.id}"), board, _resolve_value) == ["a", "b"]
