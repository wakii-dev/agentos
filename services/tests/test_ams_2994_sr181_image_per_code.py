"""#2994 (spec ams-sr-18-1 R-16, test VADS-35350) — wf_ams_sr_18_1 2.9.0, 2.10.0 (#3005): EVERY LC Vaccine code of the ticket needs an image of the reporter.
Before (2.8.0) one image with one code of the ticket was enough, so a ticket with two pairs of codes and the image of ONE code still went
to the project. Now the gate ``s00g_image_gate`` merges the codes read on all the reporter's images and checks each LC Vaccine code of
the ticket: a code counts as covered when an image carries it (same abbreviation rules as 2.8.0) or the TCQG code paired with it.
All covered ⇒ ``ok`` (as before); some missing ⇒ ``missing`` ⇒ verdict ``image_missing`` ⇒ ONE ``reply_only`` hand-off naming the missing
codes; codes on the images but none of the ticket's ⇒ ``mismatch`` (unchanged).
2.10.0 (#3005, VADS-35357 / VADS-35358): OCR is fixed, so an image that gives no code (blurry, not an RSA screen) no longer excuses the run: the
code is asked for (``missing``, also when NO image carries a code). A SYSTEM failure (Jira download / OCR error, HEIC, > 3 MB) is not the
requester's fault: ``failed`` ⇒ verdict ``image_unread`` ⇒ no hand-off, degraded for the AMS, nobody is asked.
Red when reverted: the 2.8.0 workflow answers ``ok`` / ``matched`` to the one-image case.
"""
from __future__ import annotations
import pytest
from services.runtime.specs.guard import eval_guard_tristate
from services.tests.test_ams_2652_sr181_pack import LCV, T1, T2, _derive, _rules, _s02d, _steps
from services.tests.test_ams_2952_sr181_image_code import LCV_PAT, TCQG_PAT, OTHER_LCV, OTHER_T, _s01b_with

# the ticket: two pairs of codes (LCV1 ↔ T1, LCV2 ↔ T2); LCV1 / LCV2 end in different digits (…0002 / …0009)
LCV2 = OTHER_LCV  # LP900000000000000009
PAIRS = [[LCV.lower(), T1], [LCV2.lower(), OTHER_T]]
THIRD_LCV, STRANGER = "LP900000000000000005", "LP800000000000000001"


def _gate(*texts: str, lcv=(LCV.lower(), LCV2.lower()), tcqg=(T1, OTHER_T), pairs=PAIRS, image_count=None, readable=None, fetch_failed=()) -> dict:
    return _derive("s00g_image_gate", {
        "go": 1, "readable": len(texts) if readable is None else readable, "over": 0, "pairs": pairs,
        "image_count": len(texts) if image_count is None else image_count,
        "image_texts": [{"file": f"anh_{k}.png", "text": t} for k, t in enumerate(texts)], "fetch_failed": list(fetch_failed),
        "lcv_list": list(lcv), "tcqg_list": list(tcqg), "lcv_pattern": LCV_PAT, "tcqg_pattern": TCQG_PAT})


@pytest.mark.parametrize("texts, state, missing", [
    ((f"Hồ sơ {LCV} {LCV2}",), "ok", []),  # one image with both codes
    ((f"Hồ sơ {LCV}", f"Hồ sơ {LCV2}"), "ok", []),  # two images, one code each
    ((f"Hồ sơ {LCV}",), "missing", [LCV2]),  # VADS-35350: the image of ONE code only ⇒ ask for the other
    ((f"Hồ sơ {LCV2}",), "missing", [LCV]),
    ((f"Hồ sơ {LCV}", f"Khách {STRANGER}"), "missing", [LCV2]),  # another customer's image does not cover the missing code
    ((f"Hồ sơ {LCV} {LCV}",), "missing", [LCV2]),  # the same code twice is still one code
    ((f"Khách {STRANGER}",), "mismatch", []),  # codes on the image, none of the ticket's ⇒ unchanged image_mismatch
    (("", "ảnh mờ không có mã"), "missing", [LCV, LCV2]),  # #3005: nothing readable on the image ⇒ ask for every code
    ((), "missing", [LCV, LCV2]),
    ((f"Mã TCQG {T1}", f"Mã LCV {LCV2}"), "ok", []),  # the TCQG paired with LCV1 covers LCV1
    ((f"Mã TCQG {OTHER_T}",), "missing", [LCV]),  # the TCQG of LCV2 covers LCV2 only
    ((f"Mã LC Vaccine: LP{LCV[-4:]}", f"Mã LC Vaccine: LP{LCV2[-4:]}"), "ok", []),  # RSA abbreviates to LP + last digits: each tail is one code
    ((f"Mã LC Vaccine: LP{LCV[-4:]}",), "missing", [LCV2]),
    ((f"Mã LCV: {LCV[:2]}{LCV[-9:]} {LCV2[:10]}",), "ok", []),  # prefix / tail kept after the prefix (2.8.0 rules) cover per code
    ((f"{LCV[:6]} {LCV[6:]}", f"{LCV2[:6]} {LCV2[6:]}"), "ok", []),  # OCR put a space inside each code
])
def test_every_lcv_code_of_the_ticket_needs_an_image(texts, state, missing):
    got = _gate(*texts)
    assert got["image_state"] == state
    if state in ("ok", "missing"):
        assert got["missing_codes"] == missing


def test_one_code_on_the_ticket_is_unchanged():
    one = {"lcv": (LCV.lower(),), "tcqg": (T1,), "pairs": [[LCV.lower(), T1]]}
    for texts, state in (((f"Hồ sơ {LCV}",), "ok"), ((f"Mã TCQG {T1}",), "ok"), ((f"Khách {STRANGER}",), "mismatch"), (("mờ",), "missing")):
        assert _gate(*texts, **one)["image_state"] == state, texts
    # a ticket whose pairing is unknown (no pair found) with ONE LC Vaccine code: its TCQG still counts for it
    assert _gate(f"Mã TCQG {T1}", lcv=(LCV.lower(),), tcqg=(T1,), pairs=[[LCV.lower(), ""]])["image_state"] == "ok"


def test_three_codes_name_every_missing_one_in_ticket_order():
    got = _gate(f"Hồ sơ {LCV}", lcv=(LCV.lower(), LCV2.lower(), THIRD_LCV.lower()), tcqg=(T1, OTHER_T),
                pairs=[[LCV.lower(), T1], [LCV2.lower(), OTHER_T], [THIRD_LCV.lower(), ""]])
    assert got["image_state"] == "missing" and got["missing_codes"] == [LCV2, THIRD_LCV]
    assert LCV2 in got["image_check"] and THIRD_LCV in got["image_check"] and "hỏi lại reporter" in got["image_check"]


def test_an_image_without_a_readable_code_covers_nothing_and_the_code_is_asked_for():  # #3005: the «go on» rule is gone
    got = _gate(f"Hồ sơ {LCV}", "ảnh mờ")  # a second image that gave no code (blurry, not an RSA screen)
    assert got["image_state"] == "missing" and got["missing_codes"] == [LCV2]
    assert "hỏi lại reporter" in got["image_check"] and LCV2 in got["image_check"] and "AMS xem lại" not in got["image_check"]
    assert _gate("ảnh mờ")["missing_codes"] == [LCV, LCV2]  # no image carries any code ⇒ every code is asked for
@pytest.mark.parametrize("kw", [
    {"image_count": 2},  # a second image the gate could not read (HEIC, > 3 MB)
    {"fetch_failed": [{"file": "anh_1.png", "why": "không tải / đọc được ảnh (lỗi hệ thống, không phải lỗi ảnh của reporter)"}]},  # Jira / OCR error
])
def test_a_system_failure_never_asks_the_requester_it_goes_to_the_ams(kw):  # #3005
    got = _gate(f"Hồ sơ {LCV}", **kw)  # LCV2 may be on the image the system could not read
    assert got["image_state"] == "failed" and got["missing_codes"] == [LCV2]
    assert "lỗi hệ thống" in got["image_check"] and "không hỏi lại reporter" in got["image_check"]
    assert _gate("ảnh mờ", **kw)["image_state"] == "failed"  # nothing readable at all and the system failed: not the requester's fault
    assert _gate(f"Hồ sơ {LCV} {LCV2}", **kw)["image_state"] == "ok"  # every code seen: a failed extra image changes nothing
    assert _gate(f"Khách {STRANGER}", **kw)["image_state"] == "mismatch"  # the codes read belong to another customer: unchanged
def test_a_reply_from_the_reporter_checks_everything_again():
    first = _gate(f"Hồ sơ {LCV}")
    assert first["image_state"] == "missing"
    second = _gate(f"Hồ sơ {LCV}", f"Hồ sơ {LCV2}")  # the reporter attached the second image; the gate re-reads all images
    assert second["image_state"] == "ok" and second["missing_codes"] == []


def test_the_gate_skips_when_the_ticket_is_not_ready_or_has_too_many_images():
    row = {"go": 0, "readable": 1, "over": 0, "pairs": PAIRS, "image_count": 1, "image_texts": [{"file": "a.png", "text": LCV}],
           "fetch_failed": [], "lcv_list": [LCV.lower(), LCV2.lower()], "tcqg_list": [T1], "lcv_pattern": LCV_PAT, "tcqg_pattern": TCQG_PAT}
    assert _derive("s00g_image_gate", row)["image_state"] == "skipped"
    assert _derive("s00g_image_gate", {**row, "go": 1, "over": 1})["image_state"] == "skipped"


def test_a_gate_row_without_pairs_and_image_count_still_runs_as_before():
    row = {"go": 1, "readable": 1, "over": 0, "image_texts": [{"file": "a.png", "text": f"Hồ sơ {LCV}"}], "fetch_failed": [],
           "lcv_list": [LCV.lower()], "tcqg_list": [T1], "lcv_pattern": LCV_PAT, "tcqg_pattern": TCQG_PAT}
    assert _derive("s00g_image_gate", row)["image_state"] == "ok"


def test_s01b_image_missing_wins_over_the_rsa_answer_but_not_over_a_stop_or_a_mismatch():
    assert _s01b_with("missing")["verdict"] == "image_missing"
    assert _s01b_with("missing", items=[{}])["verdict"] == "image_missing"  # whatever RSA says, the reporter is asked first
    assert _s01b_with("missing", pre="missing_info")["verdict"] == "missing_info"
    assert _s01b_with("mismatch")["verdict"] == "image_mismatch"
    assert _s01b_with("missing")["evidence_job"] == []  # no evidence image for a verdict the lookup did not make
    assert _s01b_with("failed")["verdict"] == "image_unread"  # #3005: a system failure on the images, nobody is asked
    assert _s01b_with("failed", items=[{}])["verdict"] == "image_unread"
    assert _s01b_with("failed", pre="missing_info")["verdict"] == "missing_info"
    assert _s01b_with("failed")["evidence_job"] == []
    for state in ("ok", "skipped", ""):
        assert _s01b_with(state)["verdict"] == "matched", state


def test_image_missing_is_one_reply_only_hand_off_that_names_the_missing_codes():
    assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": "image_missing"})] == ["image_missing"]
    out = _s02d("image_missing", missing_codes=[LCV, LCV2])
    assert out["reply_only"] is True and out["pl"] == "" and out["assignee_team"] == "" and out["epic"] == "" and out["ticket_note"] == ""
    assert out["evidence_files"] == [] and out["skip_narrative"] is False
    assert out["reply_text"] == (f"Dear anh/chị [~sangpt19], nhờ anh/chị cung cấp thêm hình ảnh mã khách trên RSA của {LCV}, {LCV2} "
                                 "cho yêu cầu này trước khi thực hiện trên hệ thống ạ.")
    assert LCV in out["reply_result"] and out["reply_cause"] and out["reply_action"]
    one = _s02d("image_missing", missing_codes=[LCV2], reporter_name="")
    assert one["reply_text"].startswith("Dear anh/chị, nhờ anh/chị cung cấp thêm hình ảnh") and LCV2 in one["reply_text"] and LCV not in one["reply_text"]


def test_the_hand_off_runs_for_image_missing_and_nothing_else_changed():
    steps = _steps()
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": "image_missing"}]}}
    assert eval_guard_tristate(steps["s02e_handoff"]["guard"], state) is True
    assert [r for r in steps["s02a_detect"]["params"]["rules"] if r["id"] == "image_missing"]
    assert steps["s02c_evidence"]["guard"] == "s01b_customer_facts.rows_derived.0.verdict in ['matched', 'mismatch']"  # no evidence image
def test_image_unread_is_a_degraded_stop_for_the_ams_and_never_a_hand_off():  # #3005
    steps = _steps()
    assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": "image_unread"})] == ["image_unread"]
    out = _s02d("image_unread")
    assert out["stop_reason"] and "ảnh" in out["stop_reason"] and "Không hỏi lại reporter" in out["stop_reason"]
    assert (out["reply_result"], out["reply_cause"], out["reply_text"], out["pl"]) == ("", "", "", "")
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": "image_unread"}]}}
    assert eval_guard_tristate(steps["s02e_handoff"]["guard"], state) is False  # no hand-off, so no comment either
    cases = {c["review"]: c for c in steps["s02e_handoff"]["degrade_when_skipped"]["cases"]}
    assert cases["image_unread"]["when"] == "s02d_ticket_text.rows_derived.0.verdict == 'image_unread'"

def test_an_image_the_ocr_failed_on_or_skipped_is_a_system_failure_but_a_blank_one_is_not():  # #3005
    img = [{"filename": "a.png"}, {"filename": "b.png"}, {"filename": "c.png"}]
    ok, ocr = {"index": 0, "status": "succeeded"}, [{"document": {"text": "x"}}, None, None]
    row = {"images": img, "ocr": ocr, "fetch": [{"index": k, "status": "succeeded"} for k in range(3)],
           "ocr_report": [ok, {"index": 1, "status": "skipped"}, {"index": 2, "status": "failed", "error": "read_ref: [image_no_text] không đọc được chữ nào"}]}
    assert [x["file"] for x in _derive("s00f_image_text", row)["fetch_failed"]] == ["b.png"]  # skipped = not read; image_no_text = read, blank
    row["ocr_report"][2] = {"index": 2, "status": "failed", "error": "OCR timeout"}
    assert [x["file"] for x in _derive("s00f_image_text", row)["fetch_failed"]] == ["b.png", "c.png"]
