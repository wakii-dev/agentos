"""``plan_time_slices`` operation (spec ams-log-trace-multi-chain T-9, R-14, R-19, AD-13).

Generic Orchestration step: time-bucket counts → time slices for a fan-out. Pure op, no DB,
no schema dependency (the schema entry is owned by another stage). Red when the op is reverted.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

BASE = {"interval_seconds": 300, "target": 100, "max_slices": 50}


def _ts(minute: int, hour: int = 10) -> str:
    return f"2026-11-12T{hour:02d}:{minute:02d}:00+07:00"


def _run(rows, **params):
    from services.runtime.operations.plan_time_slices import execute

    frame = pd.DataFrame(rows)
    return asyncio.run(execute({**BASE, **params}, frame, OpContext(expr=ExprEngine())))


def _slices(out: pd.DataFrame) -> list[tuple]:
    return list(zip(out["from"], out["to"], out["expected"], out["dense"]))


def test_registered_kind():
    from services.runtime.operations import known_kinds

    assert "plan_time_slices" in set(known_kinds())


def test_contiguous_buckets_merge_while_sum_within_target():
    out = _run([{"ts": _ts(0), "count": 40}, {"ts": _ts(5), "count": 50},
                {"ts": _ts(10), "count": 20}, {"ts": _ts(15), "count": 30}])
    assert _slices(out) == [(_ts(0), _ts(10), 90, False), (_ts(10), _ts(20), 50, False)]
    assert out["slice_index"].tolist() == [0, 1]
    assert list(out.columns) == ["from", "to", "expected", "dense", "slice_index"]


def test_sum_exactly_target_still_merges():
    out = _run([{"ts": _ts(0), "count": 60}, {"ts": _ts(5), "count": 40}])
    assert _slices(out) == [(_ts(0), _ts(10), 100, False)]


def test_gap_closes_slice_and_empty_time_is_never_queried():
    out = _run([{"ts": _ts(0), "count": 10}, {"ts": _ts(15), "count": 10}])
    assert _slices(out) == [(_ts(0), _ts(5), 10, False), (_ts(15), _ts(20), 10, False)]


def test_dense_bucket_is_its_own_slice():
    out = _run([{"ts": _ts(0), "count": 30}, {"ts": _ts(5), "count": 500},
                {"ts": _ts(10), "count": 30}, {"ts": _ts(15), "count": 30}])
    assert _slices(out) == [(_ts(0), _ts(5), 30, False), (_ts(5), _ts(10), 500, True),
                            (_ts(10), _ts(20), 60, False)]
    assert out["dense"].dtype == bool


def test_zero_count_buckets_are_skipped_and_act_as_gap():
    out = _run([{"ts": _ts(0), "count": 10}, {"ts": _ts(5), "count": 0},
                {"ts": _ts(10), "count": 10}])
    assert _slices(out) == [(_ts(0), _ts(5), 10, False), (_ts(10), _ts(15), 10, False)]


def test_partitions_planned_independently_with_carry_columns():
    rows = [
        {"src": "b", "srv": "s-b", "tl": "t-b", "ts": _ts(0), "count": 70},
        {"src": "a", "srv": "s-a", "tl": "t-a", "ts": _ts(0), "count": 70},
        {"src": "a", "srv": "s-a", "tl": "t-a", "ts": _ts(5), "count": 70},
        {"src": "b", "srv": "s-b", "tl": "t-b", "ts": _ts(5), "count": 20},
    ]
    out = _run(rows, partition_by=["src"], carry=["srv", "tl"])
    assert list(out.columns) == ["src", "srv", "tl", "from", "to", "expected", "dense",
                                 "slice_index"]
    assert out[["src", "srv", "tl", "expected", "slice_index"]].values.tolist() == [
        ["a", "s-a", "t-a", 70, 0], ["a", "s-a", "t-a", 70, 1], ["b", "s-b", "t-b", 90, 0]]


def test_carry_not_constant_within_partition_fails_loud():
    rows = [{"src": "a", "srv": "x", "ts": _ts(0), "count": 1},
            {"src": "a", "srv": "y", "ts": _ts(5), "count": 1}]
    with pytest.raises(OperationError, match="mang theo"):
        _run(rows, partition_by=["src"], carry=["srv"])


def test_max_slices_exceeded_fails_loud_never_truncates():
    rows = [{"ts": _ts(m), "count": 10} for m in (0, 10, 20, 30)]  # 4 isolated buckets
    assert len(_run(rows, max_slices=4)) == 4
    with pytest.raises(OperationError, match="max_slices"):
        _run(rows, max_slices=3)


def test_max_slices_counts_over_all_partitions():
    rows = [{"src": s, "ts": _ts(m), "count": 10} for s in ("a", "b") for m in (0, 10)]
    with pytest.raises(OperationError, match="cần 4 lát"):
        _run(rows, partition_by=["src"], max_slices=3)


def test_window_clamps_first_and_last_edges_and_drops_outside_buckets():
    rows = [{"ts": _ts(55, 9), "count": 5}, {"ts": _ts(0), "count": 10},
            {"ts": _ts(5), "count": 10}, {"ts": _ts(10), "count": 10}]
    out = _run(rows, window_from="2026-11-12T03:02:00+00:00",
               window_to="2026-11-12T10:12:30+07:00")
    # the 09:55 bucket ends at 10:00 ≤ window_from (10:02 local) ⇒ dropped
    assert _slices(out) == [("2026-11-12T10:02:00+07:00", "2026-11-12T10:12:30+07:00", 30,
                             False)]


def test_output_independent_of_input_order():
    rows = [{"src": s, "ts": _ts(m), "count": c}
            for s, m, c in [("a", 0, 40), ("a", 5, 40), ("a", 10, 40), ("b", 20, 300),
                            ("b", 0, 5)]]
    first = _run(rows, partition_by=["src"])
    second = _run(list(reversed(rows)), partition_by=["src"])
    pd.testing.assert_frame_equal(first, second)


def test_empty_input_gives_empty_output_with_columns():
    out = _run({"ts": [], "count": []}, partition_by=[])
    assert out.empty
    assert list(out.columns) == ["from", "to", "expected", "dense", "slice_index"]


def test_custom_column_names_and_naive_times_and_timestamps():
    rows = [{"bucket": pd.Timestamp("2026-11-12 10:00"), "n": 3},
            {"bucket": pd.Timestamp("2026-11-12 10:01"), "n": 4}]
    out = _run(rows, ts_column="bucket", count_column="n", interval_seconds=60)
    assert _slices(out) == [("2026-11-12T10:00:00", "2026-11-12T10:02:00", 7, False)]


@pytest.mark.parametrize("params,match", [
    ({"interval_seconds": 0}, "interval_seconds"),
    ({"target": True}, "target"),
    ({"max_slices": -1}, "max_slices"),
    ({"partition_by": "src"}, "partition_by"),
    ({"carry": ["from"]}, "đầu ra"),
    ({"ts_column": "missing"}, "thiếu cột"),
    ({"window_from": _ts(10), "window_to": _ts(0)}, "window_from"),
])
def test_bad_params_fail_loud(params, match):
    with pytest.raises(OperationError, match=match):
        _run([{"ts": _ts(0), "count": 1}], **params)


@pytest.mark.parametrize("rows,match", [
    ([{"ts": "yesterday", "count": 1}], "ISO-8601"),
    ([{"ts": _ts(0), "count": -1}], "số nguyên"),
    ([{"ts": _ts(0), "count": 1.5}], "số nguyên"),
    ([{"ts": _ts(0), "count": None}], "số lượng"),
    ([{"ts": _ts(0), "count": 1}, {"ts": _ts(0), "count": 2}], "trùng"),
    ([{"ts": _ts(0), "count": 1}, {"ts": "2026-11-12T10:05:00", "count": 1}], "múi giờ"),
])
def test_bad_buckets_fail_loud(rows, match):
    with pytest.raises(OperationError, match=match):
        _run(rows)


def test_requires_one_table():
    from services.runtime.operations.plan_time_slices import execute

    with pytest.raises(OperationError, match="một bảng"):
        asyncio.run(execute(BASE, [pd.DataFrame()], OpContext(expr=ExprEngine())))


def test_code_is_generic_no_source_names():
    """R-19: the op names no data source and no 'log' — it slices any time histogram."""
    src = Path(__file__).resolve().parents[1] / "runtime/operations/plan_time_slices.py"
    text = src.read_text(encoding="utf-8").lower().replace("ams-log-trace-multi-chain", "")
    assert "log" not in text  # the spec slug above is the only allowed mention
