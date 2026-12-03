"""Step notes on ``GET /runs/{id}/summary`` (spec hr-16-work-assignment-decision AD-13, #1931).

A step that skipped an op for lack of input rows, or made no file for a ``split_by``, wrote that in
``outputs["_warnings"]``; nothing read it back, so the run looked like a silent success. Red when
reverted:

* ``collect_notes`` returns the distinct ``_warnings`` of the steps, in step order, last row of a
  step id winning, bounded in count and length; non-string / blank items and steps without
  warnings are ignored;
* the route serves them as ``notes`` — and only when there are some (no key otherwise).
Synthetic data only.
"""
from __future__ import annotations

import asyncio

from services.api import routes_run_summary, routes_runs, routes_runs_views
from services.runtime import run_result_tables, run_step_notes, run_summary
from services.runtime.run_step_notes import NOTE_MAX_CHARS, NOTES_MAX, collect_notes
from services.runtime.specs.empty_passthrough import EMPTY_INPUT_WARNING


def _step(step_id: str, warnings=None, **outputs) -> dict:
    out = dict(outputs)
    if warnings is not None:
        out["_warnings"] = warnings
    return {"step_id": step_id, "status": "succeeded", "outputs_json": out}


def test_notes_are_the_distinct_warnings_in_step_order():
    steps = [
        _step("s1", [EMPTY_INPUT_WARNING]),
        _step("s2"),
        _step("s3", [EMPTY_INPUT_WARNING, "split_by 'shop': bảng không có dòng nào nên không tạo file."]),
    ]
    assert collect_notes(steps) == [
        EMPTY_INPUT_WARNING, "split_by 'shop': bảng không có dòng nào nên không tạo file."]


def test_the_last_row_of_a_step_wins_and_junk_is_ignored():
    steps = [
        _step("s1", ["old note"]),
        _step("s1", ["new note", "  ", 7, None]),
        {"step_id": "s2", "status": "failed", "outputs_json": None},
        {"step_id": "s3", "status": "succeeded", "outputs_json": {"_warnings": "not a list"}},
    ]
    assert collect_notes(steps) == ["new note"]


def test_notes_are_bounded():
    many = [_step(f"s{i}", [f"note {i}"]) for i in range(NOTES_MAX + 5)]
    assert len(collect_notes(many)) == NOTES_MAX
    long = collect_notes([_step("s1", ["x" * (NOTE_MAX_CHARS + 50)])])[0]
    assert len(long) == NOTE_MAX_CHARS and long.endswith("…")


def _serve(monkeypatch, steps, titles=None):
    class _Store:
        def get_run(self, run_id):
            return {"run_id": run_id, "status": "succeeded"}

        def list_steps(self, run_id):
            return steps

    monkeypatch.setattr(routes_runs, "_get_store", lambda: _Store())
    monkeypatch.setattr(routes_runs_views, "_run_visible_to", lambda run, p: True)
    monkeypatch.setattr(run_summary, "load", lambda run_id, store=None: {
        "run_id": run_id, "numbers": {"counts": {"result_rows": 0}}, "narrative_status": "none"})
    monkeypatch.setattr(run_result_tables, "load_results", lambda *a, **k: None)
    monkeypatch.setattr(routes_run_summary, "_step_titles", lambda *a: titles or {})
    assert run_step_notes  # the route imports the same module
    return asyncio.run(routes_run_summary.get_run_summary("run-1", p=None))


def test_route_serves_notes_when_a_step_left_some(monkeypatch):
    served = _serve(monkeypatch, [_step("s1", [EMPTY_INPUT_WARNING])])
    assert served["notes"] == [EMPTY_INPUT_WARNING]
    assert served["numbers"] == {"counts": {"result_rows": 0}}


def test_route_has_no_notes_key_when_no_step_left_one(monkeypatch):
    assert "notes" not in _serve(monkeypatch, [_step("s1"), _step("s2", [])])


# ── hr-07b AD-27: a note names the steps that left it ────────────────────────


def test_a_note_names_its_steps_once_with_the_rest_counted():
    titles = {f"s{i}": f"Bước {i}" for i in range(1, 6)}
    steps = [_step(f"s{i}", [EMPTY_INPUT_WARNING]) for i in range(1, 6)]
    assert collect_notes(steps, titles) == [
        f"{EMPTY_INPUT_WARNING} («Bước 1», «Bước 2», «Bước 3» và 2 bước khác)"]


def test_without_titles_a_note_is_its_bare_text():
    assert collect_notes([_step("s1", [EMPTY_INPUT_WARNING])], {}) == [EMPTY_INPUT_WARNING]


def test_step_titles_skips_steps_without_one():
    assert run_step_notes.step_titles({"steps": [{"id": "a", "title": "A"}, {"id": "b"}]}) \
        == {"a": "A"}


def test_route_names_the_step_of_a_note(monkeypatch):
    served = _serve(monkeypatch, [_step("s1", [EMPTY_INPUT_WARNING])], {"s1": "Gửi tin"})
    assert served["notes"] == [f"{EMPTY_INPUT_WARNING} («Gửi tin»)"]
