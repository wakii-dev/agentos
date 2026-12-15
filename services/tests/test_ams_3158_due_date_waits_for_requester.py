"""#3158 (TADS-68893, run_75b42645bd6b4281): SR-22.1 asks the requester back, yet WF-W1-02 wrote a Due date.

The use case tells W1-02 it is waiting (``awaiting_requester``); W1-02 then writes no Due date. The
hand-off binding of the real pack is resolved and fed to W1-02's own expressions (offline, no DB).
"""
from __future__ import annotations

import pytest

from services.tests._ams_need_info_w102 import resolve_handoff, w102
from services.tests.test_ams_2121_sr23_gapfix import _steps
from services.tests.test_ams_2132_sr221_pack import WF, _step5
from services.tests.test_ams_w1_02_conclusion_approval import _wf

ORDER = "80006523641796138406577"
ASKS_BACK = {
    "order_not_found": {"check_id": "order_not_found", "code_valid": 1, "order_code": ORDER, "missing": []},
    "info_incomplete": {"check_id": "info_incomplete", "code_valid": 1, "order_code": ORDER,
                        "missing": ["mong muốn"]},
    "missing_info": {"check_id": "missing_info", "code_valid": 0, "order_code": "", "missing": []},
}


def _handed(**facts) -> dict:
    """The W1-02 inputs SR-22.1's real hand-off step resolves for ``facts``."""
    out = _step5(reporter_name="baobtg", **facts)
    board = {"s03d_ticket_text": {"rows_derived": [out]}, "issue_key": "TADS-68893", "project_key": "TADS",
             "issue_type": "Support Request", "monitor": "90005", "run_id": "run_3158"}
    binding = _steps(WF)["s03e_handoff"]["params"]["handoff_inputs"]
    return {**resolve_handoff(binding, board), "_handoff_parent": "run_3158"}


@pytest.mark.parametrize("case", sorted(ASKS_BACK))
@pytest.mark.parametrize("override", [None, "2026-12-31"])
def test_asking_the_requester_back_writes_no_due_date(case, override):
    handed = _handed(**ASKS_BACK[case])
    assert handed["awaiting_requester"] is True
    got = w102({**handed, "duedate": override}, ticket_monitor="90005")["s02e"]
    assert got["due_write"] == "" and "duedate" not in got["fields"]
    assert "Hạn xử lý: chưa ghi" in got["card_plan_note"]


def test_a_complete_ticket_still_gets_its_due_date():
    handed = _handed(check_id="order_read", pl_row="PL1.1", team_row="rsa_offline")
    assert handed["awaiting_requester"] is False
    assert w102(handed, ticket_monitor="90005")["s02e"]["fields"]["duedate"] == "2026-12-03"


def test_a_finished_reply_without_pl_keeps_its_due_date():
    """SR-05.1 / SR-14.1 / SR-03.1: done, no PL, ``reply_only`` — not waiting for anyone."""
    got = w102({"issue_key": "TADS-1", "project_key": "TADS", "pl": "", "monitor": "90005", "reply_only": True,
                "reply_text": "Đã tạo shop.", "_handoff_parent": "run_done"}, ticket_monitor="90005")
    assert got["s02e"]["fields"]["duedate"] == "2026-12-03"


def test_a_changed_flag_replaces_the_pending_card():
    declared = {i["name"]: i for i in _wf()["definition"]["inputs"]}["awaiting_requester"]
    assert (declared["type"], declared["default"], declared["handoff_only"]) == ("boolean", False, True)
    assert "awaiting_requester" in _steps(WF)["s03e_handoff"]["params"]["business_keys"]
