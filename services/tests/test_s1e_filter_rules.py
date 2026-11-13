"""digital-worker-factory S1e — TD-1973: the guided ``{column, predicate}`` filter string
path composes through the ONE structured composer (``operations/_conditions.compose_one``).

Before: a non-empty guided comparison used the RAW column name (``Trạng thái == 'Hủy'``
— the expr engine cannot parse a header with a space), and the complement detector treated
the TEXTS ``None``/``nan`` as null and an ordering comparator with no value as a null test
(the executor reads them as literal text / the đối-soát ``0``).
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.ai._intake_filter_rules import filter_rules_or_issue
from services.runtime.ai.filter_complement_check import is_negated_pair
from services.runtime.operations._conditions import compose_conditions
from services.runtime.operations._predicate import row_mask
from services.runtime.specs.expr_engine import ExprEngine

FRAME = pd.DataFrame({
    "Trạng thái": ["Hủy", "Mới", "", None, "hủy"],
    "Số tiền": [5, 0, 12, 3, -1],
    "Ghi chú": ["vật phẩm A", "linh kiện", "Vật phẩm", "", "x"],
})


def _guided(column: str, predicate: str) -> list[bool]:
    rules, issue = filter_rules_or_issue({"column": column, "predicate": predicate})
    assert issue is None, issue
    return list(row_mask(FRAME, rules[0]["predicate"], ExprEngine()))


def _structured(cond: dict) -> list[bool]:
    return list(row_mask(FRAME, compose_conditions([cond], "all"), ExprEngine()))


@pytest.mark.parametrize("column,predicate,cond", [
    ("Trạng thái", "== Hủy", {"op": "==", "value": "Hủy"}),
    ("Trạng thái", "khác Hủy", {"op": "!=", "value": "Hủy"}),
    ("Trạng thái", "Hủy", {"op": "==", "value": "Hủy"}),
    ("Trạng thái", "in Hủy, Mới", {"op": "in", "value": "Hủy, Mới"}),
    ("Số tiền", ">= 5", {"op": ">=", "value": "5"}),
    ("Số tiền", ">", {"op": ">", "value": ""}),
    ("Số tiền", "", {"op": "!=", "value": "0"}),
    ("Ghi chú", "contains vật phẩm", {"op": "contains", "value": "vật phẩm", "ci": False}),
    ("Ghi chú", "startswith Vật", {"op": "startswith", "value": "Vật", "ci": False}),
    ("Trạng thái", "!=", {"op": "!=", "value": ""}),
])
def test_guided_form_means_the_structured_condition_on_a_spaced_header(column, predicate, cond):
    """Every guided form on a header with a space evaluates (no parse error) and selects
    exactly the rows its structured condition selects."""
    assert _guided(column, predicate) == _structured({"column": column, **cond})


def test_guided_comparison_references_the_column_through_col_ref():
    rules, _ = filter_rules_or_issue({"column": "Trạng thái", "predicate": "== Hủy"})
    assert rules[0]["predicate"] == "col[\"Trạng thái\"] == 'Hủy'"
    assert _guided("Trạng thái", "== Hủy") == [True, False, False, False, False]


def test_identifier_column_output_is_unchanged():
    rules, _ = filter_rules_or_issue({"column": "CL", "predicate": "!= 0"})
    assert rules[0]["predicate"] == "CL != 0"
    rules, _ = filter_rules_or_issue({"column": "TenSP", "predicate": "contains x"})
    assert rules[0]["predicate"] == "'x' in TenSP"


def test_a_full_expression_naming_a_spaced_column_is_kept():
    pred = "col['Số tiền'] > 1 and col['Số tiền'] < 10"
    rules, issue = filter_rules_or_issue({"column": "Số tiền", "predicate": pred})
    assert issue is None and rules[0]["predicate"] == pred


def test_complex_prose_still_refuses():
    rules, issue = filter_rules_or_issue(
        {"column": "Ghi chú", "predicate": "NOT (contains('a') AND contains('b'))"})
    assert rules == [] and issue


# ── complement detector: one meaning per condition ────────────────────────────────


def test_text_none_is_a_literal_not_a_null_test():
    """``== 'None'`` compares the text None in both engines; it is not the negation of an
    empty-cell ``!= null`` test."""
    a = [{"column": "c", "op": "==", "value": "None"}]
    b = [{"column": "c", "op": "!=", "value": None}]
    assert is_negated_pair(a, b) is False
    assert is_negated_pair(a, [{"column": "c", "op": "!=", "value": "None"}]) is True


def test_ordering_without_value_is_the_doi_soat_zero():
    a = [{"column": "x", "op": ">", "value": None}]
    assert is_negated_pair(a, [{"column": "x", "op": "<=", "value": 0}]) is True
