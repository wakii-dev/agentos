"""#1850 — ``reconcile`` time-window match (optional ``time_fields`` + ``time_window_seconds``).

Rows pair on the key AND ``|left.time - right.time| <= window``, one-to-one, nearest time first,
ties by input order; absent params ⇒ byte-identical to the plain key join. Generic data only.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest


from services.runtime.operations.base import OpContext, OperationError
from services.runtime.operations.reconcile import execute
from services.runtime.specs.expr_engine import ExprEngine

WIN = {"time_fields": {"left": "t", "right": "ts"}, "time_window_seconds": 60}


def _run(params: dict, left: list[dict], right: list[dict]) -> pd.DataFrame:
    data = {"left": pd.DataFrame(left), "right": pd.DataFrame(right)}
    return asyncio.run(execute({"key": ["k"], **params}, data, OpContext(expr=ExprEngine())))


def _rows(out: pd.DataFrame, *cols: str) -> list[tuple]:
    return sorted((tuple(None if pd.isna(v) else v for v in r)
                   for r in out[list(cols)].itertuples(index=False, name=None)), key=str)


def test_window_match_pairs_inside_and_reports_the_delta():
    out = _run(WIN, [{"k": "a", "l": 1, "t": "2026-11-01T09:00:00+07:00"}],
               [{"k": "a", "r": 1, "ts": "2026-11-01T02:00:45Z"}])
    assert out["_match"].tolist() == ["match"]
    assert out["_time_delta_seconds"].tolist() == [45.0]


def test_outside_window_lands_missing_on_both_sides():
    out = _run(WIN, [{"k": "a", "l": 1, "t": "2026-11-01T09:00:00Z"}],
               [{"k": "a", "r": 1, "ts": "2026-11-01T09:01:01Z"}])
    assert _rows(out, "l", "r", "_match") == [(1.0, None, "missing_right"),
                                              (None, 1.0, "missing_left")]
    assert out["_time_delta_seconds"].isna().all()


def test_duplicate_keys_pair_one_to_one_and_do_not_inflate():
    left = [{"k": "a", "l": i, "t": f"2026-11-01T09:00:{i:02d}Z"} for i in range(2)]
    right = [{"k": "a", "r": i, "ts": f"2026-11-01T09:00:{i:02d}Z"} for i in range(3)]
    out = _run(WIN, left, right)
    # the plain join would give 2 × 3 = 6 matched rows
    assert len(out) == 3
    assert _rows(out, "l", "r", "_match") == [(0.0, 0.0, "match"), (1.0, 1.0, "match"),
                                              (None, 2.0, "missing_left")]


def test_nearest_time_wins_over_input_order():
    left = [{"k": "a", "l": 0, "t": "2026-11-01T09:00:00Z"}]
    right = [{"k": "a", "r": 0, "ts": "2026-11-01T09:00:50Z"},
             {"k": "a", "r": 1, "ts": "2026-11-01T09:00:05Z"}]
    out = _run(WIN, left, right)
    matched = out[out["_match"] == "match"]
    assert matched["r"].tolist() == [1] and matched["_time_delta_seconds"].tolist() == [5.0]


def test_tie_is_broken_by_input_order():
    left = [{"k": "a", "l": 0, "t": "2026-11-01T09:00:00Z"}]
    right = [{"k": "a", "r": 0, "ts": "2026-11-01T08:59:50Z"},
             {"k": "a", "r": 1, "ts": "2026-11-01T09:00:10Z"}]
    out = _run(WIN, left, right)
    assert out.loc[out["_match"] == "match", "r"].tolist() == [0]


def test_naive_time_is_read_as_utc():
    out = _run(WIN, [{"k": "a", "t": "2026-11-01 09:00:00"}],
               [{"k": "a", "ts": "2026-11-01T16:00:30+07:00"}])
    assert out["_time_delta_seconds"].tolist() == [30.0]


def test_compare_fields_still_apply_to_window_pairs():
    out = _run({**WIN, "compare_fields": ["v"]},
               [{"k": "a", "v": 1, "t": "2026-11-01T09:00:00Z"}],
               [{"k": "a", "v": 2, "ts": "2026-11-01T09:00:00Z"}])
    assert out["_match"].tolist() == ["mismatch"]


@pytest.mark.parametrize("params", [
    {"compare_fields": ["v"], "tolerance": 0.5},
    {"compare_fields": [], "key_normalize": ["trim", "upper"]},
    {"compare_fields": ["v"], "on_mismatch": "drop"},
])
def test_without_window_params_output_is_identical(params):
    left = [{"k": "a", "v": 1, "t": "x"}, {"k": "a", "v": 2, "t": "y"}, {"k": " b", "v": 3}]
    right = [{"k": "a", "v": 1, "ts": "z"}, {"k": "c", "v": 4}, {"k": "B", "v": 3}]
    plain = _run(params, left, right)
    explicit_none = _run({**params, "time_fields": None, "time_window_seconds": None},
                         left, right)
    pd.testing.assert_frame_equal(plain, explicit_none)
    assert "_time_delta_seconds" not in plain.columns
    assert plain.attrs == explicit_none.attrs


def test_bad_time_value_fails_loud_naming_the_column():
    with pytest.raises(OperationError, match="right time column 'ts'"):
        _run(WIN, [{"k": "a", "t": "2026-11-01T09:00:00Z"}], [{"k": "a", "ts": "hôm qua"}])


def test_missing_time_column_and_half_config_fail_loud():
    with pytest.raises(OperationError, match="left missing time column 't'"):
        _run(WIN, [{"k": "a"}], [{"k": "a", "ts": "2026-11-01T09:00:00Z"}])
    with pytest.raises(OperationError, match="time_fields"):
        _run({"time_window_seconds": 5}, [{"k": "a"}], [{"k": "a"}])
    with pytest.raises(OperationError, match="time_window_seconds"):
        _run({**WIN, "time_window_seconds": -1}, [{"k": "a"}], [{"k": "a"}])


def test_empty_side_puts_every_row_of_the_other_in_its_missing_bucket():
    out = _run(WIN, [], [{"k": "a", "ts": "2026-11-01T09:00:00Z"}])
    assert out["_match"].tolist() == ["missing_left"]
