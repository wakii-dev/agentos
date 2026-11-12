"""``window`` transform rule (spec ams-inc-15-1-aegis R-10): rows around the rows a row filter
matches, input order kept, short side topped up from the other, flag + row-number columns,
no match → none / all / nearest row by value, fail-loud on bad params; schema entry."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import jsonschema
import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.reconciliation.provenance import RowLineage, attach_lineage, lineage_rows
from services.runtime.specs.expr_engine import ExprEngine

_SCHEMA = (Path(__file__).parents[1] / "runtime/specs/schemas/operation_kinds.schema.json")


def _run(df: pd.DataFrame, rule: dict, rules_before: list | None = None) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={})
    rules = [*(rules_before or []), {"type": "window", **rule}]
    return asyncio.run(transform.execute({"rules": rules}, df, ctx))


def _ledger(n: int = 20, codes: dict | None = None) -> pd.DataFrame:
    """``n`` rows newest-first: id i, minute 59-i, code ``codes.get(i, "Z")``."""
    codes = codes or {}
    return pd.DataFrame({
        "id": list(range(n)),
        "code": [codes.get(i, "Z") for i in range(n)],
        "at": [f"2026-11-01 10:{59 - i:02d}:00" for i in range(n)],
    })


def _match(code: str = "A") -> dict:
    return {"conditions": [{"column": "code", "op": "==", "value": code}]}


def _ids(out: pd.DataFrame) -> list:
    return out["id"].tolist()


def test_match_in_the_middle_keeps_before_and_after_rows():
    out = _run(_ledger(codes={10: "A"}), {**_match(), "before": 5, "after": 5})
    assert _ids(out) == list(range(5, 16))
    assert out.index.tolist() == list(range(11))


def test_match_near_the_top_fills_from_below():
    out = _run(_ledger(codes={2: "A"}), {**_match(), "before": 5, "after": 5,
                                          "fill_other_side": True})
    assert _ids(out) == list(range(0, 11))  # 2 above + match + 8 below (5 + 3 topped up)
    plain = _run(_ledger(codes={2: "A"}), {**_match(), "before": 5, "after": 5})
    assert _ids(plain) == list(range(0, 8))


def test_match_near_the_bottom_fills_from_above():
    out = _run(_ledger(codes={18: "A"}), {**_match(), "before": 5, "after": 5,
                                           "fill_other_side": True})
    assert _ids(out) == list(range(9, 20))  # 9 above + match + 1 below
    assert len(out) == 11


def test_short_table_keeps_every_row():
    out = _run(_ledger(6, codes={3: "A"}), {**_match(), "before": 5, "after": 5,
                                             "fill_other_side": True})
    assert _ids(out) == list(range(6))


def test_several_contiguous_matched_rows_window_around_the_span():
    out = _run(_ledger(codes={8: "A", 9: "A", 10: "A"}), {**_match(), "before": 2, "after": 2})
    assert _ids(out) == list(range(6, 13))


def test_several_non_contiguous_matched_rows_keep_everything_between():
    out = _run(_ledger(codes={5: "A", 12: "A"}),
               {**_match(), "before": 1, "after": 1, "flag_column": "main"})
    assert _ids(out) == list(range(4, 14))
    assert [i for i, f in zip(_ids(out), out["main"]) if f == "x"] == [5, 12]


def test_flag_column_values_and_row_number_column():
    out = _run(_ledger(codes={4: "A"}),
               {**_match(), "before": 1, "after": 1, "flag_column": "Dòng chính",
                "flag_value": "x", "row_number_column": "STT"})
    assert out["Dòng chính"].tolist() == ["", "x", ""]
    assert out["STT"].tolist() == [4, 5, 6]  # 1-based position before the cut
    assert list(out.columns) == ["id", "code", "at", "STT", "Dòng chính"]


def test_row_order_is_kept_after_a_sort_rule():
    df = _ledger(codes={10: "A"}).sample(frac=1, random_state=7).reset_index(drop=True)
    out = _run(df, {**_match(), "before": 3, "after": 3},
               rules_before=[{"type": "sort", "by": [{"field": "at", "order": "desc"}]}])
    assert _ids(out) == list(range(7, 14))


def test_before_and_after_zero_keep_only_the_matched_span():
    out = _run(_ledger(codes={3: "A", 6: "A"}), {**_match(), "before": 0, "after": 0})
    assert _ids(out) == [3, 4, 5, 6]


def test_predicate_form_is_accepted_like_keep_rows():
    out = _run(_ledger(codes={10: "A"}),
               {"predicate": "expr: code == 'A'", "before": 1, "after": 1})
    assert _ids(out) == [9, 10, 11]


def test_no_match_nearest_windows_around_the_closest_moment_unflagged():
    out = _run(_ledger(), {**_match(), "before": 2, "after": 2, "fill_other_side": True,
                           "flag_column": "main", "on_no_match": "nearest",
                           "nearest_column": "at", "nearest_value": "2026-11-01T10:49:20"})
    assert _ids(out) == [8, 9, 10, 11, 12]  # 10:49 = id 10
    assert set(out["main"]) == {""}


def test_no_match_nearest_reads_day_first_moments_and_offsets():
    df = _ledger(5)
    df["at"] = ["01/11/2026 10:59:00", "01/11/2026 10:58:00", "01/11/2026 10:57:00",
                "01/11/2026 10:56:00", "01/11/2026 10:55:00"]
    out = _run(df, {**_match(), "before": 0, "after": 0, "on_no_match": "nearest",
                    "nearest_column": "at", "nearest_value": "2026-11-01T10:56:10+07:00"})
    assert _ids(out) == [3]


def test_no_match_nearest_by_number_ties_go_to_the_upper_row():
    df = pd.DataFrame({"id": [0, 1, 2, 3], "code": ["Z"] * 4, "n": [40, 30, 20, 10]})
    out = _run(df, {**_match(), "before": 0, "after": 1, "on_no_match": "nearest",
                    "nearest_column": "n", "nearest_value": 25})
    assert _ids(out) == [1, 2]


def test_no_match_none_gives_no_rows_and_all_gives_every_row():
    none = _run(_ledger(), {**_match(), "before": 5, "after": 5, "flag_column": "main"})
    assert len(none) == 0 and list(none.columns) == ["id", "code", "at", "main"]
    default = _run(_ledger(), {**_match(), "before": 5, "after": 5, "on_no_match": ""})
    assert len(default) == 0
    every = _run(_ledger(), {**_match(), "before": 5, "after": 5, "on_no_match": "all"})
    assert _ids(every) == list(range(20))


def test_empty_table_gives_an_empty_table():
    out = _run(_ledger(0), {**_match(), "before": 5, "after": 5, "on_no_match": "nearest",
                            "nearest_column": "at", "nearest_value": "2026-11-01"})
    assert len(out) == 0


def test_window_keeps_each_rows_lineage():
    df = _ledger(4, codes={2: "A"})
    marked = attach_lineage(df, [RowLineage(matched_count=i + 1) for i in range(4)])
    out = _run(marked, {**_match(), "before": 1, "after": 0})
    assert [r.matched_count for r in lineage_rows(out)] == [2, 3]


@pytest.mark.parametrize("rule, match", [
    ({"before": -1, "after": 1}, "before"),
    ({"before": 1}, "after"),
    ({"before": True, "after": 1}, "before"),
    ({"before": "two", "after": 1}, "before"),
    ({"before": 1, "after": 1, "on_no_match": "nearby"}, "on_no_match"),
    ({"before": 1, "after": 1, "flag_column": "code"}, "flag_column"),
    ({"before": 1, "after": 1, "row_number_column": "id"}, "row_number_column"),
    ({"before": 1, "after": 1, "flag_column": "f", "row_number_column": "f"}, "trùng"),
    ({"before": 1, "after": 1, "fill_other_side": "yes"}, "fill_other_side"),
    ({"before": 1, "after": 1, "on_no_match": "nearest"}, "nearest_column"),
    ({"before": 1, "after": 1, "on_no_match": "nearest", "nearest_column": "nope",
      "nearest_value": "2026-11-01"}, "nope"),
    ({"before": 1, "after": 1, "on_no_match": "nearest", "nearest_column": "at",
      "nearest_value": "hôm qua"}, "nearest_value"),
])
def test_bad_params_fail_loud(rule, match):
    with pytest.raises(OperationError, match=match):
        _run(_ledger(), {**_match(), **rule})


def test_missing_condition_and_absent_condition_column_fail_loud():
    with pytest.raises(OperationError, match="missing predicate or conditions"):
        _run(_ledger(), {"before": 1, "after": 1})
    with pytest.raises(OperationError, match="conditions failed"):
        _run(_ledger(), {"conditions": [{"column": "nope", "op": "==", "value": "A"}],
                         "before": 1, "after": 1})


def test_nearest_column_without_comparable_cells_fails_loud():
    df = _ledger(3)
    df["at"] = ["x", "y", None]
    with pytest.raises(OperationError, match="không có ô nào"):
        _run(df, {**_match(), "before": 1, "after": 1, "on_no_match": "nearest",
                  "nearest_column": "at", "nearest_value": "2026-11-01"})


def _validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator({"$ref": "#/$defs/transformRule",
                                            "$defs": schema["$defs"]})


def test_schema_accepts_and_rejects():
    v = _validator()
    v.validate({"type": "window", "conditions": [{"column": "code", "op": "==", "value": "A"}],
                "before": 5, "after": 5, "fill_other_side": True, "flag_column": "Dòng chính",
                "flag_value": "x", "on_no_match": "nearest", "nearest_column": "at",
                "nearest_value": "${cancel_time}"})
    v.validate({"type": "window", "predicate": "expr: code == 'A'", "before": "5",
                "after": 0, "on_no_match": "", "flag_column": ""})
    for bad in ({"type": "window", "before": 1, "after": 1},
                {"type": "window", **_match(), "after": 1},
                {"type": "window", **_match(), "before": -1, "after": 1},
                {"type": "window", **_match(), "before": 1, "after": 1, "on_no_match": "x"},
                {"type": "window", **_match(), "before": 1, "after": 1,
                 "fill_other_side": "yes"}):
        with pytest.raises(jsonschema.ValidationError):
            v.validate(bad)


@pytest.mark.parametrize("unset", ["", None])
def test_unset_flag_value_takes_the_default_mark(unset):
    # a library skill binds an unset usage param as "" — the flag must not silently go blank
    out = _run(_ledger(codes={4: "A"}), {**_match(), "before": 1, "after": 1,
                                          "flag_column": "main", "flag_value": unset})
    assert out["main"].tolist() == ["", "x", ""]


def test_number_flag_value_is_kept_as_a_number():
    out = _run(_ledger(codes={4: "A"}), {**_match(), "before": 1, "after": 0,
                                          "flag_column": "main", "flag_value": 1})
    assert out["main"].tolist() == ["", 1]
