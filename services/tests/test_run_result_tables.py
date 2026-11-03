"""T-15 (spec ams-inc-08-1-aegis, OQ-11): the generic "Kết quả" tables of a run.

Pure functions only (``run_result_tables.result_tables`` + the install check
``pack_checks.check_result_steps``); the step rows are given in their PERSISTED wire
forms (inline records, frame-envelope, TableRef). Red when reverted:

* entries follow the DECLARED order, one per declared step, the last step row wins;
* a skipped / failed / never-run step yields an entry with its status and no rows;
* the declared ``type: table`` output wins over other outputs; else name order;
* rows are aligned with columns (missing key = null), cut at the limit with
  ``truncated`` + the full ``row_count``; cell values pass through raw;
* a spilled table is read through the injected reader; an unreadable one degrades to
  ``unreadable`` for that entry only;
* a definition without ``result_steps`` yields nothing;
* an item ``{"step", "columns"}`` shows its table in the DECLARED column order (F-4 /
  AD-26): a declared column the table lacks is listed with null cells (and logged), the
  table's undeclared columns follow in stored order — never dropped;
* the install check refuses an unknown / duplicate / malformed declaration and the
  loader runs it.
Synthetic data only.
"""
from __future__ import annotations

import pytest

from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND, TABLE_REF_KIND
from services.runtime.run_result_tables import result_tables
from services.runtime.workforce_seed.pack_checks import check_result_steps

ROWS = [{"key": "A1", "amount": 1500000, "paid": True, "note": None},
        {"key": "A2", "amount": 20.5, "paid": False, "extra": {"n": 1}}]


def _definition(*result_steps: str | dict, **extra) -> dict:
    steps = [
        {"id": "s1", "title": "Bảng một"},
        {"id": "s2", "title": "Kết luận",
         "config": {"skill_spec": {"outputs": [{"name": "zz_decisions", "type": "table"},
                                               {"name": "aa_other", "type": "table"}]}}},
        {"id": "s3"},
        {"id": "s4", "title": "Bỏ qua"},
    ]
    return {"steps": steps, "result_steps": list(result_steps), **extra}


def _row(step_id: str, status: str = "succeeded", outputs=None) -> dict:
    return {"step_id": step_id, "status": status, "outputs_json": outputs}


def test_entries_follow_declared_order_with_status_and_no_invented_rows():
    steps = [_row("s1", outputs={"table": ROWS}), _row("s4", "skipped"),
             _row("s2", "failed")]
    out = result_tables(steps, _definition("s4", "s1", "s2", "s3"))
    assert [(e["step_id"], e["status"]) for e in out] == [
        ("s4", "skipped"), ("s1", "succeeded"), ("s2", "failed"), ("s3", "not_run")]
    assert [e["title"] for e in out] == ["Bỏ qua", "Bảng một", "Kết luận", "s3"]
    for entry in (out[0], out[2], out[3]):
        assert entry["rows"] == [] and entry["columns"] == [] and entry["row_count"] == 0
    table = out[1]
    assert table["columns"] == ["key", "amount", "paid", "note", "extra"]
    assert table["rows"] == [["A1", 1500000, True, None, None],
                             ["A2", 20.5, False, None, {"n": 1}]]
    assert table["row_count"] == 2 and table["truncated"] is False


def test_the_last_row_of_a_step_wins():
    steps = [_row("s1", "failed"), _row("s1", outputs={"table": ROWS[:1]})]
    (entry,) = result_tables(steps, _definition("s1"))
    assert entry["status"] == "succeeded" and entry["row_count"] == 1


def test_declared_table_output_wins_then_name_order():
    other = [{"x": 1}]
    decisions = [{"check_id": "c", "reason": "r"}]
    out = result_tables([_row("s2", outputs={"aa_other": other, "zz_decisions": decisions}),
                         _row("s3", outputs={"b": decisions, "a": other, "n": 3})],
                        _definition("s2", "s3"))
    assert out[0]["columns"] == ["check_id", "reason"]
    assert out[1]["columns"] == ["x"]


def test_declared_empty_table_is_a_table_and_no_table_is_said():
    out = result_tables([_row("s2", outputs={"zz_decisions": []}),
                         _row("s3", outputs={"text": "done", "count": 2})],
                        _definition("s2", "s3"))
    assert out[0]["status"] == "succeeded" and out[0]["rows"] == []
    assert out[1]["status"] == "no_table" and out[1]["rows"] == []


def test_rows_are_cut_at_the_limit_and_say_so():
    many = [{"i": i} for i in range(7)]
    (entry,) = result_tables([_row("s1", outputs={"t": many})], _definition("s1"), max_rows=5)
    assert entry["rows"] == [[i] for i in range(5)]
    assert entry["row_count"] == 7 and entry["truncated"] is True


def test_frame_envelope_keeps_its_columns():
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["key", "amount"], "records": []}
    (entry,) = result_tables([_row("s1", outputs={"t": env})], _definition("s1"))
    assert entry["columns"] == ["key", "amount"] and entry["rows"] == []


def test_spilled_table_is_read_through_the_reader_and_unreadable_degrades():
    ref = {"__kind__": TABLE_REF_KIND, "rows": 900, "columns": ["key", "amount"],
           "uri": "spill/run/s1/t.parquet"}
    seen: list[int] = []

    def reader(value: dict, limit: int) -> list[dict]:
        seen.append(limit)
        return [{"key": "A1", "amount": 1}]

    (entry,) = result_tables([_row("s1", outputs={"t": ref})], _definition("s1"),
                             read_spilled=reader)
    assert seen == [200]
    assert entry["rows"] == [["A1", 1]] and entry["row_count"] == 900
    assert entry["truncated"] is True

    def broken(value: dict, limit: int) -> list[dict]:
        raise OSError("object missing")

    out = result_tables([_row("s1", outputs={"t": ref}), _row("s3", outputs={"t": ROWS})],
                        _definition("s1", "s3"), read_spilled=broken)
    assert [e["status"] for e in out] == ["unreadable", "succeeded"]


def test_no_declaration_means_no_tables():
    assert result_tables([_row("s1", outputs={"t": ROWS})], {"steps": [{"id": "s1"}]}) == []
    assert result_tables([], None) == []


def test_declared_columns_set_the_order_missing_listed_extra_appended(caplog):
    # stored order of ROWS: key, amount, paid, note, extra
    declared = {"step": "s1", "columns": ["paid", "absent", "key"]}
    out = result_tables([_row("s1", outputs={"t": ROWS}), _row("s3", outputs={"t": ROWS})],
                        _definition(declared, "s3"))
    assert out[0]["columns"] == ["paid", "absent", "key", "amount", "note", "extra"]
    assert out[0]["rows"] == [[True, None, "A1", 1500000, None, None],
                              [False, None, "A2", 20.5, None, {"n": 1}]]
    assert "absent" in caplog.text  # a declared column the table lacks is said, not hidden
    assert out[1]["columns"] == ["key", "amount", "paid", "note", "extra"]  # undeclared
    (entry,) = result_tables([_row("s1", outputs={"t": ROWS})],
                             _definition({"step": "s1"}))
    assert entry["columns"] == ["key", "amount", "paid", "note", "extra"]


def test_declared_columns_order_a_spilled_and_an_enveloped_table():
    ref = {"__kind__": TABLE_REF_KIND, "rows": 1, "columns": ["key", "amount"],
           "uri": "spill/run/s1/t.parquet"}
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["key", "amount"],
           "records": [{"key": "A1", "amount": 1}]}
    out = result_tables([_row("s1", outputs={"t": ref}), _row("s3", outputs={"t": env})],
                        _definition({"step": "s1", "columns": ["amount"]},
                                    {"step": "s3", "columns": ["amount", "key"]}),
                        read_spilled=lambda _v, _n: [{"key": "A1", "amount": 1}])
    assert [(e["columns"], e["rows"]) for e in out] == [
        (["amount", "key"], [[1, "A1"]]), (["amount", "key"], [[1, "A1"]])]


@pytest.mark.parametrize("declared", [
    [], "s1", ["s1", "s1"], ["s1", ""], [1],
    [{"step": "s1", "columns": []}], [{"step": "s1", "columns": ["a", "a"]}],
    [{"step": "s1", "columns": ["a", ""]}], [{"step": "s1", "columns": "a"}],
    [{"step": "s1", "columns": [1]}], [{"columns": ["a"]}], [{"step": ""}],
    [{"step": "s1", "cols": ["a"]}], ["s1", {"step": "s1", "columns": ["a"]}]])
def test_install_check_refuses_a_malformed_declaration(declared):
    with pytest.raises(ValueError, match="result_steps"):
        check_result_steps({"steps": [{"id": "s1"}], "result_steps": declared})


def test_install_check_refuses_an_unknown_step_and_accepts_a_valid_one():
    with pytest.raises(ValueError, match=r"\['s9'\]"):
        check_result_steps(_definition("s1", "s9"))
    check_result_steps(_definition("s3", "s1"))  # no raise
    check_result_steps(_definition({"step": "s3", "columns": ["a", "b"]}, {"step": "s1"},
                                   "s2"))  # object form, mixed with ids: no raise
    with pytest.raises(ValueError, match=r"\['s9'\]"):
        check_result_steps(_definition({"step": "s9", "columns": ["a"]}))
    check_result_steps({"steps": [{"id": "s1"}]})  # absent = nothing to check


def test_the_loader_runs_the_check_at_install():
    from services.runtime.workforce_seed import loader

    pack = {"pack_id": "p", "mcp_servers": []}
    workflow = {"id": "wf", "definition": {"steps": [{"id": "a", "type": "approval"}],
                                           "result_steps": ["b"]}}
    with pytest.raises(loader.PackValidationError, match="result_steps"):
        loader._validate_workflow(pack, workflow, tools={})
