"""``normalize`` transform rule + its intake builder — the no-expression column cleanup.

Covers the real BRD FAF001 step 2.5 ("Chuẩn hóa ngày: Cột E → dd/MM/yyyy") against the
ACTUAL messy export shape (``'17/05/2026 08:00:38`` — Excel TEXT-guard apostrophe + a
time component) plus the apostrophe-stripping the đối-soát keys need (``'00011058``).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.operations.transform import _normalize_series, _to_strftime
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.ai._intake_normalize_rules import normalize_rules_or_issue


def _run(df: pd.DataFrame, rules: list[dict]) -> pd.DataFrame:
    return asyncio.run(transform.execute({"rules": rules}, df, OpContext(expr=ExprEngine())))


# ── date-format token translation ────────────────────────────────────────────
def test_to_strftime_default_and_case_distinct_tokens():
    assert _to_strftime(None) == "%d/%m/%Y"
    assert _to_strftime("dd/MM/yyyy") == "%d/%m/%Y"
    assert _to_strftime("yyyy-MM-dd") == "%Y-%m-%d"
    # MM (month) vs mm (minute) must stay case-distinct.
    assert _to_strftime("dd/MM/yyyy HH:mm:ss") == "%d/%m/%Y %H:%M:%S"


# ── _normalize_series (the cleanup primitives) ───────────────────────────────
def test_normalize_date_strips_apostrophe_and_time():
    s = pd.Series(["'17/05/2026 08:00:38", "18/05/2026", "'01/01/2026 23:59:00"])
    assert list(_normalize_series(s, ["date"], "dd/MM/yyyy")) == ["17/05/2026", "18/05/2026", "01/01/2026"]


def test_normalize_date_keeps_cleaned_original_on_unparseable():
    s = pd.Series(["not-a-date", "'17/05/2026 08:00:38"])
    assert list(_normalize_series(s, ["date"], None)) == ["not-a-date", "17/05/2026"]


def test_normalize_date_never_guesses_a_date_from_a_label():
    # A weekday label ("T3" = thứ Ba) is not a date. The old ``format="mixed"`` path let
    # dateutil guess — "T3" became day 3 of the current month (pandas 2) or year 1
    # ("03/01/1", pandas 3). Keep the value; a column that is ALL labels fails loud.
    s = pd.Series(["T3", "05/09/2026"])
    assert list(_normalize_series(s, ["date"], "dd/MM/yyyy")) == ["T3", "05/09/2026"]
    with pytest.raises(OperationError, match="không giá trị nào"):
        _normalize_series(pd.Series(["T3", "T3.1", "CN.2"]), ["date"], "dd/MM/yyyy")


def test_normalize_date_extracts_the_single_date_token():
    # A 2-row pivot header flattens to "<weekday> <date>"; unpivot turns it into a value.
    s = pd.Series(["T3 01/09/2026", "CN 06/09/2026", "2026-09-07 00:00:00"])
    assert list(_normalize_series(s, ["date"], "dd/MM/yyyy")) == [
        "01/09/2026", "06/09/2026", "07/09/2026",
    ]


def test_normalize_date_ambiguous_or_invalid_tokens_are_not_parsed():
    # Two dates in one cell is ambiguous; 31/02 is not a calendar date — keep both as-is.
    s = pd.Series(["01/09/2026 - 02/09/2026", "31/02/2026", "18/05/2026"])
    assert list(_normalize_series(s, ["date"], "dd/MM/yyyy")) == [
        "01/09/2026 - 02/09/2026", "31/02/2026", "18/05/2026",
    ]


def test_normalize_date_blank_cells_are_not_failures():
    s = pd.Series([None, "", "18/05/2026"])
    out = list(_normalize_series(s, ["date"], "dd/MM/yyyy"))
    assert out[2] == "18/05/2026"
    assert pd.isna(out[0])


def test_normalize_date_custom_format():
    s = pd.Series(["'17/05/2026 08:00:38"])
    assert list(_normalize_series(s, ["date"], "yyyy-MM-dd")) == ["2026-05-17"]


def test_normalize_strip_apostrophe():
    s = pd.Series(["'00011058", "'5855037", "plain"])
    assert list(_normalize_series(s, ["strip_apostrophe"], None)) == ["00011058", "5855037", "plain"]


def test_normalize_chain_trim_then_upper_applies_in_order():
    assert list(_normalize_series(pd.Series(["  abc  ", "Def"]), ["trim", "upper"], None)) == ["ABC", "DEF"]


def test_normalize_lstrip_zeros_and_alnum_and_lower():
    assert list(_normalize_series(pd.Series(["007", "100"]), ["lstrip_zeros"], None)) == ["7", "100"]
    assert list(_normalize_series(pd.Series(["A-1.2/3"]), ["alnum"], None)) == ["A123"]
    assert list(_normalize_series(pd.Series(["ABC"]), ["lower"], None)) == ["abc"]


def test_normalize_unknown_op_raises():
    with pytest.raises(OperationError):
        _normalize_series(pd.Series(["x"]), ["bogus"], None)


# ── execute() integration (the transform op) ────────────────────────────────
def test_execute_normalize_in_place_leaves_other_columns():
    df = pd.DataFrame({"E": ["'17/05/2026 08:00:38", "18/05/2026"], "X": [1, 2]})
    out = _run(df, [{"type": "normalize", "field": "E", "ops": ["date"]}])
    assert list(out["E"]) == ["17/05/2026", "18/05/2026"]
    assert list(out["X"]) == [1, 2]


def test_execute_normalize_to_new_column_preserves_source():
    df = pd.DataFrame({"E": ["'17/05/2026 08:00:38"]})
    out = _run(df, [{"type": "normalize", "field": "E", "as": "Ngay", "ops": ["date"]}])
    assert out["E"].iloc[0] == "'17/05/2026 08:00:38"
    assert out["Ngay"].iloc[0] == "17/05/2026"


def test_execute_normalize_absent_column_fails_loud():
    with pytest.raises(OperationError):
        _run(pd.DataFrame({"E": ["x"]}), [{"type": "normalize", "field": "NOPE", "ops": ["trim"]}])


def test_execute_normalize_empty_ops_fails_loud():
    with pytest.raises(OperationError):
        _run(pd.DataFrame({"E": ["x"]}), [{"type": "normalize", "field": "E", "ops": []}])


# ── normalize_rules_or_issue (intake builder, map-or-refuse) ─────────────────
def test_rules_guided_shape_with_date_format():
    rules, issue = normalize_rules_or_issue({"field": "E", "ops": ["date"], "date_format": "dd/MM/yyyy"})
    assert issue is None
    assert rules == [{"type": "normalize", "field": "E", "ops": ["date"], "date_format": "dd/MM/yyyy"}]


def test_rules_vi_aliases_canonicalized():
    rules, issue = normalize_rules_or_issue({"field": "B", "ops": ["bỏ dấu nháy", "chuẩn hóa ngày"]})
    assert issue is None
    assert rules[0]["ops"] == ["strip_apostrophe", "date"]


def test_rules_date_format_dropped_when_no_date_op():
    rules, _ = normalize_rules_or_issue({"field": "B", "ops": ["strip_apostrophe"], "date_format": "dd/MM/yyyy"})
    assert "date_format" not in rules[0]


def test_rules_as_column_carried_when_distinct():
    rules, _ = normalize_rules_or_issue({"field": "E", "as": "Ngay", "ops": ["date"]})
    assert rules[0].get("as") == "Ngay"
    rules2, _ = normalize_rules_or_issue({"field": "E", "as": "E", "ops": ["date"]})  # same → dropped
    assert "as" not in rules2[0]


def test_rules_refuse_no_field_no_ops_or_unknown():
    assert normalize_rules_or_issue({"ops": ["date"]}) == ([], normalize_rules_or_issue({"ops": ["date"]})[1]) \
        and normalize_rules_or_issue({"ops": ["date"]})[0] == []
    assert normalize_rules_or_issue({"field": "E"})[0] == []
    assert normalize_rules_or_issue({"field": "E", "ops": ["nonsense"]})[0] == []


def test_rules_passthrough_explicit():
    explicit = [{"type": "normalize", "field": "E", "ops": ["trim"]}]
    rules, issue = normalize_rules_or_issue({"rules": explicit})
    assert issue is None and rules == explicit


# ── build dispatch: intake verb 'normalize' → a runnable transform op ────────
def test_build_transform_op_normalize_builds():
    from services.runtime.ai._intake_build_parts import _build_transform_op
    op, issue = _build_transform_op("op1", "normalize", {"field": "E", "ops": ["date"]}, ["src"])
    assert issue is None
    assert op["kind"] == "transform"
    assert op["params"]["rules"][0]["type"] == "normalize"
    assert op["input_ref"] == "src"


def test_build_transform_op_normalize_refuses_empty():
    from services.runtime.ai._intake_build_parts import _build_transform_op
    op, issue = _build_transform_op("op1", "normalize", {"field": "", "ops": []}, ["src"])
    assert op is None and issue
