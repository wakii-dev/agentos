"""Unit tests for value-based join-key inference (_intake_join_inference).

Pins the behaviour validated against 7 real customer đối-soát BRDs: discover a join key
whose column NAMES differ, normalize a value-format divergence (Excel-TEXT apostrophe),
rank a real transaction key ABOVE a coincidentally-overlapping dimension/amount, and flag
a pre-join aggregate when the key repeats. See [[project_real_brd_validation]].
"""
from __future__ import annotations

import pandas as pd

from services.runtime.ai._intake_join_inference import (
    infer_join_candidates,
    suggest_pre_join_aggregate,
)


def _codes(n, start=0):
    return [f"RSA{i:06d}" for i in range(start, start + n)]


def test_finds_key_when_column_names_differ():
    # The ALEPAY gap: same key, different column names (Số RSA ↔ OrderCode).
    left = pd.DataFrame({"report_ref": _codes(200), "amount": [str(i) for i in range(200)]})
    right = pd.DataFrame({"ledger_order_code": _codes(200), "due": [str(i) for i in range(200)]})
    cands = infer_join_candidates(left, right, top=3)
    assert cands, "should discover the join despite different column names"
    top = cands[0]
    assert top["left_col"] == "report_ref" and top["right_col"] == "ledger_order_code"
    assert top["normalize"] == "none"


def test_normalizes_leading_apostrophe():
    # The CQT gap: BI 'Số Hóa Đơn Đỏ' carries an Excel-TEXT apostrophe → raw overlap 0.
    left = pd.DataFrame({"so_hd": [f"{i:08d}" for i in range(150)]})
    right = pd.DataFrame({"invoice_no": ["'" + f"{i:08d}" for i in range(150)]})
    cands = infer_join_candidates(left, right, top=2)
    assert cands and cands[0]["normalize"] == "strip_apostrophe"
    assert cands[0]["overlap"] == 150


def test_real_key_outranks_dimension_and_amount():
    # A high-cardinality key must beat a fully-overlapping low-cardinality DIMENSION and a
    # coincidentally-overlapping AMOUNT (the min-cardinality-ratio discriminator).
    keys = _codes(300)
    left = pd.DataFrame({
        "txn_key": keys,
        "shop": ["S%02d" % (i % 5) for i in range(300)],       # dimension: 5 distinct
        "amount": [str(100 + (i % 40)) for i in range(300)],   # amount: 40 distinct, repeats
    })
    right = pd.DataFrame({
        "order_code": keys,
        "dept": ["S%02d" % (i % 5) for i in range(300)],
        "due": [str(100 + (i % 40)) for i in range(300)],
    })
    top = infer_join_candidates(left, right, top=5)[0]
    assert (top["left_col"], top["right_col"]) == ("txn_key", "order_code")


def test_suggests_pre_join_aggregate_for_repeating_key():
    # Line-level rows, order-level key → group-by-sum is mandatory before the join.
    df = pd.DataFrame({
        "order": ["A", "A", "B", "B", "B"],
        "amount": ["10", "20", "5", "5", "5"],
        "qty": ["1", "1", "1", "1", "1"],
    })
    agg = suggest_pre_join_aggregate(df, "order")
    assert agg is not None and agg["group_by"] == "order"
    assert "amount" in agg["sum_columns"] and "qty" in agg["sum_columns"]


def test_no_aggregate_when_key_unique():
    df = pd.DataFrame({"id": ["A", "B", "C"], "amount": ["1", "2", "3"]})
    assert suggest_pre_join_aggregate(df, "id") is None


def test_no_join_returns_empty():
    left = pd.DataFrame({"a": _codes(100)})
    right = pd.DataFrame({"b": _codes(100, start=10_000)})  # disjoint values
    assert infer_join_candidates(left, right) == []


def test_reports_uniqueness_flags():
    left = pd.DataFrame({"k": _codes(100)})                    # unique
    right = pd.DataFrame({"k2": _codes(50) + _codes(50)})      # each key twice
    cands = infer_join_candidates(left, right, top=1)
    assert cands and cands[0]["left_unique"] is True and cands[0]["right_unique"] is False
