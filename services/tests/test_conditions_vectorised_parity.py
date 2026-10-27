"""Parity + scale guard for the vectorised structured-filter backend.

``operations/_conditions_vectorised.conditions_mask`` is the large-frame fast path that
replaced the per-row ``compose_conditions`` → ``row_mask`` loop for ``keep_rows``/
``drop_rows`` rules carrying structured ``conditions[]``. The per-row loop is capped at
``MAX_PREDICATE_ROWS`` (200k); a real đối-soát report (1M rows) blew the cap
("predicate over 1034756 rows exceeds MAX_PREDICATE_ROWS"). These tests pin that switching
to the vectorised path is SAFE:

  1. PARITY — on a non-null battery covering every op / dtype, the vectorised mask is
     row-for-row identical to the real expr-engine per-row mask.
  2. NULL SEMANTICS — ``== null`` / ``!= null`` / ``!= 0`` on nulls match the engine; an
     ORDERING op (``>=`` …) on a null cell gracefully yields no-match (the per-row engine
     would RAISE and fail the whole filter — vectorised is strictly safer, and the cap
     means the per-row path never even ran on the offending 1M frame).
  3. SCALE — a frame ABOVE the cap is filtered correctly by the vectorised path while the
     per-row path raises the cap error. This is the exact run that "ngất" at transform.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.operations._conditions import compose_conditions
from services.runtime.operations._conditions_vectorised import ConditionError, conditions_mask
from services.runtime.operations._predicate import MAX_PREDICATE_ROWS, row_mask
from services.runtime.specs.expr_engine import ExprEngine


def _perrow_mask(df: pd.DataFrame, conditions: list[dict], match: str) -> pd.Series:
    """Reference mask via the legacy per-row path (real expr engine)."""
    composed = compose_conditions(conditions, match)
    assert composed, "battery condition must be buildable"
    return row_mask(df, composed, ExprEngine())


# A NON-NULL frame so the per-row engine never hits a None-ordering TypeError — every op
# is well-defined on both paths, so equality is the honest oracle.
_NN = pd.DataFrame({
    "n": [0, 5, 9, -3, 100, 7, 80006, 83999],
    "shop": [80005, 80006, 83999, 84000, 81000, 82000, 80006, 83999],
    "txt": ["box", "Cat", "fox", "ABC", "abc", "BOX", "cat", "none"],
})

_BATTERY: list[tuple[list[dict], str]] = [
    ([{"column": "n", "op": "==", "value": 5}], "all"),
    ([{"column": "n", "op": "!=", "value": 5}], "all"),
    ([{"column": "n", "op": ">", "value": 5}], "all"),
    ([{"column": "n", "op": ">=", "value": 5}], "all"),
    ([{"column": "n", "op": "<", "value": 5}], "all"),
    ([{"column": "n", "op": "<=", "value": 5}], "all"),
    ([{"column": "shop", "op": ">=", "value": "80006"},
      {"column": "shop", "op": "<=", "value": "83999"}], "all"),
    ([{"column": "txt", "op": "contains", "value": "o", "ci": False}], "all"),
    ([{"column": "txt", "op": "contains", "value": "ab", "ci": True}], "all"),
    ([{"column": "txt", "op": "not_contains", "value": "x", "ci": False}], "all"),
    ([{"column": "txt", "op": "startswith", "value": "b", "ci": False}], "all"),
    ([{"column": "txt", "op": "startswith", "value": "B", "ci": True}], "all"),
    ([{"column": "txt", "op": "in", "value": "box, cat"}], "all"),
    ([{"column": "txt", "op": "==", "value": "Cat"}], "all"),
    ([{"column": "txt", "op": "!=", "value": "Cat"}], "all"),
    ([{"column": "n", "op": ">=", "value": 0}, {"column": "n", "op": "<=", "value": 9}], "all"),
    ([{"column": "n", "op": "==", "value": 0}, {"column": "shop", "op": "==", "value": 84000}], "any"),
]


@pytest.mark.parametrize("conditions,match", _BATTERY)
def test_vectorised_matches_perrow_engine(conditions: list[dict], match: str):
    want = _perrow_mask(_NN, conditions, match)
    got = conditions_mask(_NN, conditions, match)
    # Row-for-row identical (compare as plain bool lists — index-aligned).
    assert list(got) == list(want), f"divergence for {conditions} match={match}"


# ── null semantics (==/!= null, != 0 on null) match the engine ────────────────

def test_null_equality_semantics_match_engine():
    df = pd.DataFrame({"amt": [0.0, 1.5, None, 2.0, None]})
    for cond in (
        {"column": "amt", "op": "==", "value": "null"},
        {"column": "amt", "op": "!=", "value": "null"},
        {"column": "amt", "op": "!=", "value": 0},
    ):
        want = _perrow_mask(df, [cond], "all")
        got = conditions_mask(df, [cond], "all")
        assert list(got) == list(want), cond


def test_ordering_op_on_null_is_graceful_no_match():
    # The per-row engine RAISES on `None >= x` (fails the whole filter); the vectorised
    # path treats a null cell as "does not match the range" — strictly safer, and the
    # right intent for "shop code in [80006, 83999]".
    df = pd.DataFrame({"shop": [80007, None, 83000]})
    got = conditions_mask(df, [{"column": "shop", "op": ">=", "value": "80006"}], "all")
    assert list(got) == [True, False, True]


# ── the exact run that "ngất": >200k rows filtered without hitting the cap ─────

def test_above_cap_frame_filters_where_perrow_raises():
    n = MAX_PREDICATE_ROWS + 50_000          # 250k > 200k cap
    shops = [80006 if i % 2 == 0 else 90000 for i in range(n)]
    df = pd.DataFrame({"Mã shop": shops})
    conds = [{"column": "Mã shop", "op": ">=", "value": "80006"},
             {"column": "Mã shop", "op": "<=", "value": "83999"}]

    # per-row path refuses (the original failure).
    composed = compose_conditions(conds, "all")
    with pytest.raises(Exception, match="MAX_PREDICATE_ROWS"):
        row_mask(df, composed, ExprEngine())

    # vectorised path filters the whole frame.
    mask = conditions_mask(df, conds, "all")
    assert int(mask.sum()) == n // 2          # exactly the even rows (shop 80006)


def test_above_cap_runs_through_transform_op_end_to_end():
    # Full op execution (keep_rows) over a >cap frame — must NOT raise, must keep the
    # in-range rows. This is `transform_0_filter` (An Hải) on the 1M report, scaled down.
    n = MAX_PREDICATE_ROWS + 10_000
    df = pd.DataFrame({
        "Mã shop": [80006 if i % 3 == 0 else 70000 for i in range(n)],
        "Giá bán trước VAT": [0 if i % 2 else 5 for i in range(n)],
    })
    out = asyncio.run(transform.execute(
        {"rules": [{"type": "keep_rows", "match": "all", "conditions": [
            {"column": "Mã shop", "op": ">=", "value": "80006"},
            {"column": "Mã shop", "op": "<=", "value": "83999"},
        ]}]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert len(out) == len([i for i in range(n) if i % 3 == 0])
    assert (out["Mã shop"] == 80006).all()


def test_missing_column_still_fails_closed():
    df = pd.DataFrame({"a": [1, 2]})
    with pytest.raises(OperationError, match="conditions failed"):
        asyncio.run(transform.execute(
            {"rules": [{"type": "keep_rows", "conditions": [{"column": "ghost", "op": "==", "value": 1}]}]},
            df, OpContext(expr=ExprEngine()),
        ))


@pytest.mark.parametrize("df", [pd.DataFrame(), pd.DataFrame({"a": []})])
def test_an_absent_column_on_a_zero_row_frame_keeps_nothing_like_the_perrow_engine(df):
    """Parity at 0 rows: the per-row engine evaluates no row, so it never raises for an
    absent column; an empty upstream list (``[]`` → a 0-column frame, e.g. a Jira role with
    no member read back, spec mcp-aegis-jira-confluence R-21) filters to an empty table."""
    conditions = [{"column": "name", "op": "==", "value": "90001"}]
    assert list(_perrow_mask(df, conditions, "all")) == []
    assert list(conditions_mask(df, conditions, "all")) == []
    out = asyncio.run(transform.execute(
        {"rules": [{"type": "keep_rows", "match": "all", "conditions": conditions}]},
        df, OpContext(expr=ExprEngine()),
    ))
    assert len(out) == 0


# ── locale-number ORDERING compare fails LOUD (no silent-drop of a matching row) ──────

def test_ordering_on_locale_string_column_fails_loud_not_silent_drop():
    # Regression guard: "34,000" numerically satisfies `>= 1000`, but a bare to_numeric
    # coercion turns the comma-number into NaN → it would be SILENTLY dropped (silent-wrong).
    # The per-row engine RAISED on `"34,000" >= 1000` (str vs int); the vectorised path must
    # mirror that fail-loud (the compare path adds NO locale interpretation by design — gap C
    # handles aggregate/derive — so a locale numeric column in a numeric FILTER is refused,
    # not silently mis-filtered).
    df = pd.DataFrame({"rev": ["4,428.57", "34,000", "900"]})
    with pytest.raises(ConditionError, match="non-numeric"):
        conditions_mask(df, [{"column": "rev", "op": ">=", "value": "1000"}], "all")
    # End-to-end through the transform op → an OperationError, never a silent empty frame.
    with pytest.raises(OperationError, match="conditions failed"):
        asyncio.run(transform.execute(
            {"rules": [{"type": "keep_rows", "conditions": [
                {"column": "rev", "op": ">=", "value": "1000"}]}]},
            df, OpContext(expr=ExprEngine()),
        ))


def test_clean_numeric_string_and_equality_on_locale_unaffected():
    # A clean numeric-STRING column still compares (object dtype, every cell parses).
    df = pd.DataFrame({"code": ["80006", "83999", "70000"]})
    assert list(conditions_mask(
        df, [{"column": "code", "op": ">=", "value": "80006"}], "all")) == [True, True, False]
    # ==/!= on a locale column does NOT raise (a NaN compares False/True identically to the
    # per-row str-vs-number result) — only ORDERING ops are guarded.
    dfl = pd.DataFrame({"rev": ["4,428.57", "34,000"]})
    assert list(conditions_mask(dfl, [{"column": "rev", "op": "!=", "value": "1000"}], "all")) == [True, True]

# ── TD-0159 blast radius: the row-wise predicate path fails loud on ambiguous `&` ──

def test_row_mask_rejects_excel_concat_used_as_boolean_predicate():
    """A filter predicate `a & b` (Excel concat) must NOT silently act as truthiness.

    `row_mask` runs the predicate through `evaluate_bool` per row; the concat gate
    must surface as a fail-loud ExprError (fail-closed) rather than a truthy string.
    """
    from services.runtime.specs.expr_engine import ExprError

    df = pd.DataFrame({"a": ["A"], "b": ["B"]})
    with pytest.raises(ExprError, match="not boolean AND"):
        row_mask(df, "expr: a & b", ExprEngine())
