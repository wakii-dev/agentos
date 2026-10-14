"""Deterministic aggregate() scoring tests (D4) — pure logic, no DB/LLM.

Standalone-runnable (feeds only pure functions). Moved here from /tmp/rtest per
Stage 1 exit gate. See services/runtime/scoring/aggregate.py.
"""
import pytest
from services.runtime.scoring import RubricConfig, aggregate, pharma_chat_v1


def test_rubric_seed_valid():
    r = pharma_chat_v1()
    assert r.id == "pharma_chat_v1" and r.total_max == 10
    assert "xu_ly_tinh_huong" in r.step_ids()


def test_rubric_validate_rejects_bad():
    with pytest.raises(ValueError):
        RubricConfig.from_dict({"id": "x", "total_max": 5, "steps": []})  # no steps
    with pytest.raises(ValueError):
        RubricConfig.from_dict({"id": "x", "total_max": 5,
                                "steps": [{"id": "a", "max": 0, "criteria": ""}]})  # max<=0


def test_full_marks_when_all_perfect():
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 1}, "buoc2": {"score": 2}, "buoc3": {"score": 2},
           "buoc4": {"score": 2}, "xu_ly_tinh_huong": {"score": 3}}
    res = aggregate(rubric=r, intent="tu_van_mua", per_step=per)
    assert res.total == 10.0 and res.critical_pct == 0


def test_non_applicable_step_autopass_not_zero():
    # intent=hoi_chung: buoc2/3/4 don't apply → auto-pass full, never drag score down.
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 1}, "xu_ly_tinh_huong": {"score": 3}}
    res = aggregate(rubric=r, intent="hoi_chung", per_step=per)
    byid = {s.step_id: s for s in res.steps}
    assert byid["buoc2"].applicable is False and byid["buoc2"].score == byid["buoc2"].max
    assert res.total == 10.0  # 1 + (2+2+2 auto) + 3


def test_communication_deduction_clamped():
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 1}, "buoc2": {"score": 2}, "buoc3": {"score": 2},
           "buoc4": {"score": 2}, "xu_ly_tinh_huong": {"score": 3}}
    res = aggregate(rubric=r, intent="tu_van_mua", per_step=per, communication_deduction=-5)
    assert res.communication_deduction == -1.0  # clamped to max_deduct=1
    assert res.total == 9.0


def test_critical_100_zeroes_score_the_POC_bug():
    # The POC bug: LLM said critical=100% but total=2.5. Deterministic → MUST be 0.
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 1}, "buoc2": {"score": 2}, "buoc3": {"score": 2},
           "buoc4": {"score": 2}, "xu_ly_tinh_huong": {"score": 3}}
    res = aggregate(rubric=r, intent="tu_van_mua", per_step=per,
                    critical_pct=100, critical_reason="không tạo đơn khi đủ điều kiện")
    assert res.total == 0.0


def test_critical_50_halves():
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 1}, "buoc2": {"score": 2}, "buoc3": {"score": 2},
           "buoc4": {"score": 2}, "xu_ly_tinh_huong": {"score": 3}}
    res = aggregate(rubric=r, intent="tu_van_mua", per_step=per, critical_pct=50)
    assert res.total == 5.0


def test_step_score_clamped_to_max_and_floor():
    r = pharma_chat_v1()
    per = {"buoc1": {"score": 99}, "buoc2": {"score": -3}, "buoc3": {"score": 1},
           "buoc4": {"score": 1}, "xu_ly_tinh_huong": {"score": 1}}
    res = aggregate(rubric=r, intent="tu_van_mua", per_step=per)
    byid = {s.step_id: s for s in res.steps}
    assert byid["buoc1"].score == 1.0   # clamped to max 1
    assert byid["buoc2"].score == 0.0   # floored at 0
    assert res.total == 4.0  # 1+0+1+1+1
