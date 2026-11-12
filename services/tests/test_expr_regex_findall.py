"""regex_findall(text, pattern) (spec ams-inc-08-1-aegis AD-52): every distinct whole match in
order; bounded like regex_extract but a breach fails loud (never a silent empty / cut list)."""
from __future__ import annotations

import pytest

from services.runtime.specs import expr_text
from services.runtime.specs.expr_engine import (
    SAFE_FUNCTION_DOCS, SAFE_FUNCTIONS, ExprEngine, ExprLimitError, ExprSyntaxError, check_expr,
)

ENGINE = ExprEngine()
CODE = "[0-9]{20,25}"
TEXT = ("FADS-1 đơn 90000000000000000000001 và 90000000000000000000002, "
        "nhắc lại 90000000000000000000001")


def _eval(expr: str, **names):
    return ENGINE.evaluate(expr, names)


def test_registered_with_docs_and_a_two_argument_shape():
    assert SAFE_FUNCTIONS["regex_findall"] is expr_text._regex_findall
    assert SAFE_FUNCTION_DOCS["regex_findall"].signature == "regex_findall(text, pattern)"
    assert check_expr(f"regex_findall(col['x'], '{CODE}')", strict_vocabulary=True) is None
    with pytest.raises(ExprSyntaxError, match=r"regex_findall\(text, pattern\)"):
        check_expr("regex_findall(col['x'])", strict_vocabulary=True)


def test_every_distinct_match_in_order():
    assert _eval(f"regex_findall(t, '{CODE}')", t=TEXT) == [
        "90000000000000000000001", "90000000000000000000002"]
    assert _eval("regex_findall(t, '([A-Z]+)-([0-9]+)')", t=TEXT) == ["FADS-1"]  # whole match
    assert _eval(f"regex_findall(t, '{CODE}')", t="không có mã") == []


@pytest.mark.parametrize("blank", [None, float("nan"), ""])
def test_null_or_blank_text_is_an_empty_list(blank):
    assert expr_text._regex_findall(blank, CODE) == []


def test_number_text_is_read_like_a_cell():
    assert expr_text._regex_findall(12.0, "[0-9]+") == ["12"]


@pytest.mark.parametrize("pattern", ["(", "", "a" * 201, 5])
def test_bad_or_too_long_pattern_fails_loud(pattern):
    with pytest.raises(ExprSyntaxError):
        expr_text._regex_findall("abc", pattern)


def test_list_text_fails_loud():
    with pytest.raises(ExprSyntaxError):
        expr_text._regex_findall(["a"], "a")


def test_text_over_the_cap_fails_loud_instead_of_finding_nothing():
    with pytest.raises(ExprLimitError):
        expr_text._regex_findall("1" * (expr_text._MAX_REGEX_TEXT + 1), "1")


def test_more_matches_than_the_cap_fails_loud_instead_of_a_cut_list():
    many = " ".join(str(i) for i in range(expr_text._MAX_REGEX_FINDALL + 1))
    with pytest.raises(ExprLimitError):
        expr_text._regex_findall(many, "[0-9]+")
    exact = " ".join(str(i) for i in range(expr_text._MAX_REGEX_FINDALL))
    assert len(expr_text._regex_findall(exact, "[0-9]+")) == expr_text._MAX_REGEX_FINDALL
