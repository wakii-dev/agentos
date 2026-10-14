"""``merge`` operation executor (services.runtime.operations.merge) — mode=union.

Covers the WF-A đối-soát fix: a UNION of ONE key column per input frame (each frame
using a DIFFERENTLY-NAMED key, e.g. BC_113_BRAVO's [PaymentRequestCode] and
BaoCaoQuy_FRT's [Mã đối soát]) into a single DISTINCT key-spine column — the shape
"merge mode=union" now builds, replacing the previously un-executable bare
``{"mode": "union"}`` with no params. Also covers ``mode=join`` with asymmetric
``left_on``/``right_on`` (the companion fix for a differently-named join key) so the
two related merge-mode fixes are verified together in the executor that actually runs
at trial/run time (unit tests on the builder only prove the OP is constructed; this
proves it EXECUTES correctly against real DataFrames).

Deterministic, no I/O.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import merge  # noqa: F401 — registers "merge"
from services.runtime.operations.base import OpContext, OperationError, get
from services.runtime.specs.expr_engine import ExprEngine


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def _run(params: dict, data) -> pd.DataFrame:
    fn = get("merge")
    return asyncio.run(fn(params, data, _ctx()))


# ── mode=union — the key-spine builder ─────────────────────────────────────────────


def test_union_builds_distinct_key_spine_from_two_differently_named_columns():
    bravo = pd.DataFrame({"PaymentRequestCode": ["A1", "A2", "A2"], "x": [1, 2, 3]})
    frt = pd.DataFrame({"Mã đối soát": ["A2", "A3"], "y": [10, 20]})

    result = _run(
        {"mode": "union", "union_columns": ["PaymentRequestCode", "Mã đối soát"],
         "as": "Ma_Doi_soat"},
        [bravo, frt],
    )
    assert list(result.columns) == ["Ma_Doi_soat"]
    assert sorted(result["Ma_Doi_soat"].tolist()) == ["A1", "A2", "A3"]  # distinct, no dup A2
    assert len(result) == 3


def test_union_drops_null_and_blank_keys():
    left = pd.DataFrame({"code": ["A1", None, "  ", ""]})
    right = pd.DataFrame({"code2": ["A2", None]})

    result = _run(
        {"mode": "union", "union_columns": ["code", "code2"], "as": "key"},
        [left, right],
    )
    assert sorted(result["key"].tolist()) == ["A1", "A2"]


def test_union_defaults_output_column_to_first_union_column_when_as_absent():
    left = pd.DataFrame({"code": ["A1"]})
    right = pd.DataFrame({"other_code": ["A2"]})

    result = _run(
        {"mode": "union", "union_columns": ["code", "other_code"]},
        [left, right],
    )
    assert list(result.columns) == ["code"]
    assert sorted(result["code"].tolist()) == ["A1", "A2"]


def test_union_reuses_last_union_column_for_extra_frames():
    # union_columns shorter than frames → the LAST entry is reused for remaining frames
    # (documented alignment behaviour), so a 3rd input still projects a real column.
    a = pd.DataFrame({"code": ["A1"]})
    b = pd.DataFrame({"code2": ["A2"]})
    c = pd.DataFrame({"code2": ["A3"]})

    result = _run(
        {"mode": "union", "union_columns": ["code", "code2"], "as": "key"},
        [a, b, c],
    )
    assert sorted(result["key"].tolist()) == ["A1", "A2", "A3"]


def test_union_missing_union_columns_param_raises():
    left = pd.DataFrame({"code": ["A1"]})
    right = pd.DataFrame({"code2": ["A2"]})
    with pytest.raises(OperationError, match="union_columns"):
        _run({"mode": "union"}, [left, right])


def test_union_missing_column_in_an_input_raises_with_frame_index():
    left = pd.DataFrame({"code": ["A1"]})
    right = pd.DataFrame({"totally_different": ["A2"]})
    with pytest.raises(OperationError, match="union column"):
        _run({"mode": "union", "union_columns": ["code", "code2"]}, [left, right])


def test_union_applies_key_normalize_before_dedup():
    # A leading Excel-TEXT apostrophe on one side must not create a spurious distinct
    # entry ("'A1" vs "A1") — key_normalize canonicalises both sides first.
    left = pd.DataFrame({"code": ["'A1", "A2"]})
    right = pd.DataFrame({"code2": ["A1"]})
    result = _run(
        {"mode": "union", "union_columns": ["code", "code2"], "as": "key",
         "key_normalize": ["strip_apostrophe"]},
        [left, right],
    )
    assert sorted(result["key"].tolist()) == ["A1", "A2"]


# ── mode=join with left_on/right_on (asymmetric key) — companion fix ──────────────


def test_join_asymmetric_left_on_right_on_matches_differently_named_keys():
    spine = pd.DataFrame({"Ma_Doi_soat": ["A1", "A2", "A3"]})
    bravo = pd.DataFrame({"PaymentRequestCode": ["A1", "A2"], "amount": [100, 200]})

    result = _run(
        {"mode": "join", "join_how": "left",
         "left_on": ["Ma_Doi_soat"], "right_on": ["PaymentRequestCode"]},
        [spine, bravo],
    )
    assert set(result.columns) >= {"Ma_Doi_soat", "PaymentRequestCode", "amount"}
    row_a3 = result[result["Ma_Doi_soat"] == "A3"].iloc[0]
    assert pd.isna(row_a3["amount"])  # left join keeps the unmatched key, amount is NaN


def test_join_asymmetric_requires_exactly_two_inputs():
    a = pd.DataFrame({"k1": ["x"]})
    b = pd.DataFrame({"k2": ["x"]})
    c = pd.DataFrame({"k2": ["x"]})
    with pytest.raises(OperationError, match="exactly 2 inputs"):
        _run({"mode": "join", "left_on": ["k1"], "right_on": ["k2"]}, [a, b, c])


# ── existing modes unaffected (no regression) ──────────────────────────────────────


def test_concat_mode_still_stacks_like_shaped_frames():
    a = pd.DataFrame({"col": [1, 2]})
    b = pd.DataFrame({"col": [3, 4]})
    result = _run({"mode": "concat"}, [a, b])
    assert result["col"].tolist() == [1, 2, 3, 4]


def test_unknown_mode_raises():
    a = pd.DataFrame({"col": [1]})
    with pytest.raises(OperationError, match="unknown merge mode"):
        _run({"mode": "bogus"}, [a])
