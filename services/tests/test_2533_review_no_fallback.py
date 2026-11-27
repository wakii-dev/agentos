"""#2533 (spec ams-review-no-fallback-comment R-1, R-2): a run that stopped on a case the AI was
not sure about (``degrade_when_skipped`` ``review``, #2489) already went to the «Cần xử lý» queue,
so the #2517 ``on_no_handback`` fallback must NOT hand it to WF-W1-02 (which comments on Jira).

Real cases (2026-11-27): TADS-67735 run_b7ef0ff9509a4ee6 → W1-02 run_8e5f261cbb8c4b06;
TADS-67737 run_976a6199178c47c2 → run_c5d198632093428b; TADS-67741 run_c3f9a76c77514789 →
run_31d144acb0074a98 — each a «Cần xử lý» row AND a «Chưa kiểm được, AMS xử lý tay» comment.

Red when reverted:
  * ``tail_handoff`` ignoring ``reviewed`` → ``test_a_reviewed_degraded_run_never_hands``;
  * ``reviewed_stop`` not reading ``review_codes`` → ``test_reviewed_stop_follows_the_review_code``;
  * the INC-03 pack losing its ``review`` cases → ``test_every_inc03_stop_is_a_reviewed_stop``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs import no_handback as nh
from services.tests.test_ams_2517_no_handback import CONTRACT

W2 = (Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
      / "ams-w2-order-payment-investigation.json")
STEP = {"id": "s06j_handoff", "guard": "decision == 'needs_requester'",
        "degrade_when_skipped": {"reason": "Chưa có kết luận.", "cases": [
            {"when": "decision == 'read_unconfirmed'", "reason": "AI chưa đọc chắc ảnh.",
             "review": "read_unconfirmed"},
            {"when": "decision == 'no_monitor'", "reason": "Ticket chưa có Monitor."}]}}
SKIPPED = {"s06j_handoff": {"skipped": True}}


def _vars(decision: str) -> dict:
    return {"decision": decision, **SKIPPED}


# ── pure decision ────────────────────────────────────────────────────────────

def test_a_reviewed_degraded_run_never_hands():
    assert nh.tail_handoff(CONTRACT, status="degraded", error="AI chưa đọc chắc ảnh.",
                           results={}, reviewed=True) is None


@pytest.mark.parametrize("status", ["failed", "partially_failed", "succeeded"])
def test_reviewed_only_skips_a_degraded_run(status):
    """``reviewed`` comes from a degrade declaration, so it can only mean a degraded run; any
    other end keeps the #2517 hand."""
    assert nh.tail_handoff(CONTRACT, status=status, error=None, results={}, reviewed=True)


def test_a_degraded_run_without_review_still_hands_as_before():
    step, resolved = nh.tail_handoff(CONTRACT, status="degraded", error="Dừng.", results={})
    assert step["id"] == nh.STEP_ID and resolved["target_workflow"] == "wf_ams_w1_02"


def test_reviewed_stop_follows_the_review_code():
    assert nh.reviewed_stop([STEP], SKIPPED, _vars("read_unconfirmed")) is True
    assert nh.reviewed_stop([STEP], SKIPPED, _vars("no_monitor")) is False   # no review code
    ran = {"s06j_handoff": {"ok": True}}
    assert nh.reviewed_stop([STEP], ran, {"decision": "read_unconfirmed", **ran}) is False


# ── the shipped INC-03 packs: every stop with a Monitor is a reviewed stop ───

def _steps(wid: str) -> list[dict]:
    pack = json.loads(W2.read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == wid)["definition"]["steps"]


@pytest.mark.parametrize("wid", ["wf_ams_inc_03_1", "wf_ams_inc_03_2"])
def test_every_inc03_stop_is_a_reviewed_stop(wid):
    steps = _steps(wid)
    cases = next(s for s in steps if s["id"] == "s06j_handoff")["degrade_when_skipped"]["cases"]
    codes = [c["review"] for c in cases if "review" in c]
    assert "read_unconfirmed" in codes
    for code in codes:
        vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": code}]},
                 "s06f_ticket_text": {"rows_derived": [{"review_reason": "Lý do mẫu."}]},
                 "s06j_handoff": {"skipped": True}}
        assert nh.reviewed_stop([s for s in steps if s["id"] == "s06j_handoff"],
                                {"s06j_handoff": {"skipped": True}}, vars_) is True, code
