"""tk_845d625c0e (Demo Readiness P1) — intake readiness/risk triage tests."""

from __future__ import annotations

from services.api.readiness_triage import rai_enrich_available, risk_score, readiness_from_validator, triage


def test_risk_keywords_tang_score() -> None:
    score, reasons = risk_score("fullflow", "sửa lỗi crash mất dữ liệu production", 1)
    assert score >= 40 and len(reasons) >= 2


def test_risk_spec_ngan_va_multi_repo() -> None:
    score, _ = risk_score("quickfix", "ngắn", 2)
    assert score >= 40  # quickfix 10 + ngắn 15 + multi-repo 15


def test_readiness_from_validator() -> None:
    assert readiness_from_validator([]) == "ready"
    assert readiness_from_validator(["Consistency check"]) == "needs_spec"


def test_triage_shape() -> None:
    t = triage("fullflow", "spec đủ dài hơn 200 ký tự để tránh cộng điểm spec ngắn " * 3, 1, [])
    assert t["readiness"] == "ready" and t["risk"]["level"] in ("low", "medium")
    assert t["raiEnrichAvailable"] is False  # env rỗng → tắt (fail-safe)
