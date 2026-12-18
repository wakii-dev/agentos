"""#3172 — one comment when the W7 data-export mail agrees (spec ams-sr-data-export R-38, AD-58).

Lane ``final_assign_manual`` (rows SR-06.1 / 07.1 / 08.1 of ``ams_use_case_fields``): W1-02 still
writes every field and «1. Confirm» but never comments (``s06kmb`` skips); ``s08km`` hands W1-04
only ``issue_key`` + ``reply_body`` (the sentence already tagged ``[~assignee]``) + ``keep_status``;
W1-04 posts it verbatim. A rerun on a ticket that already carries the sentence hands nothing.
The non-manual conclusion lane (``s06kb`` / ``s08k``) is byte-for-byte the origin/ci one.

Offline: the pack's own expressions / guards (helpers of test_ams_w1_02_conclusion_approval).
Use cases are fixtures here, never in the pack. Red when reverted: each test.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from services.tests.test_ams_3047_w1_02_final_assign import ROWS, _agree
from services.tests.test_ams_w1_02_conclusion_approval import (
    _derive, _guard, _pack, _resolve, _steps)

ACC = "110199"
SUBJECT = "[Request - Data - Thuốc] Hỗ trợ xuất data đơn hàng tháng 11/2026"
COMMENT = (f"Dear anh/chị [~{ACC}], nhờ anh chị xử lý tick này giúp em\n"
           f"Em đính kèm tiêu đề mail đã được anh giamdocmau approve : {SUBJECT}")
HANDOFF, ADD_COMMENT = "s08km_reply_handoff", "s06kmb_jira_add_comment"

def _manual_vars(project: str, use_case: str, *, comments=None) -> dict:
    vars_ = _agree(project, use_case, final_assignee=ACC, final_assignee_inside=ACC)
    assert vars_["s00_run_inputs"]["rows_derived"][0]["final_assign_manual"] is True
    vars_["s02a_jira_get_issue"]["comments"] = comments or []
    step = _steps()["s05cr_final_assignee"]
    row = _resolve(step["inputs"]["rows"][0], {
        **vars_, "s05ca_assignee_account": {"name": ACC}, "s05cb_assignee_inside": {"name": ACC},
        "s05cz_actor": {"rows_derived": [{"override_fields": None, "override_comment": None,
                                          "posted_dup": False}]},
        "s02e_transform": {"rows_derived": [{"fields": {"assignee": {"name": "x"}}}]},
        "s04e_comment_text": {"rows_derived": [{"comment_body": COMMENT}]},
        "s02f_assignee_line": {"rows_derived": [{"assignee_written": ACC}]}})
    vars_["s05cr_final_assignee"] = {"rows_derived": [_derive(step, row)]}
    vars_["s05cz_actor"] = {"rows_derived": [{"posted_dup": False}]}
    vars_["reply_only"] = False
    return vars_

def _w104(inputs: dict) -> dict:
    w = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_04")
    step = next(s for s in w["definition"]["steps"] if s["id"] == "s01b_reply_check")
    return _derive(step, _resolve(step["inputs"]["rows"][0], inputs))

@pytest.mark.parametrize(("project", "use_case"), list(ROWS))
def test_w1_02_does_not_comment_on_the_manual_lane(project, use_case):
    vars_ = _manual_vars(project, use_case)
    assert _guard(_steps()[ADD_COMMENT]["guard"], vars_) is False
    assert _guard(_steps()["s06kmc_jira_update_issue"]["guard"], vars_) is True  # fields still

@pytest.mark.parametrize(("project", "use_case"), list(ROWS))
def test_the_handoff_carries_only_the_tagged_sentence(project, use_case):
    vars_ = _manual_vars(project, use_case)
    step = _steps()[HANDOFF]
    assert _guard(step["guard"], vars_) is True
    inputs = _resolve(step["params"]["handoff_inputs"], vars_)
    assert set(inputs) == {"issue_key", "reply_body", "keep_status"}
    assert inputs["reply_body"] == COMMENT and f"[~{ACC}]" in inputs["reply_body"]
    assert inputs["keep_status"] is True
    assert step["params"]["business_keys"] == ["reply_body"] and step["params"]["single_card"]

def test_w1_04_posts_the_sentence_verbatim_and_keeps_the_status():
    vars_ = _manual_vars("TADS", "SR-08.1")
    inputs = _resolve(_steps()[HANDOFF]["params"]["handoff_inputs"], vars_)
    out = _w104(inputs)
    assert (out["ready"], out["leaks"], out["missing"]) == (1, [], [])
    assert out["reply_text"] == COMMENT
    assert out["keep_status_run"] is True

def test_a_rerun_on_a_ticket_that_has_the_sentence_hands_nothing():
    posted = [{"body": COMMENT.replace("\n", " \n ")}]  # whitespace differs, same sentence
    vars_ = _manual_vars("FADS", "SR-06.1", comments=posted)
    assert vars_["s05cr_final_assignee"]["rows_derived"][0]["comment_dup"] is True
    assert _guard(_steps()[HANDOFF]["guard"], vars_) is False
    other = _manual_vars("FADS", "SR-06.1", comments=[{"body": "Anh check giúp em"}])
    assert _guard(_steps()[HANDOFF]["guard"], other) is True

def test_an_empty_sentence_hands_nothing():
    vars_ = _manual_vars("VADS", "SR-07.1")
    vars_["s05cr_final_assignee"]["rows_derived"][0]["comment"] = ""
    assert _guard(_steps()[HANDOFF]["guard"], vars_) is False

REAL = ("Dear anh/chị [~nv.mau01], nhờ anh chị xử lý tick này giúp em\nEm đính kèm tiêu đề mail đã "
        "được anh duyet.vien approve : [Request - Data - Thuốc] Hỗ trợ xuất data doanh thu tháng 11")

def test_w1_04_passes_the_real_sentence_through_its_leak_check():
    out = _w104({"issue_key": "TADS-1", "reply_body": REAL, "keep_status": True})
    assert (out["ready"], out["leaks"], out["missing"], out["stop_reason"]) == (1, [], [], "")
    assert out["reply_text"] == REAL

#: sha256 of json.dumps(step, sort_keys=True, ensure_ascii=False) on origin/ci 5fbeb4edc
CI_STEP_SHA256 = {
    "s06b_jira_add_comment": "16e970cf63ebed9cb873167e284bd54b6ff4090b87ae8c0ba555e593eb05fdae",
    "s08_reply_handoff": "10708142d768e70406d017f411ceffdcff37d5d75229e297ad95ddfbc153d5a5",  # #3344: reply_body = s04e reply_body (assignee tag)
    "s06kb_jira_add_comment": "ba4866f5a0edf27c9f462543923d6258d10c90307f4e0b8ebf59558e81f0d281",
    "s08k_reply_handoff": "89f7b4424b12bae20c754c6b6387a8739bff90c32801fc1b8a388c9d9edb2922"}  # #3344

@pytest.mark.parametrize("sid", sorted(CI_STEP_SHA256))
def test_other_lanes_are_unchanged(sid):
    raw = json.dumps(_steps()[sid], sort_keys=True, ensure_ascii=False).encode()
    assert hashlib.sha256(raw).hexdigest() == CI_STEP_SHA256[sid]
