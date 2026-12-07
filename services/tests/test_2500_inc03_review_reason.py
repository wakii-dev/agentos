"""GitLab #2500 — a stop of INC-03.1 / INC-03.2 with a Monitor ("AI chưa chắc", e.g. TADS-67626
read_unconfirmed) carries ONE reason: its own. #2489 dropped the stop_to_monitor case of
``s06i_handoff`` but kept ``and stop_to_monitor != 1`` in its ``unless``, so the W1-02 skip
degraded the run too and its default sentence («Chưa chuyển WF-W1-02 … ams_w2_conclusions»)
was glued in front of the stop reason.

Red when reverted: put the ``stop_to_monitor != 1`` arm back in either ``unless``.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.run_terminal import degrade_causes
from services.tests.test_s3_w2_pack import _pack

DETAIL = "Đơn 80006239781794888242925 — Chưa đọc chắc ảnh"


def _steps(wf_id: str) -> list[dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
    return [s for s in wf["definition"]["steps"] if s["id"] in ("s06i_handoff", "s06j_handoff")]


@pytest.mark.parametrize("wf_id", ["wf_ams_inc_03_1", "wf_ams_inc_03_2"])
def test_a_monitor_stop_has_only_its_own_reason(wf_id):
    out = {"s06i_handoff": {"skipped": True}, "s06j_handoff": {"skipped": True}}
    vars_ = {
        **out, "pl": "", "project_key": "TADS",
        "s06c_ticket_decision": {"decisions": [
            {"check_id": "read_unconfirmed", "reason": "Chưa đọc chắc ảnh"}]},
        "s06d_conclusion": {"rows_mapped": [{"pl": ""}]},
        "s06f_ticket_text": {"rows_derived": [{"stop_to_monitor": 1, "detail_text": DETAIL, "review_reason": "AI chưa đọc chắc ảnh: x"}]},
    }
    reasons = [r for r, _ in degrade_causes(_steps(wf_id), out, vars_=vars_)]
    assert len(reasons) == 1, reasons
    assert "WF-W1-02" not in reasons[0]
    assert reasons[0] == "AI chưa đọc chắc ảnh: x"


@pytest.mark.parametrize("wf_id", ["wf_ams_inc_03_1", "wf_ams_inc_03_2"])
def test_a_conclusion_without_a_pl_still_says_w1_02_was_not_reached(wf_id):
    out = {"s06i_handoff": {"skipped": True}, "s06j_handoff": {"skipped": True}}
    vars_ = {
        **out, "pl": "", "project_key": "TADS",
        "s06c_ticket_decision": {"decisions": [{"check_id": "not_paid", "reason": "x"}]},
        "s06d_conclusion": {"rows_mapped": [{"pl": ""}]},
        "s06f_ticket_text": {"rows_derived": [{"stop_to_monitor": 0, "detail_text": ""}]},
    }
    reasons = [r for r, _ in degrade_causes(_steps(wf_id), out, vars_=vars_)]
    assert any("WF-W1-02" in r for r in reasons), reasons


# ── R-7: the reason a person reads — what · where · what to do, then the details ──

from services.tests.test_ams_2158_inc03_unviewable_order_code import (  # noqa: E402
    W2, W2_OVERLAY, _derive, _load, _steps as _steps_of,
)

WORKFLOWS = ("wf_ams_inc_03_1", "wf_ams_inc_03_2")
WHERE = ("Chưa đọc chắc mã đơn trên ảnh screenshot-2.png (đọc trên ảnh: 8000623978179488242925;"
         " OCR: 8000623978179488242925)")


def _text(wf: str, decision: str, **kw) -> dict:
    row = {"note_lines": [DETAIL], "image_lines": None, "fields": None, "decision": decision,
           "decision_reason": "Chưa đọc chắc ảnh — luật kỹ thuật", "reporter_name": "nv.mau",
           "reporter": "nv.mau", "unusable_text": "", "fetch_failed_text": "",
           "requester_lines": None, "asks": None, "codes_phrase": "đơn LC-1", "has_monitor": "1"}
    row.update(kw)
    return _derive(_steps_of(W2, wf)["s06f_ticket_text"], row)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_read_unconfirmed_reason_says_what_where_and_what_to_do(wf):
    got = _text(wf, "read_unconfirmed", unconfirmed_text=WHERE)["review_reason"]
    head, todo, detail = got.split("\n")
    assert head == "AI chưa đọc chắc ảnh: " + WHERE
    assert todo.startswith("Việc cần làm: mở ảnh đối chiếu với ticket")
    assert "«Chạy lại»" in todo and "«Đã xử lý tay»" in todo
    assert detail.startswith("Chi tiết: " + DETAIL)
    assert "OCR của cùng ảnh" not in got  # the rules technical sentence stays out


# ── R-7: the reason a person reads — what · where · what to do, then the details ──

from services.tests.test_ams_2158_inc03_unviewable_order_code import (  # noqa: E402
    W2,
    W2_OVERLAY,
    _derive,
    _load,
)
from services.tests.test_ams_2158_inc03_unviewable_order_code import _steps as _steps_of  # noqa: E402

WORKFLOWS = ("wf_ams_inc_03_1", "wf_ams_inc_03_2")
WHERE = ("Chưa đọc chắc mã đơn trên ảnh screenshot-2.png (đọc trên ảnh: 8000623978179488242925;"
         " OCR: 8000623978179488242925)")


def _text(wf: str, decision: str, **kw) -> dict:
    row = {"note_lines": [DETAIL], "image_lines": None, "fields": None, "decision": decision,
           "decision_reason": "Chưa đọc chắc ảnh — luật kỹ thuật", "reporter_name": "nv.mau",
           "reporter": "nv.mau", "unusable_text": "", "fetch_failed_text": "",
           "requester_lines": None, "asks": None, "codes_phrase": "đơn LC-1", "has_monitor": "1"}
    row.update(kw)
    return _derive(_steps_of(W2, wf)["s06f_ticket_text"], row)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_read_unconfirmed_reason_says_what_where_and_what_to_do(wf):
    got = _text(wf, "read_unconfirmed", unconfirmed_text=WHERE)["review_reason"]
    head, todo, detail = got.split("\n")
    assert head == "AI chưa đọc chắc ảnh: " + WHERE
    assert todo.startswith("Việc cần làm: mở ảnh đối chiếu với ticket")
    assert "«Chạy lại»" in todo and "«Đã xử lý tay»" in todo
    assert detail.startswith("Chi tiết: " + DETAIL)
    assert "OCR của cùng ảnh" not in got  # the rule's technical sentence stays out


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_stop_code_has_its_own_title_and_action(wf):
    stops = _text(wf, "no_result")["stop_ids"]
    for code in stops:
        row = _text(wf, code)
        assert row["stop_action"], code
        assert row["stop_title"] != row["decision_reason"], code
        assert row["review_reason"].startswith(row["stop_title"])


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_every_review_case_reads_the_short_reason(wf):
    cases = _steps_of(W2, wf)["s06j_handoff"]["degrade_when_skipped"]["cases"]
    review = [c for c in cases if c.get("review")]
    assert review and all(
        c["reason"] == "${s06f_ticket_text.rows_derived.0.review_reason}" for c in review)
    assert any(not c.get("review") for c in cases)  # no_monitor keeps its own sentence


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_authoring_overlay_matches_the_finished_pack(wf):
    fin = _steps_of(W2, wf)
    aut = _load(W2_OVERLAY)["workflows"][wf]["steps"]
    assert aut["s06f_ticket_text"]["params"] == fin["s06f_ticket_text"]["params"]
    for sid in ("s06i_handoff", "s06j_handoff"):
        assert aut[sid]["degrade_when_skipped"] == fin[sid]["degrade_when_skipped"], sid
