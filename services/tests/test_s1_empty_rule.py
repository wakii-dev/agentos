"""digital-worker-factory S1-empty — ONE empty-cell rule for every reader of a condition.

S1b made ``==``/``!=`` with an EMPTY value mean "cell is empty" in both executor engines
(``operations/_conditions`` + ``_conditions_vectorised``). Two readers still had the old
meaning — a silent-wrong risk (the same condition, two behaviours):

* the intake guided string-predicate composer (``ai/_intake_filter_rules``):
  ``{column, predicate: "!="}`` → ``col != 0`` and ``"== ''"`` → ``col == ''`` (blank
  text only — never None/NaN/"  ");
* the complement detector (``ai/filter_complement_check``): ``(c, '==', '')`` and
  ``(c, '!=', None)`` canonicalised to different values, so a true negated pair was missed.

Plus the quoted empty literal ``''`` diverged between the two engines (per-row compared to
``''``, vectorised to the 2-char text). Now all four ask ``is_empty_cell_test``.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.ai._intake_filter_rules import filter_rules_or_issue
from services.runtime.ai.filter_complement_check import is_negated_pair
from services.runtime.operations._conditions import (
    compose_conditions,
    is_empty_value,
    is_empty_cell_test,
)
from services.runtime.operations._conditions_vectorised import conditions_mask
from services.runtime.operations._predicate import row_mask
from services.runtime.specs.expr_engine import ExprEngine

FRAME = pd.DataFrame({
    "CL": ["a", "", None, "  ", "0", float("nan")],
    "Mã HĐ": ["HD1", "", None, " ", "x", "y"],
})
EMPTY_CL = [False, True, True, True, False, True]


def _structured(cond: dict) -> list[bool]:
    fast = list(conditions_mask(FRAME, [cond], "all"))
    slow = list(row_mask(FRAME, compose_conditions([cond], "all"), ExprEngine()))
    assert fast == slow, (fast, slow)
    return fast


def _guided(column: str, predicate: str) -> list[bool]:
    rules, issue = filter_rules_or_issue({"column": column, "predicate": predicate})
    assert issue is None, issue
    return list(row_mask(FRAME, rules[0]["predicate"], ExprEngine()))


# ── the shared helper ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", [None, "", "  ", "null", "NULL", "''", '""', "' '"])
def test_empty_values(raw):
    assert is_empty_value(raw) and is_empty_cell_test("==", raw) and is_empty_cell_test("!=", raw)


@pytest.mark.parametrize("raw", ["0", "None", "'x'", "nan", 0])
def test_non_empty_values(raw):
    assert not is_empty_value(raw)


def test_ordering_ops_never_test_emptiness():
    assert not any(is_empty_cell_test(op, "") for op in (">", ">=", "<", "<=", "contains"))


@pytest.mark.parametrize("value", ["''", '""'])
def test_quoted_empty_literal_means_empty_cell_in_both_engines(value):
    assert _structured({"column": "CL", "op": "==", "value": value}) == EMPTY_CL
    assert _structured({"column": "CL", "op": "!=", "value": value}) == [
        not e for e in EMPTY_CL]


# ── intake guided string-predicate path ─────────────────────────────────────────────


@pytest.mark.parametrize("predicate", ["==", "== ''", '= ""', "== null", "bằng null", "''",
                                       "null"])
def test_guided_equals_empty_is_the_structured_empty_cell_test(predicate):
    assert _guided("CL", predicate) == EMPTY_CL == _structured(
        {"column": "CL", "op": "==", "value": ""})


@pytest.mark.parametrize("predicate", ["!=", "<>", "khác", "!= ''", "khác null", "<> null"])
def test_guided_not_equals_empty_keeps_the_non_empty_cells(predicate):
    assert _guided("CL", predicate) == [not e for e in EMPTY_CL]


def test_guided_non_identifier_column_uses_col_ref():
    assert _guided("Mã HĐ", "== ''") == [False, True, True, True, False, False]


def test_guided_column_only_keeps_the_doi_soat_default():
    # No comparator at all is the đối-soát default, not an empty-value condition.
    for params in ({"column": "CL"}, {"column": "CL", "predicate": ""}):
        assert filter_rules_or_issue(params)[0] == [{"type": "keep_rows",
                                                     "predicate": "CL != 0"}]


def test_guided_ordering_without_value_keeps_zero_default():
    assert filter_rules_or_issue({"column": "CL", "predicate": ">"})[0][0]["predicate"] == (
        "CL > 0")


def test_guided_real_values_unchanged():
    assert filter_rules_or_issue({"column": "CL", "predicate": "!= 0"})[0][0][
        "predicate"] == "CL != 0"
    assert filter_rules_or_issue({"column": "T", "predicate": "== Hủy"})[0][0][
        "predicate"] == "T == 'Hủy'"


# ── complement detector ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("a_val,b_val", [("", None), ("null", ""), ("''", "null"),
                                         (None, "  ")])
def test_complement_pairs_every_spelling_of_the_empty_cell_test(a_val, b_val):
    a = [{"column": "cost", "op": "==", "value": a_val},
         {"column": "price", "op": "==", "value": "0"}]
    b = [{"column": "cost", "op": "!=", "value": b_val},
         {"column": "price", "op": "!=", "value": 0}]
    assert is_negated_pair(a, b)


def test_complement_pairs_an_absent_value_with_an_empty_one():
    a = [{"column": "cost", "op": "=="}, {"column": "p", "op": "==", "value": "1"}]
    b = [{"column": "cost", "op": "!=", "value": ""}, {"column": "p", "op": "!=", "value": 1}]
    assert is_negated_pair(a, b)


def test_complement_literal_none_text_is_not_the_empty_cell_test():
    # The executor treats 'None' as literal text (not empty) → no false pairing.
    a = [{"column": "cost", "op": "==", "value": "None"},
         {"column": "p", "op": "==", "value": "1"}]
    b = [{"column": "cost", "op": "!=", "value": "null"},
         {"column": "p", "op": "!=", "value": "1"}]
    assert not is_negated_pair(a, b)
