"""Factory S2-H4 — a rule catalogue as a reference TABLE (detect ``checks_table``).

A business owner's rule list (C&B "danh mục thông tin cơ bản + rule", HRB-12) is masterdata:
``row_rule_check@1.1.0`` takes it as the optional table input ``rules`` (one condition per
row, rows of a ``check_id`` AND-ed — ``operations/_rule_rows.py``) next to the usage's const
``checks``. Pinned: the fold rule, fail-loud on a malformed table, an absent table adds no
check, an id clash is refused, and 1.0.0 stays byte-identical (immutable). Synthetic data.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations._rule_rows import RuleRowsError, fold_rule_rows

KM = "Khoản mục không có trong danh mục"


def _row(cid, column, op, value, reason="r", **kw):
    return {"check_id": cid, "column": column, "op": op, "value": value, "reason": reason,
            "severity": "error", **kw}


def test_rows_of_one_check_id_are_one_check_with_and_ed_conditions():
    checks = fold_rule_rows([_row("am", "amount", "<", "0", "âm"),
                             _row("km", "item", "!=", "a", KM, ci=False),
                             _row("km", "item", "!=", "b", KM, ci=False)])
    assert checks == [
        {"id": "am", "conditions": [{"column": "amount", "op": "<", "value": "0"}],
         "match": "all", "reason": "âm", "severity": "error"},
        {"id": "km", "match": "all", "reason": KM, "severity": "error",
         "conditions": [{"column": "item", "op": "!=", "value": "a", "ci": False},
                        {"column": "item", "op": "!=", "value": "b", "ci": False}]}]


def test_a_blank_cell_is_absent_and_the_default_severity_blocks():
    (check,) = fold_rule_rows([{"check_id": "x", "column": "c", "op": "==", "value": float("nan"),
                                "ci": None, "reason": "", "severity": None}])
    assert check["conditions"] == [{"column": "c", "op": "=="}] and check["severity"] == "error"


@pytest.mark.parametrize("rows, match", [
    ([], "rỗng"),
    ([{"column": "a", "op": "==", "value": "1"}], "check_id"),
    ([_row("x", "a", "~", "1")], "op"),
    ([_row("x", "", "==", "1")], "column"),
    ([_row("x", "a", "in", "")], "in"),
    ([{**_row("x", "a", "==", "1"), "colour": "red"}], "colour"),
    ([{**_row("x", "a", "==", "1"), "severity": "fatal"}], "severity"),
    ([_row("x", "a", "==", "1", "one"), _row("x", "b", "==", "2", "two")], "reason"),
])
def test_a_malformed_rule_table_fails_loud(rows, match):
    with pytest.raises(RuleRowsError, match=match):
        fold_rule_rows(rows)


def _detect(params: dict, data: pd.DataFrame, board: dict) -> pd.DataFrame:
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.detect import execute
    from services.runtime.specs.expr_engine import ExprEngine

    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": board})
    return asyncio.run(execute(params, data, ctx))


ROWS = pd.DataFrame([{"line": "D-1", "employee_id": "NV-MOCK-1", "item": "a", "amount": 5},
                     {"line": "D-2", "employee_id": "", "item": "a", "amount": 5},
                     {"line": "D-3", "employee_id": "NV-MOCK-3", "item": "z", "amount": -1}])
CONST = [{"id": "thieu_ma", "conditions": [{"column": "employee_id", "op": "==", "value": ""}],
          "reason": "thiếu mã", "severity": "error"}]
TABLE = pd.DataFrame([_row("am", "amount", "<", "0", "âm"),
                      _row("km", "item", "!=", "a", KM, ci=False)])
PARAMS = {"emit": "exceptions", "check_form": "conditions", "checks": CONST,
          "checks_table": "rules"}


def test_the_table_rules_join_the_const_checks():
    out = _detect(PARAMS, ROWS, {"rules": TABLE})
    assert dict(zip(out["line"], out["check_id"])) == {"D-2": "thieu_ma", "D-3": "am; km"}


def test_an_absent_rule_table_adds_no_check():
    out = _detect(PARAMS, ROWS, {})
    assert list(out["line"]) == ["D-2"]


def test_a_table_check_id_that_clashes_with_a_const_check_is_refused():
    from services.runtime.operations.base import OperationError

    clash = pd.DataFrame([_row("thieu_ma", "amount", "<", "0")])
    with pytest.raises(OperationError, match="trùng"):
        _detect(PARAMS, ROWS, {"rules": clash})
    with pytest.raises(OperationError, match="emit"):
        _detect({k: v for k, v in PARAMS.items() if k != "emit"}, ROWS, {"rules": TABLE})
    with pytest.raises(OperationError, match="bảng luật"):
        _detect(PARAMS, ROWS, {"rules": "not a table"})


def test_row_rule_check_1_1_0_is_a_compatible_minor_and_1_0_0_is_unchanged():
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import infer_bump
    from services.runtime.workforce_seed import load_pack

    entries = {e["version"]: e for e in load_pack("library-rules")["skills"]
               if e["skill_id"] == "row_rule_check"}
    assert infer_bump(entries["1.0.0"]["spec"], entries["1.1.0"]["spec"]) == "minor"
    assert "checks_table" not in entries["1.0.0"]["spec"]["operations"][0]["params"]
    rules = next(i for i in entries["1.1.0"]["spec"]["inputs"] if i["name"] == "rules")
    assert (rules["type"], rules["source"], rules["required"]) == ("table", "skill", False)
    for entry in entries.values():  # the contract case of each version (maintainer gate)
        assert case_trial(entry, case_for(entry))
