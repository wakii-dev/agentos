"""Whole-table primitives of the expression language (#1897, #1899): sort_rows, dedupe_rows,
coverage_by. They replace nested comprehensions that hit the engine's ceiling at ~70 rows."""
from __future__ import annotations

import random

import pytest

from services.runtime.specs.expr_engine import ExprEngine, ExprLimitError, ExprSyntaxError

ENGINE = ExprEngine()


def ev(expr: str, **ctx):
    return ENGINE.evaluate(expr, ctx)


def test_sort_rows_is_stable_by_cell_text_and_a_missing_column_sorts_first():
    rows = [{"t": "b", "i": 1}, {"t": "a", "i": 2}, {"i": 3}, {"t": "a", "i": 4}]
    assert [r["i"] for r in ev("sort_rows(rows, 't')", rows=rows)] == [3, 2, 4, 1]
    assert ev("sort_rows(rows, 't')", rows=None) == []


def _pairwise(rows, keys, window):
    """The nested comprehension these replace, as the behaviour they must keep."""
    out = []
    for i, r in enumerate(rows):
        dup = any(all(str(q[k]) == str(r[k]) for k in keys) and r["s"] > 0
                  and 0 <= r["s"] - q["s"] <= window for q in rows[:i])
        if not dup:
            out.append(r)
    return out


@pytest.mark.parametrize("seed", range(5))
def test_dedupe_rows_matches_the_pairwise_rule_at_any_order(seed):
    rng = random.Random(seed)
    rows = [{"i": i, "k": rng.choice("ab"), "s": rng.choice([0, 100, 103, 110, 111, 130])}
            for i in range(200)]
    got = ev("dedupe_rows(rows, ['k'], 's', 10)", rows=rows)
    assert got == _pairwise(rows, ["k"], 10)


def test_dedupe_rows_a_dropped_row_still_extends_the_window():
    rows = [{"k": "a", "s": 100}, {"k": "a", "s": 108}, {"k": "a", "s": 116}]
    assert ev("dedupe_rows(rows, ['k'], 's', 10)", rows=rows) == [rows[0]]


def test_dedupe_rows_without_a_time_keeps_the_first_of_each_key():
    rows = [{"a": 1.0, "b": "x"}, {"a": 1, "b": "x"}, {"a": 1, "b": "y"}]
    assert ev("dedupe_rows(rows, ['a', 'b'])", rows=rows) == [rows[0], rows[2]]


def test_a_table_far_over_the_comprehension_ceiling_works():
    rows = [{"k": str(i), "s": i + 1} for i in range(6000)]
    assert len(ev("dedupe_rows(rows, ['k'], 's', 10)", rows=rows)) == 6000
    assert len(ev("sort_rows(rows, 'k')", rows=rows)) == 6000
    assert ev("coverage_by(rows, 'x', 'y')", rows=rows) == []


@pytest.mark.parametrize("expr", [
    "dedupe_rows(rows, [])", "dedupe_rows(rows, 'k')", "dedupe_rows(rows, ['k'], 's')",
    "dedupe_rows(rows, ['k'], 's', -1)", "dedupe_rows(rows, ['k'], 's', 'x')",
    "dedupe_rows(5, ['k'])", "sort_rows('abc', 'k')", "sort_rows([1], 'k')",
])
def test_a_shape_they_cannot_read_fails_loud(expr):
    with pytest.raises(ExprSyntaxError):
        ev(expr, rows=[{"k": 1}])


def test_coverage_compares_rows_with_the_reported_total_and_unknown_is_not_zero():
    rows = [{"src": "b", "tot": "261"}, {"src": "b", "tot": "261"}, {"src": "a", "tot": 1},
            {"src": "c", "tot": ""}, {"src": "d", "tot": float("nan")}, {"src": "", "tot": 9}]
    got = ev("coverage_by(rows, 'src', 'tot')", rows=rows)
    assert got == [
        {"source": "a", "read": 1, "total": 1, "unread": 0},
        {"source": "b", "read": 2, "total": 261, "unread": 259},
        {"source": "c", "read": 1, "total": None, "unread": None},
        {"source": "d", "read": 1, "total": None, "unread": None}]
    with pytest.raises(ExprSyntaxError):
        ev("coverage_by(rows, 'src', 'tot')", rows=[{"src": "a", "tot": "many"}])


def test_the_engine_limit_error_names_the_ceiling():
    """#1897: a nested comprehension over a large table still stops, and says why."""
    with pytest.raises(ExprLimitError, match="vượt trần an toàn") as err:
        ev("[1 for a in rows for b in rows]", rows=list(range(100)))
    assert "5000" in str(err.value) and "dedupe_rows" in str(err.value)


# --- collapse_runs (#1881) ----------------------------------------------------------------------

def test_collapse_runs_merges_only_consecutive_equal_rows_and_keeps_the_ids():
    rows = [{"a": "x", "s": 200, "t": "1", "id": "i1"}, {"a": "x", "s": 200.0, "t": "2", "id": "i2"},
            {"a": "y", "s": 200, "t": "3", "id": "i3"}, {"a": "x", "s": 200, "t": "4", "id": "i4"}]
    out = ev("collapse_runs(rows, ['a', 's'], 't', 'id')", rows=rows)
    assert [(r["a"], r["run_count"], r["run_first"], r["run_last"], r["run_ids"]) for r in out] == [
        ("x", 2, "1", "2", ["i1", "i2"]), ("y", 1, "3", "3", ["i3"]), ("x", 1, "4", "4", ["i4"])]
    assert "run_count" not in rows[0]  # the caller's rows are not touched
    assert ev("collapse_runs(rows, ['a'], 't', 'id')", rows=None) == []


def test_collapse_runs_fails_loud_on_a_row_without_a_key_column():
    """A missing key would read as blank and merge unrelated rows."""
    with pytest.raises(ExprSyntaxError, match="no column 'a'"):
        ev("collapse_runs(rows, ['a'], 't', 'id')", rows=[{"t": "1", "id": "i1"}])
    with pytest.raises(ExprSyntaxError, match="non-empty list"):
        ev("collapse_runs(rows, [], 't', 'id')", rows=[])


def test_collapse_runs_has_no_ceiling_of_its_own():
    rows = [{"a": str(i // 3), "t": str(i), "id": str(i)} for i in range(20000)]
    assert len(ev("collapse_runs(rows, ['a'], 't', 'id')", rows=rows)) == 6667
