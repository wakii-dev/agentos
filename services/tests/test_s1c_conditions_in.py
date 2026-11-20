"""digital-worker-factory S1c — an ``in`` condition means the same in every engine and
every spelling; a shape the engines cannot evaluate is a lint finding (W3 P-3).

Pilot case (``digital-worker-factory-stage-1-w3.md`` P-3): INC-16.2 ``s04_detect`` wrote
``{"op": "in", "value": ["refund_double_on_rsa", "bcq_payout_differs"]}`` — the engines
``str()``-ed the list into ``"['refund_double_on_rsa', ...]"``, matched nothing, and lint
stayed green. Now ``_conditions.in_items`` is the ONE reading of the items (list and
comma text identical) and ``pack_lint`` reports what the engines would drop.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations._conditions import (
    compose_conditions,
    condition_problem,
    in_items,
    match_problem,
)
from services.runtime.operations._conditions_vectorised import ConditionError, conditions_mask
from services.runtime.operations._predicate import row_mask
from services.runtime.specs.expr_engine import ExprEngine

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from _pack_lint_checks import check_conditions  # noqa: E402

FRAME = pd.DataFrame({
    "check_id": ["refund_double_on_rsa", "bcq_payout_differs", "bcq_payout_matches", None, ""],
    "n": [1, 2, 3, 4, 5],
})
IN_TWO = [True, True, False, False, False]


def _both(conditions: list, match: str = "all") -> list[bool]:
    """Mask from BOTH engines; they must agree row-for-row."""
    fast = list(conditions_mask(FRAME, conditions, match))
    slow = list(row_mask(FRAME, compose_conditions(conditions, match), ExprEngine()))
    assert fast == slow, (fast, slow)
    return fast


@pytest.mark.parametrize("value", [
    ["refund_double_on_rsa", "bcq_payout_differs"],
    ("refund_double_on_rsa", "bcq_payout_differs"),
    [" refund_double_on_rsa ", "bcq_payout_differs", "", None],
    "refund_double_on_rsa, bcq_payout_differs",
    "refund_double_on_rsa;bcq_payout_differs",
])
def test_in_list_and_comma_text_are_the_same_condition(value):
    assert _both([{"column": "check_id", "op": "in", "value": value}]) == IN_TWO


def test_in_items_reads_every_spelling_once():
    assert in_items(["a", " b ", None, ""]) == ["a", "b"]
    assert in_items("a, b;c") == ["a", "b", "c"]
    assert in_items([1, 2]) == in_items("1, 2") == ["1", "2"]
    assert in_items(None) == []
    assert in_items({"a": 1}) is None
    assert in_items([["a"]]) is None


def test_list_on_a_single_value_comparator_is_never_compared_as_text():
    """``==`` with a list used to compare against the text "['a']" (match nothing); both
    engines now drop it like any un-buildable condition — and lint names it."""
    cond = {"column": "check_id", "op": "==", "value": ["bcq_payout_matches"]}
    with pytest.raises(ConditionError):
        conditions_mask(FRAME, [cond], "all")
    assert compose_conditions([cond], "all") is None
    assert "use op 'in'" in condition_problem(cond)


@pytest.mark.parametrize("cond, fragment", [
    ("x", "is an object"),
    ({"op": "==", "value": 1}, "no column"),
    ({"column": "c", "op": "=~", "value": 1}, "is not one of"),
    ({"column": "c", "op": "in", "value": {"a": 1}}, "list of values"),
    ({"column": "c", "op": "in", "value": []}, "no values"),
    ({"column": "c", "op": "in", "value": " , "}, "no values"),
    ({"column": "c", "op": "contains", "value": ""}, "needs a value"),
    ({"column": "c", "op": "!=", "value": {"v": 0}}, "compares ONE value"),
    ({"column": "c", "op": ">", "value": "null"}, "against null"),
    ({"column": "c", "op": "contains", "value": "x", "ci": "false"}, "ci must be"),
])
def test_condition_problem_names_every_shape_the_engines_cannot_evaluate(cond, fragment):
    assert fragment in condition_problem(cond)


@pytest.mark.parametrize("cond", [
    {"column": "c", "op": "in", "value": ["a"]},
    {"column": "c", "op": "in", "value": "a, b"},
    {"column": "c", "op": "==", "value": ""},
    {"column": "c", "op": "!="},
    {"column": "c", "op": ">=", "value": 0},
    {"column": "c", "op": "contains", "value": "x", "ci": False},
])
def test_condition_problem_accepts_every_shape_the_engines_evaluate(cond):
    assert condition_problem(cond) is None


def test_match_spellings_are_one_rule():
    assert match_problem(None) is None
    for ok in ("all", "any", "AND", "or", "bất kỳ"):
        assert match_problem(ok) is None
    assert "not 'all' or 'any'" in match_problem("some")
    anded = _both([{"column": "n", "op": ">", "value": 1}, {"column": "n", "op": "<", "value": 4}])
    ored = _both([{"column": "n", "op": "<", "value": 2}, {"column": "n", "op": ">", "value": 4}],
                 "bất kỳ")
    assert anded == [False, True, True, False, False]
    assert ored == [True, False, False, False, True]


def _w3_pack() -> dict:
    """A shipped pilot pack with an ``in`` condition: the AMS log-trace checks (conditions[] on
    rule_check_summary@1.1.0); W3 compares with ``==``/``!=``. #2333: W1-01's per-use-case
    missing-info checks (the former fixture) are rows of ams_ticket_required_fields now."""
    path = ROOT / "services/runtime/workforce_seed/packs/ams-log-trace.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _in_condition(pack: dict) -> dict:
    for wf in pack["workflows"]:
        for step in wf["definition"]["steps"]:
            params = step.get("params") or {}
            for rule in (params.get("rules") or []) + (params.get("checks") or []):
                for cond in rule.get("conditions") or []:
                    if cond.get("op") == "in" and len(in_items(cond["value"])) >= 2:
                        return cond
    raise AssertionError("pilot pack has no multi-value 'in' condition")


def test_lint_is_clean_on_the_w3_pack_in_both_spellings():
    pack = _w3_pack()
    assert check_conditions(pack, None) == []
    as_list = copy.deepcopy(pack)
    cond = _in_condition(as_list)
    n = len(in_items(cond["value"]))
    cond["value"] = in_items(cond["value"])
    assert isinstance(cond["value"], list) and len(cond["value"]) == n >= 2
    assert check_conditions(as_list, None) == []


def test_lint_flags_a_condition_the_engines_would_drop():
    pack = _w3_pack()
    _in_condition(pack)["value"] = {"refund_double_on_rsa": True}
    found = check_conditions(pack, None)
    assert [f.check for f in found] == ["conditions"]
    assert "list of values" in found[0].message
    assert found[0].where.endswith(".conditions[0]")


def test_lint_skips_a_library_placeholder_and_flags_empty_or_bad_match():
    assert check_conditions({"spec": {"checks": "${rules}", "x": {"conditions": "${c}"}}},
                            None) == []
    found = check_conditions({"r": [{"conditions": []},
                                    {"conditions": [{"column": "a", "op": "==", "value": 1}],
                                     "match": "some"}]}, None)
    assert [f.where for f in found] == ["$.r[0].conditions", "$.r[1].match"]
