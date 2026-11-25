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
  loader runs it;
* display metadata (spec chat-run-result-tables §1–§2): declared ``labels`` /
  ``value_labels`` / ``headline`` / ``key_columns`` come out as ``column_labels``
  (aligned, null = unlabelled), ``value_labels``, ``headline_column``, ``key_columns``;
  undeclared ⇒ none of those keys (R-8); rows stay raw; the install check refuses a
  column the item's ``columns`` does not list, an empty / over-long label, headline /
  key_columns off the first item, key_columns without headline / over 8 / duplicated;
  at run time a bad key is dropped ALONE and logged without its value (AD-8).
Synthetic data only.
"""
from __future__ import annotations

import pytest

from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND, TABLE_REF_KIND
from services.runtime.run_result_tables import (
    ResultEntry,
    declared_result_entries,
    result_tables,
)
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


# ── display metadata (spec chat-run-result-tables §1–§2) ─────────────────────
_META = {"step": "s1", "columns": ["paid", "key"],
         "labels": {"key": "Mã", "paid": "Đã trả"},
         "value_labels": {"paid": {"true": "Có"}, "key": {"A1": "Đơn A1"}},
         "headline": "key", "key_columns": ["paid"]}
_NEW_KEYS = {"column_labels", "value_labels", "headline_column", "key_columns"}


def test_declared_metadata_is_served_aligned_and_rows_stay_raw():
    out = result_tables([_row("s1", outputs={"t": ROWS}), _row("s4", "skipped")],
                        _definition(dict(_META), {"step": "s4", "columns": ["a"],
                                                  "labels": {"a": "Cột A"}}))
    table = out[0]
    assert table["columns"] == ["paid", "key", "amount", "note", "extra"]
    assert table["column_labels"] == ["Đã trả", "Mã", None, None, None]
    assert table["value_labels"] == {"paid": {"true": "Có"}, "key": {"A1": "Đơn A1"}}
    assert table["headline_column"] == "key" and table["key_columns"] == ["paid"]
    assert table["rows"][0][:2] == [True, "A1"]  # raw values, never relabelled
    assert out[1]["status"] == "skipped" and out[1]["column_labels"] == []
    assert "headline_column" not in out[1]


def test_undeclared_metadata_adds_no_key():
    for item in ("s1", {"step": "s1"}, {"step": "s1", "columns": ["key"]}):
        (table,) = result_tables([_row("s1", outputs={"t": ROWS})], _definition(item))
        assert not _NEW_KEYS & set(table)
        assert set(table) == {"step_id", "title", "status", "columns", "rows",
                              "row_count", "truncated"}


def test_declared_entries_are_result_entries():
    entries = declared_result_entries(_definition(dict(_META), "s2"))
    assert entries == [
        ResultEntry(step_id="s1", columns=["paid", "key"], labels=_META["labels"],
                    value_labels=_META["value_labels"], headline="key",
                    key_columns=["paid"]),
        ResultEntry(step_id="s2")]


@pytest.mark.parametrize("bad,dropped", [
    ({"labels": {"absent": "X"}}, {"labels"}),
    ({"labels": {"key": ""}}, {"labels"}),
    ({"value_labels": {"key": {"A1": "x" * 81}}}, {"value_labels"}),
    ({"headline": "absent"}, {"headline", "key_columns"}),
    ({"key_columns": ["paid", "paid"]}, {"key_columns"}),
])
def test_at_run_time_a_bad_metadata_key_is_dropped_alone_and_logged(bad, dropped, caplog):
    item = {**_META, **bad}
    (entry,) = declared_result_entries(_definition(item))
    fields = {"labels": entry.labels, "value_labels": entry.value_labels,
              "headline": entry.headline, "key_columns": entry.key_columns}
    assert {k for k, v in fields.items() if v is None} == dropped
    assert entry.columns == ["paid", "key"]
    assert "s1" in caplog.text and "ignoring invalid display metadata" in caplog.text
    assert "Đơn A1" not in caplog.text and "xxxxx" not in caplog.text  # no values logged
    (table,) = result_tables([_row("s1", outputs={"t": ROWS})], _definition(item))
    assert table["status"] == "succeeded" and table["rows"]  # the table still shows


def test_at_run_time_first_item_only_keys_on_a_later_item_are_dropped():
    later = {"step": "s3", "columns": ["key"], "headline": "key", "key_columns": ["key"],
             "labels": {"key": "Mã"}}
    _first, entry = declared_result_entries(_definition("s1", later))
    assert entry.headline is None and entry.key_columns is None
    assert entry.labels == {"key": "Mã"}


def test_install_check_accepts_declared_metadata():
    check_result_steps(_definition(dict(_META), {"step": "s3", "columns": ["a"],
                                                 "labels": {"a": "A"},
                                                 "value_labels": {"a": {"1": "Một"}}}))
    check_result_steps(_definition({**_META, "key_columns": [f"c{i}" for i in range(8)],
                                    "columns": ["key", *[f"c{i}" for i in range(8)]],
                                    "labels": {"key": "Mã"}, "value_labels": {
                                        "key": {"A1": "x" * 80}}}))


@pytest.mark.parametrize("bad,message", [
    ({"labels": {"absent": "X"}}, r"labels names column\(s\) \['absent'\]"),
    ({"labels": {}}, "labels must be"), ({"labels": {"key": " "}}, "labels must be"),
    ({"labels": {"key": "x" * 81}}, "labels must be"), ({"labels": ["key"]}, "labels must"),
    ({"value_labels": {"absent": {"a": "A"}}}, r"value_labels names column\(s\)"),
    ({"value_labels": {"key": {}}}, "value_labels must be"),
    ({"value_labels": {"key": {"": "A"}}}, "value_labels must be"),
    ({"value_labels": {"key": {"A1": ""}}}, "value_labels must be"),
    ({"value_labels": {"key": "A"}}, "value_labels must be"),
    ({"headline": "absent"}, "headline names column 'absent'"),
    ({"headline": 1}, "headline names column"),
    ({"key_columns": ["absent"]}, r"key_columns names column\(s\) \['absent'\]"),
    ({"key_columns": []}, "key_columns must be"),
    ({"key_columns": ["paid", "paid"]}, "key_columns must be"),
    ({"key_columns": ["paid"] + [f"c{i}" for i in range(8)]}, "key_columns must be"),
])
def test_install_check_refuses_bad_metadata_on_the_first_item(bad, message):
    item = {**_META, **bad}
    with pytest.raises(ValueError, match=message):
        check_result_steps(_definition(item))


def test_install_check_refuses_misplaced_or_columnless_metadata():
    with pytest.raises(ValueError, match="key_columns needs a valid headline"):
        check_result_steps(_definition({k: v for k, v in _META.items() if k != "headline"}))
    with pytest.raises(ValueError, match="headline is valid on the first item only"):
        check_result_steps(_definition("s3", {"step": "s1", "columns": ["key"],
                                              "headline": "key"}))
    with pytest.raises(ValueError, match="key_columns is valid on the first item only"):
        check_result_steps(_definition("s3", {"step": "s1", "columns": ["key"],
                                              "key_columns": ["key"]}))
    with pytest.raises(ValueError, match="labels needs the item's columns"):
        check_result_steps(_definition({"step": "s1", "labels": {"key": "Mã"}}))
    with pytest.raises(ValueError, match="result_steps"):  # unknown item key
        check_result_steps(_definition({**_META, "label": {"key": "Mã"}}))


def test_columns_only_hides_undeclared_columns_and_keeps_missing_declared(caplog):
    declared = {"step": "s1", "columns": ["paid", "absent", "key"], "columns_only": True}
    (entry,) = result_tables([_row("s1", outputs={"t": ROWS})], _definition(declared))
    assert entry["columns"] == ["paid", "absent", "key"]
    assert entry["rows"] == [[True, None, "A1"], [False, None, "A2"]]
    assert "absent" in caplog.text


@pytest.mark.parametrize("extra", [{}, {"columns_only": False}])
def test_columns_only_false_or_absent_keeps_the_default_order(extra):
    (entry,) = result_tables([_row("s1", outputs={"t": ROWS})],
                             _definition({"step": "s1", "columns": ["paid"], **extra}))
    assert entry["columns"] == ["paid", "key", "amount", "note", "extra"]


def test_at_run_time_an_invalid_columns_only_is_dropped_and_logged(caplog):
    item = {"step": "s1", "columns": ["paid"], "columns_only": "yes"}
    (entry,) = result_tables([_row("s1", outputs={"t": ROWS})], _definition(item))
    assert entry["columns"] == ["paid", "key", "amount", "note", "extra"]
    assert "columns_only" in caplog.text


@pytest.mark.parametrize("bad", ["yes", 1])
def test_install_check_refuses_a_non_bool_columns_only(bad):
    with pytest.raises(ValueError, match="columns_only must be true or false"):
        check_result_steps(_definition({"step": "s1", "columns": ["key"],
                                        "columns_only": bad}))


def test_install_check_refuses_columns_only_without_columns_and_accepts_valid():
    with pytest.raises(ValueError, match="columns_only needs the item's columns"):
        check_result_steps(_definition({"step": "s1", "columns_only": True}))
    check_result_steps(_definition({"step": "s1", "columns": ["key"], "columns_only": True}))


# ── hr-07b AD-27: the run summary counts the declared result tables ─────────


def test_result_counts_are_the_rows_of_each_table_by_title_never_a_guess():
    from services.runtime.run_result_tables import result_counts

    ref = {"__kind__": TABLE_REF_KIND, "uri": "s3://b/k", "rows": 40, "columns": ["key"]}
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["key"], "records": ROWS}
    steps = [_row("s1", outputs={"table": ref}), _row("s4", "skipped"),
             _row("s2", outputs={"zz_decisions": env}), _row("s3", "failed")]
    counts = result_counts(steps, _definition("s1", "s4", "s2", "s3"))
    # spilled: its own count, no read · skipped: truly 0 · failed: left out, not 0
    assert counts == {"Bảng một": 40, "Bỏ qua": 0, "Kết luận": 2}


def test_run_summary_counts_result_tables_when_there_is_no_reconcile_or_report():
    from services.runtime import run_summary

    steps = [_row("s1", outputs={"table": ROWS}), _row("s4", "skipped")]
    numbers = run_summary.compute_numbers(steps, _definition("s1", "s4",
                                                             summary_from_results=True))
    assert numbers["counts"] == {"Bảng một": 2, "Bỏ qua": 0}
    text = run_summary.summary_text({"numbers": numbers}, workflow_name="WF", run_id="r1",
                                    link="https://x/runs/r1")
    assert "• Bảng một: 2" in text and "• Bỏ qua: 0" in text


def test_a_report_count_still_wins_over_result_tables():
    from services.runtime import run_summary

    report = {"report": {"row_count": 7, "format": "xlsx"}}
    steps = [_row("s1", outputs={"table": ROWS}), _row("s2", outputs=report)]
    assert run_summary.compute_numbers(steps, _definition("s1"))["counts"] == {"result_rows": 7}


def test_a_workflow_that_does_not_opt_in_keeps_its_summary_as_before():
    """No ``summary_from_results`` ⇒ no counts from the result tables (other flows untouched)."""
    from services.runtime import run_summary

    steps = [_row("s1", outputs={"table": ROWS}), _row("s4", "skipped")]
    assert run_summary.compute_numbers(steps, _definition("s1", "s4"))["counts"] == {}
    assert run_summary.compute_numbers(
        steps, _definition("s1", "s4", summary_from_results="yes"))["counts"] == {}
