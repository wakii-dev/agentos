"""TD-0503 / TD-0557 — the composer never guesses between two equally-plausible columns.

* TD-0503: the reconcile key was ranked over every shared header; "Số tiền" carries the key
  token ``so`` (as in "số chứng từ"), so a money column could win the key over a real id.
* TD-0557: a rule check after a reconcile took ``ranked[0]`` even when both ``<x>_left`` and
  ``<x>_right`` read as the role — silently thresholding one source.
Deterministic, no I/O.
"""
from __future__ import annotations

from services.runtime.ai._op_check_refusal import (
    REFUSAL_HINTS,
    REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS,
)
from services.runtime.ai._synth_params import (
    check_grounding_refusals,
    detect_predicate_from_rule,
    grounded_reconcile_columns,
)

_RULE = {"id": "br_1", "condition": "số tiền trên 1.000", "action": "báo cáo",
         "check": {"column_role": "amount", "op": "gt", "value": 1000, "unit": "VNĐ"}}


def test_reconcile_key_is_never_the_amount_column_while_an_id_exists():
    # Both fold onto the key token ``so``; the amount came first and used to win the key.
    headers = [["Số tiền", "Số HĐ"], ["Số tiền", "Số HĐ"]]
    key, compare = grounded_reconcile_columns(headers)
    assert key == ["Số HĐ"]
    assert compare == ["Số tiền"]


def test_reconcile_key_falls_back_to_amount_only_when_nothing_else_is_shared():
    key, _ = grounded_reconcile_columns([["Số tiền"], ["Số tiền"]])
    assert key == ["Số tiền"]


def test_a_left_right_pair_matching_the_role_is_refused_not_guessed():
    cols = ["ref", "so_tien_left", "so_tien_right", "_match"]
    assert detect_predicate_from_rule(_RULE, cols) is None
    [refusal] = check_grounding_refusals([_RULE], cols)
    assert refusal["code"] == REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS
    assert REFUSAL_HINTS[REFUSAL_ROLE_COLUMN_SIDE_AMBIGUOUS]


def test_a_single_sided_column_still_grounds():
    assert detect_predicate_from_rule(_RULE, ["ref", "so_tien_left", "_match"]) == \
        "expr: col['so_tien_left'] > 1000"
