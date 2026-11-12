"""Spec ams-w1-auto-access-monitor R-1: a left join's unmatched rows carry None (JSON null)
in the other side's cells — never NaN / pd.NA — so ``(x.col or '')`` guards read "no match"."""
import asyncio

import pandas as pd

from services.runtime.operations.base import OpContext
from services.runtime.operations.merge import execute
from services.runtime.specs.expr_engine import ExprEngine


def _join(**extra):
    left = pd.DataFrame({"pk": ["A", "B"], "n": [1, 2]})
    right = pd.DataFrame({"pk": ["A"], "workflow_id": ["wf_1"], "code": [105001]})
    params = {"mode": "join", "join_key": "pk", "join_how": "left", **extra}
    return asyncio.run(execute(params, [left, right], OpContext(expr=ExprEngine())))


def test_unmatched_right_cells_are_none_in_records():
    out = _join(mark_unmatched=True)
    rec = out.to_dict(orient="records")
    assert rec[1]["workflow_id"] is None and rec[1]["code"] is None
    assert (rec[1]["workflow_id"] or "") == ""
    assert rec[0]["workflow_id"] == "wf_1" and rec[0]["code"] == 105001
    assert list(out["_join_status"]) == ["both", "left_only"]


def test_asymmetric_join_float_keeps_nan_and_complete_columns_keep_dtype():
    left = pd.DataFrame({"a": ["A", "B"], "n": [1, 2]})
    right = pd.DataFrame({"b": ["A"], "v": [3.5]})
    out = asyncio.run(execute({"mode": "join", "left_on": "a", "right_on": "b",
                               "join_how": "left"}, [left, right], OpContext(expr=ExprEngine())))
    v = out.to_dict(orient="records")[1]["v"]
    # float columns keep NaN + dtype (numeric aggregates downstream unchanged)
    assert v != v and pd.api.types.is_float_dtype(out["v"].dtype)
    assert pd.api.types.is_integer_dtype(out["n"].dtype)


def test_a_list_cell_beside_an_unmatched_row_stays_a_value():
    """T-28: a reference column of lists (``labels: []``) joined where another row has no
    match — the null cleanup used ``pd.isna`` on each cell, which answers an ARRAY for a list
    and crashed ("truth value of an empty array is ambiguous")."""
    left = pd.DataFrame({"k": ["A", "B"]})
    right = pd.DataFrame({"k": ["A"], "labels": [[]], "tags": [["x", "y"]]})
    out = asyncio.run(execute({"mode": "join", "join_key": "k", "join_how": "left",
                               "mark_unmatched": True}, [left, right],
                              OpContext(expr=ExprEngine())))
    rec = out.to_dict(orient="records")
    assert (rec[0]["labels"], rec[0]["tags"]) == ([], ["x", "y"])
    assert (rec[1]["labels"], rec[1]["tags"], rec[1]["_join_status"]) == (None, None, "left_only")
