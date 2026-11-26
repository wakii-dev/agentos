"""Exception stage — "tách + duyệt": flagged rows are LISTED for a person, never silently
dropped by a filter nor shipped; deliverables read the valid rows behind a human gate.

Fixture mirrors the overtime process: an unknown mail (join miss), an unreadable/negative
time range (hours null), a resigned employee and hours above a limit (warn only).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import detect, merge
from services.runtime.operations._detect_partition import partition
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

CHECKS = [
    {"id": "E1", "reason": "Mail không có trong Danh bạ",
     "conditions": [{"column": "_join_status", "op": "==", "value": "left_only"}]},
    {"id": "E3", "reason": "Khung giờ không đọc được hoặc giờ kết thúc ≤ giờ bắt đầu",
     "conditions": [{"column": "Số giờ", "op": "==", "value": "null"}]},
    {"id": "E5", "reason": "Nhân viên đã nghỉ việc",
     "conditions": [{"column": "Tình trạng", "op": "==", "value": "Đã nghỉ việc"}]},
    {"id": "V4", "reason": "Vượt ngưỡng giờ", "severity": "warn",
     "conditions": [{"column": "Số giờ", "op": ">", "value": "6"}]},
]


def _frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Mail": ["A1", "B2", "X9", "C3", "D4"],
        "_join_status": ["both", "both", "left_only", "both", "both"],
        "Tình trạng": ["Đang làm", "Đang làm", None, "Đã nghỉ việc", "Đang làm"],
        "Số giờ": [4.5, None, 4.0, 3.0, 7.0],
    })


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def test_valid_rows_exclude_only_blocking_violations():
    valid = partition(_frame(), CHECKS, "valid", ExprEngine())
    assert list(valid["Mail"]) == ["A1", "D4"]  # D4 is only a WARN (over the limit)


def test_exceptions_list_every_flagged_row_with_ids_and_reasons():
    exc = partition(_frame(), CHECKS, "exceptions", ExprEngine())
    assert list(exc["Mail"]) == ["B2", "X9", "C3", "D4"]
    assert list(exc["check_id"]) == ["E3", "E1", "E5", "V4"]
    assert exc.loc[exc["Mail"] == "X9", "reason"].iloc[0] == "Mail không có trong Danh bạ"


def test_summary_is_the_reconciliation_table():
    assert partition(_frame(), CHECKS, "summary", ExprEngine()) == {
        "total": 5, "valid": 2, "exceptions": 4, "blocked": 3,
        "by_check": {"E1": 1, "E3": 1, "E5": 1, "V4": 1},
        # Human-readable reasons of the checks that fired (count > 0), declaration order.
        "reasons": ["Mail không có trong Danh bạ",
                    "Khung giờ không đọc được hoặc giờ kết thúc ≤ giờ bắt đầu",
                    "Nhân viên đã nghỉ việc", "Vượt ngưỡng giờ"],
        "reasons_text": ("Mail không có trong Danh bạ; Khung giờ không đọc được "
                         "hoặc giờ kết thúc ≤ giờ bắt đầu; Nhân viên đã nghỉ việc; "
                         "Vượt ngưỡng giờ"),
    }


@pytest.mark.parametrize("bad", [
    [{"reason": "no id", "conditions": [{"column": "Mail", "op": "==", "value": "A1"}]}],
    [{"id": "C", "reason": "no rule"}],
    [{"id": "C", "conditions": [{"column": "NOPE", "op": "==", "value": "1"}]}],
])
def test_malformed_check_fails_loud(bad):
    with pytest.raises(OperationError):
        partition(_frame(), bad, "valid", ExprEngine())


def test_detect_op_emit_keeps_the_legacy_findings_shape_by_default():
    df = pd.DataFrame({"x": [1, 5]})
    legacy = asyncio.run(detect.execute({"checks": [{"id": "big", "predicate": "x > 3"}]}, df, _ctx()))
    assert list(legacy.columns) == ["row_index", "check_id", "severity"]
    valid = asyncio.run(detect.execute({"checks": CHECKS, "emit": "valid"}, _frame(), _ctx()))
    assert list(valid["Mail"]) == ["A1", "D4"]


def test_join_mark_unmatched_names_the_rows_without_a_match():
    left = pd.DataFrame({"Mail": ["A1", "X9"], "h": [1, 2]})
    right = pd.DataFrame({"Mail ngắn gọn": ["A1"], "Mã": ["105001"]})
    params = {"mode": "join", "join_how": "left", "left_on": ["Mail"],
              "right_on": ["Mail ngắn gọn"], "mark_unmatched": True}
    out = asyncio.run(merge.execute(params, [left, right], _ctx()))
    assert list(out["_join_status"]) == ["both", "left_only"]
    plain = asyncio.run(merge.execute({**params, "mark_unmatched": False}, [left, right], _ctx()))
    assert "_join_status" not in plain.columns


def test_two_chained_mark_unmatched_joins_do_not_collide_on_the_status_column():
    """A 2-way reconciliation builds a key spine then left-joins each side with
    ``mark_unmatched`` (the MBB case). The 2nd join inherits ``_join_status`` from
    the 1st; without a free indicator name pandas raised "Cannot use name of an
    existing column for indicator column" and the op crashed. Both stages must now
    keep their OWN match status under distinct names."""
    spine = pd.DataFrame({"KEY_ID": ["k1", "k2", "k3"]})      # k1 CT-only, k2 both, k3 SP-only
    ct = pd.DataFrame({"KEY_ID": ["k1", "k2"], "CT_AMOUNT": [10, 20]})
    sp = pd.DataFrame({"KEY_ID": ["k2", "k3"], "SP_AMOUNT": [20, 30]})
    jp = {"mode": "join", "join_how": "left", "join_key": ["KEY_ID"], "mark_unmatched": True}

    step1 = asyncio.run(merge.execute(jp, [spine, ct], _ctx()))
    assert list(step1["_join_status"]) == ["both", "both", "left_only"]

    # 2nd join inherits _join_status from step1 → must not crash, must suffix.
    step2 = asyncio.run(merge.execute(jp, [step1, sp], _ctx()))
    assert "_join_status" in step2.columns      # CT-side status preserved
    assert "_join_status_2" in step2.columns     # SP-side status under a free name
    assert list(step2["_join_status_2"]) == ["left_only", "both", "both"]


def _build(checks):
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = {
        "sources": [{"name": "A", "kind": "file", "role": "input"}],
        "transforms": [{"op": "filter", "from_ref": "A", "params": {
            "mode": "keep", "match": "all", "conditions": [{"column": "Mail", "op": "!=", "value": ""}]}}],
        "output": [{"name": "Biểu mẫu", "format": "xlsx", "columns": ["Mail"]}],
        "checks": checks,
    }
    mapped = {"mapped": [{"element_ref": r, "unknown": False} for r in ("sources[0]", "transforms[0]")]}
    return build_from_mapped(intake, mapped, tenant_id="fptshop", name="Tăng ca")


def test_builder_puts_valid_rows_behind_a_guarded_human_gate():
    res = _build(CHECKS)
    assert res.get("ok") is True, res.get("issues")
    steps = {s["id"]: s for s in res["definition"]["steps"]}
    assert {"check_exceptions", "report_exceptions", "gate_exceptions"} <= set(steps)
    gate = steps["gate_exceptions"]
    assert gate["type"] == "approval"
    assert gate["guard"] == "check_exceptions_summary.exceptions > 0"
    assert "report_exceptions" in (gate.get("depends_on") or [])
    main = steps["report_output"]
    assert "gate_exceptions" in (main.get("depends_on") or [])
    op = main["config"]["skill_spec"]["operations"][0]
    assert op["input_ref"] == "check_exceptions_valid"


def test_builder_without_checks_is_unchanged():
    res = _build([])
    ids = {s["id"] for s in res["definition"]["steps"]}
    assert not ids & {"check_exceptions", "report_exceptions", "gate_exceptions"}


def test_left_join_keeps_integer_codes_integer():
    """A left join with an unmatched row must not turn employee code 105001 into 105001.0."""
    left = pd.DataFrame({"Mail": ["A1", "X9"]})
    right = pd.DataFrame({"Mail ngắn gọn": ["A1"], "Inside Thuốc": [105001]})
    params = {"mode": "join", "join_how": "left", "left_on": ["Mail"], "right_on": ["Mail ngắn gọn"]}
    out = asyncio.run(merge.execute(params, [left, right], _ctx()))
    # #1845 (3a14d55c, _nulls_to_none): a column with an unmatched cell is object dtype with
    # a Python None, so the dtype is no longer Int64 — the cell must still be an int.
    code = out["Inside Thuốc"].iloc[0]
    assert code == 105001 and isinstance(code, int) and not isinstance(code, float)
    assert str(code) == "105001"
    assert out["Inside Thuốc"].iloc[1] is None


def test_a_transform_missing_from_the_mapping_is_refused_not_dropped():
    """An intake edit that adds a step without a mapping entry must not vanish silently."""
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = {
        "sources": [{"name": "A", "kind": "file", "role": "input"}],
        "transforms": [
            {"op": "filter", "from_ref": "A", "params": {"mode": "keep", "match": "all",
             "conditions": [{"column": "Mail", "op": "!=", "value": ""}]}},
            {"op": "derive", "description": "STT", "params": {"field": "x", "expr": "1"}},
        ],
        "output": [{"name": "Out", "format": "xlsx"}],
    }
    mapped = {"mapped": [{"element_ref": r, "unknown": False} for r in ("sources[0]", "transforms[0]")]}
    res = build_from_mapped(intake, mapped, tenant_id="fptshop", name="n")
    assert res.get("ok") is False
    assert any("T2" in i and "chưa được ánh xạ" in i for i in res["issues"])
