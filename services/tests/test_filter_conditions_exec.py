"""Executor Depth-2 (Q3 teams-wizard-coherence): the ``transform`` op evaluates a
structured ``conditions[]`` row-filter DIRECTLY.

The executor composes the row-mask expr at EVAL TIME via the shared neutral composer
(``services.runtime.operations._conditions``) and runs it through the SAME
``row_mask``/``expr_engine`` backend the legacy ``predicate`` path uses — but the op
STORES ``conditions``, never a derived predicate string (kill the lossy
compose-then-store). A legacy ``{predicate}`` rule still executes byte-identically
(backward-compat).

Proves: keep_rows AND drop_rows; ``match`` all AND any; every op
(``== != > >= < <= contains not_contains startswith in``); ``ci`` true AND false; a
non-identifier (spaced/Vietnamese) header column; legacy predicate parity; and the
fail-closed errors (neither form / un-buildable conditions).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine


def _run(rules: list[dict], df: pd.DataFrame) -> pd.DataFrame:
    """Execute the transform op with the given rules over ``df`` (real expr engine)."""
    return asyncio.run(transform.execute({"rules": rules}, df, OpContext(expr=ExprEngine())))


# ── keep_rows AND drop_rows with a single condition ──────────────────────────


def test_keep_rows_conditions_single():
    df = pd.DataFrame({"CL": [0, 5, 0, -3]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "CL", "op": "!=", "value": 0}]}], df)
    assert list(out["CL"]) == [5, -3]


def test_drop_rows_conditions_single():
    df = pd.DataFrame({"CL": [0, 5, 0, -3]})
    out = _run([{"type": "drop_rows", "conditions": [{"column": "CL", "op": "!=", "value": 0}]}], df)
    assert list(out["CL"]) == [0, 0]


# ── every symbolic comparator op (== != > >= < <=) ───────────────────────────


@pytest.mark.parametrize(
    "op,value,kept",
    [
        ("==", 5, [5]),
        ("!=", 5, [1, 9]),
        (">", 5, [9]),
        (">=", 5, [5, 9]),
        ("<", 5, [1]),
        ("<=", 5, [1, 5]),
    ],
)
def test_symbolic_comparators_keep(op: str, value: int, kept: list[int]):
    df = pd.DataFrame({"n": [1, 5, 9]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "n", "op": op, "value": value}]}], df)
    assert list(out["n"]) == kept


# ── text ops: contains / not_contains / startswith / in ──────────────────────


def test_contains_keep_case_sensitive():
    df = pd.DataFrame({"s": ["box", "cat", "fox"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "contains", "value": "o", "ci": False}]}], df)
    assert list(out["s"]) == ["box", "fox"]


def test_not_contains_keep_case_sensitive():
    df = pd.DataFrame({"s": ["box", "cat", "fox"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "not_contains", "value": "x", "ci": False}]}], df)
    assert list(out["s"]) == ["cat"]


def test_startswith_keep_case_sensitive():
    df = pd.DataFrame({"s": ["box", "cat", "banana"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "startswith", "value": "b", "ci": False}]}], df)
    assert list(out["s"]) == ["box", "banana"]


def test_in_set_keep():
    df = pd.DataFrame({"k": ["a", "b", "c", "d"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "k", "op": "in", "value": "a, c"}]}], df)
    assert list(out["k"]) == ["a", "c"]


# ── ci TRUE and FALSE (and the absent→default-true behaviour) ─────────────────


def test_contains_ci_true_is_case_insensitive():
    df = pd.DataFrame({"s": ["xABCy", "xabcy", "none"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "contains", "value": "abc", "ci": True}]}], df)
    assert list(out["s"]) == ["xABCy", "xabcy"]


def test_contains_ci_false_is_case_sensitive():
    df = pd.DataFrame({"s": ["xABCy", "xabcy", "none"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "contains", "value": "abc", "ci": False}]}], df)
    assert list(out["s"]) == ["xabcy"]


def test_contains_ci_absent_defaults_case_insensitive():
    # ci ABSENT → case-insensitive (FilterPicker default-checked, R-3). Matches the
    # composer default the intake builder relies on.
    df = pd.DataFrame({"s": ["xABCy", "xabcy", "none"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "contains", "value": "abc"}]}], df)
    assert list(out["s"]) == ["xABCy", "xabcy"]


# ── match all (AND) and any (OR) ─────────────────────────────────────────────


def test_match_all_combines_with_and():
    df = pd.DataFrame({"a": [1, 1, 2], "b": [10, 20, 10]})
    out = _run(
        [{"type": "keep_rows", "match": "all", "conditions": [
            {"column": "a", "op": "==", "value": 1},
            {"column": "b", "op": "==", "value": 10},
        ]}],
        df,
    )
    assert out.to_dict("records") == [{"a": 1, "b": 10}]


def test_match_any_combines_with_or():
    df = pd.DataFrame({"a": [1, 1, 2], "b": [10, 20, 30]})
    out = _run(
        [{"type": "keep_rows", "match": "any", "conditions": [
            {"column": "a", "op": "==", "value": 2},
            {"column": "b", "op": "==", "value": 10},
        ]}],
        df,
    )
    assert list(zip(out["a"], out["b"])) == [(1, 10), (2, 30)]


def test_match_absent_defaults_to_all():
    df = pd.DataFrame({"a": [1, 1], "b": [10, 20]})
    out = _run(
        [{"type": "keep_rows", "conditions": [
            {"column": "a", "op": "==", "value": 1},
            {"column": "b", "op": "==", "value": 10},
        ]}],
        df,
    )
    assert out.to_dict("records") == [{"a": 1, "b": 10}]


# ── non-identifier (spaced / Vietnamese) header column via col['…'] ──────────


def test_non_identifier_header_comparator():
    df = pd.DataFrame({"Ký hiệu HĐ": ["AB", "CD", "AB"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "Ký hiệu HĐ", "op": "==", "value": "AB"}]}], df)
    assert list(out["Ký hiệu HĐ"]) == ["AB", "AB"]


def test_non_identifier_header_contains_drop_ci_default():
    df = pd.DataFrame({"Tên SP": ["Vật phẩm A", "Cục nóng B", "Khác"]})
    out = _run([{"type": "drop_rows", "conditions": [{"column": "Tên SP", "op": "contains", "value": "vật phẩm"}]}], df)
    assert list(out["Tên SP"]) == ["Cục nóng B", "Khác"]


# ── value escaping (a single-quote in the user value must not break the expr) ─


def test_value_with_single_quote_is_escaped():
    df = pd.DataFrame({"s": ["O'Brien", "Other"]})
    out = _run([{"type": "keep_rows", "conditions": [{"column": "s", "op": "==", "value": "O'Brien"}]}], df)
    assert list(out["s"]) == ["O'Brien"]


# ── the FAF001 intent end-to-end: drop rows containing BOTH strings (match=all) ─


def test_drop_rows_contains_both_match_all():
    df = pd.DataFrame({"TenSP": [
        "Tivi Sony", "vật phẩm cục nóng combo", "Tủ lạnh", "cục nóng điều hòa", "vật phẩm rời",
    ]})
    out = _run(
        [{"type": "drop_rows", "match": "all", "conditions": [
            {"column": "TenSP", "op": "contains", "value": "vật phẩm"},
            {"column": "TenSP", "op": "contains", "value": "cục nóng"},
        ]}],
        df,
    )
    assert list(out["TenSP"]) == ["Tivi Sony", "Tủ lạnh", "cục nóng điều hòa", "vật phẩm rời"]


# ── legacy {predicate} rule still executes identically (backward-compat) ──────


def test_legacy_predicate_keep_rows_unchanged():
    df = pd.DataFrame({"CL": [0, 5, 0, -3]})
    out = _run([{"type": "keep_rows", "predicate": "expr: CL != 0"}], df)
    assert list(out["CL"]) == [5, -3]


def test_legacy_predicate_drop_rows_unchanged():
    df = pd.DataFrame({"status": ["OK", "CANCELLED", "OK"]})
    out = _run([{"type": "drop_rows", "predicate": "expr: status == 'CANCELLED'"}], df)
    assert list(out["status"]) == ["OK", "OK"]


def test_predicate_and_conditions_yield_identical_rows():
    # The SAME filter expressed two ways (raw predicate vs structured conditions) must
    # filter the SAME rows — conditions is just the stored representation.
    df = pd.DataFrame({"status": ["OK", "CANCELLED", "OK"], "amount": [1, 2, 3]})
    via_pred = _run([{"type": "drop_rows", "predicate": "expr: status == 'CANCELLED'"}], df)
    via_cond = _run([{"type": "drop_rows", "conditions": [{"column": "status", "op": "==", "value": "CANCELLED"}]}], df)
    assert via_pred.to_dict("records") == via_cond.to_dict("records")
    assert via_cond.to_dict("records") == [{"status": "OK", "amount": 1}, {"status": "OK", "amount": 3}]


# ── fail-closed errors ────────────────────────────────────────────────────────


def test_neither_predicate_nor_conditions_errors():
    df = pd.DataFrame({"a": [1]})
    with pytest.raises(OperationError, match="missing predicate or conditions"):
        _run([{"type": "keep_rows"}], df)


def test_unbuildable_conditions_error():
    # A contains with NO value is un-buildable → compose returns nothing → fail-closed.
    df = pd.DataFrame({"a": ["x"]})
    with pytest.raises(OperationError, match="un-buildable"):
        _run([{"type": "keep_rows", "conditions": [{"column": "a", "op": "contains"}]}], df)
