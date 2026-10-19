"""Pure-logic unit tests for the generic conversation-structure analyzer + auto-pass
gating (round-2 calibration fix). No DB / no LLM — runnable standalone:

    PYTHONPATH=. .venv/bin/python -m pytest services/tests/test_scoring_conversation.py -q
"""
from __future__ import annotations

from services.runtime.scoring import pharma_chat_ai_v2
from services.runtime.scoring.conversation import analyze, should_autopass
from services.runtime.scoring.evaluate import _apply_autopass_gating


def _step(rubric, sid):
    return {s.id: s for s in rubric.steps}[sid]


def test_analyze_last_speaker_and_no_reply():
    t = "[08:00] Customer: có thuốc ho không\n[08:01] Worker: dạ có ạ 50k"
    f = analyze(t)
    assert f.last_speaker == "worker"
    assert f.customer_no_reply_at_end is True
    assert f.n_customer == 1 and f.n_worker == 1


def test_analyze_customer_last_no_autopass_signal():
    t = "[08:00] Worker: dạ em chào\n[08:01] Customer: ok cảm ơn"
    f = analyze(t)
    assert f.last_speaker == "customer"
    assert f.customer_no_reply_at_end is False


def test_phone_and_checkout_detection():
    t = "[08:00] Customer: cho mình đặt 2 hộp, sđt 0912345678"
    f = analyze(t)
    assert "__phone__" in f.customer_signals
    assert f.reached_checkout is True


def test_autopass_when_customer_ghosted_and_no_checkout():
    r = pharma_chat_ai_v2()
    t = "[08:00] Customer: thuốc ho giá nhiêu\n[08:01] Worker: dạ 50k ạ\n[08:02] Worker: anh cần thêm gì không ạ"
    f = analyze(t)
    ap, _ = should_autopass(_step(r, "pt_giao_hang"), f)
    assert ap is True  # flow never reached checkout + customer stopped replying


def test_no_autopass_when_real_order_missing_payment():
    r = pharma_chat_ai_v2()
    # customer clearly checked out (2 hộp) but never mentioned a payment method
    t = "[08:00] Customer: cho mình lấy 2 hộp canxi nhé\n[08:01] Worker: dạ vâng ạ"
    f = analyze(t)
    ap, _ = should_autopass(_step(r, "pt_thanh_toan"), f)
    assert ap is False  # real order + no payment keyword → a genuine omission still counts


def test_autopass_when_customer_provided_delivery_keyword():
    r = pharma_chat_ai_v2()
    t = "[08:00] Customer: ship về nhà giúp mình\n[08:01] Worker: dạ vâng"
    f = analyze(t)
    ap, why = should_autopass(_step(r, "pt_giao_hang"), f)
    assert ap is True and "cung cấp" in why


def test_gating_clears_flagged_violations_on_ghosted_chat():
    r = pharma_chat_ai_v2()
    f = analyze("[08:00] Customer: hỏi giá\n[08:01] Worker: dạ 50k")
    ev = {
        "intent": "tu_van_mua",
        "per_step": {
            "pt_giao_hang": {"violations": ["no_delivery_method"], "reason": "x"},
            "tong_hop_don": {"violations": ["no_summary_after_confirm"], "reason": "y"},
        },
        "communication_deduction": 0, "critical_pct": 0, "critical_reason": "",
    }
    g = _apply_autopass_gating(ev, r, f)
    assert g["per_step"]["pt_giao_hang"]["violations"] == []
    assert g["per_step"]["tong_hop_don"]["violations"] == []


def test_no_substitute_weight_is_three():
    r = pharma_chat_ai_v2()
    oos = [v for v in _step(r, "xac_dinh_nhu_cau").violations if v["id"] == "wrong_oos_kb"][0]
    assert oos["deduct"] == 3  # điểm liệt per human verify


def test_analyze_never_raises_on_garbage():
    for t in ("", None, "no roles here", "::::", "[x] : y"):
        analyze(t)  # must not raise
