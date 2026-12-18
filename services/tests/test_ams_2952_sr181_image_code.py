"""#2952 (spec ams-sr-18-1, VADS-35318) — wf_ams_sr_18_1 2.8.0: the code on the reporter's image must be a code of the ticket.

The image gate ``s00g_image_gate`` reads the LC Vaccine / TCQG codes on the reporter's images (OCR text) with the SAME two patterns as the
ticket (``ams_required_fields``, via s00b) and compares them with the codes of the ticket. Image with a code of the ticket ⇒ as before;
image with codes but none of the ticket's ⇒ verdict ``image_mismatch`` (``s01b``) ⇒ ONE ``reply_only`` hand-off, no PL, no evidence image;
image whose code cannot be read ⇒ never a block. Red when reverted: the 2.7.0 workflow (no image gate, verdict ``matched`` on VADS-35318).
"""
from __future__ import annotations

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests.test_ams_2652_sr181_pack import LCV, T1, T2, _derive, _rules, _s01b, _s02d, _steps, _wf

OTHER_LCV, OTHER_T = "LP900000000000000009", "790000000000009"
LCV_PAT = next(r["pattern"] for r in _rules() if r["field"] == "lcv_code")
TCQG_PAT = next(r["pattern"] for r in _rules() if r["field"] == "tcqg_code")


def _gate(*texts: str, lcv=(LCV.lower(),), tcqg=(T1,), go=1, over=0) -> dict:
    return _derive("s00g_image_gate", {
        "go": go, "readable": len(texts), "over": over,
        "image_texts": [{"file": f"anh_{k}.png", "text": t} for k, t in enumerate(texts)], "fetch_failed": [],
        "lcv_list": list(lcv), "tcqg_list": list(tcqg), "lcv_pattern": LCV_PAT, "tcqg_pattern": TCQG_PAT})


@pytest.mark.parametrize("texts, state", [
    ((f"Hồ sơ khách {LCV} mã quốc gia {T1}",), "ok"),  # the image carries the codes of the ticket
    ((f"Hồ sơ khách {LCV}",), "ok"),  # one of the two is enough
    ((f"Mã TCQG {T1}",), "ok"),
    ((f"{LCV[:6]} {LCV[6:]}",), "ok"),  # OCR put a space inside the code: still the ticket's code
    ((f"Hồ sơ khách {OTHER_LCV} mã quốc gia {OTHER_T}",), "mismatch"),  # VADS-35318: another customer's codes
    ((f"Mã LCV {OTHER_LCV}",), "mismatch"),
    ((f"Mã TCQG {OTHER_T}",), "mismatch"),
    ((f"Khách {OTHER_LCV}", f"Hồ sơ {LCV}"), "ok"),  # several images: one image with a code of the ticket is enough
    ((f"Khách {OTHER_LCV}", f"Khách {OTHER_T}"), "mismatch"),
    ((f"Mã LCV: {LCV[:10]}",), "ok"),  # RSA shows the LC Vaccine code abbreviated: a prefix of the ticket's code is the same customer
    ((f"Mã LCV: {LCV[:2]}{LCV[-9:]}",), "ok"),  # ... and so is a tail kept after the prefix
    (("Mã LCV: LP5800111222",), "mismatch"),
    (("Mã LC Vaccine: LP0002",), "ok"),  # RSA shortens LP…0002 to LP + the last digits
    (("Mã LC Vaccine: LP0057",), "mismatch"),
    (("Mã LC Vaccine: LP0000",), "mismatch"),  # inside the ticket's code but not its tail: not the same customer
    # RSA reception screen (VADS-35318 shape): short LC Vaccine code + the full TCQG code
    (("Mã LC Vaccine: LP4831762 Mã TCQG: " + T1,), "ok"),
    (("Mã LC Vaccine: LP4831762 Mã TCQG: " + OTHER_T,), "mismatch"),
    (("Mã LC Vaccine: LP4831762",), "mismatch"),  # a short code that is inside no code of the ticket is another customer  # an abbreviated code of another customer still proves another customer
    (("", "ảnh mờ không có mã"), "missing"),  # #3005: an image without a readable code covers nothing ⇒ ask for the code
    ((), "missing"),
])
def test_the_image_codes_are_compared_with_the_codes_of_the_ticket(texts, state):
    assert _gate(*texts)["image_state"] == state


def test_several_pairs_on_the_ticket_the_image_has_one_of_them():
    # #2994: one image for one of the two codes is no longer enough — the other code is asked for (see test_ams_2994_sr181_image_per_code.py)
    got = _gate(f"Khách {OTHER_LCV}, {T2}", lcv=(LCV.lower(), OTHER_LCV.lower()), tcqg=(T1, T2))
    assert got["image_state"] == "missing" and got["missing_codes"] == [LCV]


def test_the_gate_names_the_other_codes_for_the_ams_note_and_the_unread_files():
    got = _gate(f"Khách {OTHER_LCV} {OTHER_LCV}, mã {OTHER_T}")
    assert got["other_codes"] == [OTHER_LCV, OTHER_T] and OTHER_LCV in got["image_check"]
    blurry = _gate("ảnh mờ")  # #3005: no longer «go on»: the code is asked for
    assert blurry["image_state"] == "missing" and blurry["missing_codes"] == [LCV] and "hỏi lại reporter" in blurry["image_check"]
    assert _gate("x", go=0)["image_state"] == "skipped" and _gate("x", over=1)["image_state"] == "skipped"


def test_a_pattern_missing_in_the_gate_row_reads_no_code_so_the_code_is_asked_for():
    got = _derive("s00g_image_gate", {
        "go": 1, "readable": 1, "over": 0, "image_texts": [{"file": "a.png", "text": f"khách {OTHER_LCV}"}], "fetch_failed": [],
        "lcv_list": [LCV.lower()], "tcqg_list": [T1], "lcv_pattern": "", "tcqg_pattern": ""})
    assert got["image_state"] == "missing"


def _s01b_with(img_state: str, **kw) -> dict:
    row = {"count": 1, "failed": 0, "issue_key": "VADS-1", "pre_stop": kw.pop("pre", ""),
           "items": [{"lcvId": LCV, "nationalVaccineCode": T1, "personId": "p-1"}], "pairs": [[LCV.lower(), T1]], "img_state": img_state}
    return _derive("s01b_customer_facts", {**row, **kw})


def test_s01b_image_mismatch_wins_over_the_rsa_answer_but_not_over_a_stop():
    assert _s01b_with("mismatch")["verdict"] == "image_mismatch"
    assert _s01b_with("mismatch", items=[{}])["verdict"] == "image_mismatch"  # whatever RSA says, the reporter is asked first
    assert _s01b_with("mismatch", pre="missing_info")["verdict"] == "missing_info"
    for state in ("ok", "skipped", ""):
        assert _s01b_with(state)["verdict"] == "matched", state
    assert _s01b()["verdict"] == "matched"  # no image state at all (gate skipped): as 2.7.0
    assert _s01b_with("mismatch")["evidence_job"] == []  # no evidence image for a verdict the lookup did not make


def test_image_mismatch_is_one_reply_only_hand_off_with_the_reporter_wording_and_no_project():
    assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": "image_mismatch"})] == ["image_mismatch"]
    out = _s02d("image_mismatch")
    assert out["reply_only"] is True and out["pl"] == "" and out["assignee_team"] == "" and out["epic"] == "" and out["ticket_note"] == ""
    assert out["evidence_files"] == [] and out["skip_narrative"] is False
    assert out["reply_text"] == ("Dear anh/chị [~sangpt19], nhờ anh/chị check lại hình ảnh đính kèm đang không khớp với mã khách trên ticket. "
                                 "Anh/chị vui lòng cập nhật lại mô tả / hình ảnh đính kèm cho chính xác ạ.")
    assert out["reply_result"] and out["reply_cause"] and out["reply_action"]
    assert "Dear anh/chị," in _s02d("image_mismatch", reporter_name="")["reply_text"]


def test_the_hand_off_runs_for_image_mismatch_and_the_detect_rule_exists():
    steps = _steps()
    guard = steps["s02e_handoff"]["guard"]
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": "image_mismatch"}]}}
    assert eval_guard_tristate(guard, state) is True
    assert [r for r in steps["s02a_detect"]["params"]["rules"] if r["id"] == "image_mismatch"]
    assert steps["s02c_evidence"]["guard"] == "s01b_customer_facts.rows_derived.0.verdict in ['matched', 'mismatch']"


def test_the_images_of_the_reporter_only_and_the_files_server_is_declared():
    cand = {d["as"]: d["expr"] for d in _steps()["s00c_image_candidates"]["params"]["derivations"]}
    assert "(check|evidence)-run_[0-9a-f]{16}[.]png" in cand["evidence_file_pattern"]  # AgentOS's own vac-customer-check-run_*.png is not read
    wf = _wf()
    assert wf["definition"]["mcp_server_strategies"]["jira-files"] == "skill_owner_secret"
    assert _steps()["s00d_jira_get_attachment"]["skill_ref"]["skill_id"] == "mcp_jira_files_jira_get_attachment"
    assert _steps()["s00e_image_ocr"]["skill_ref"]["skill_id"] == "document_text_extract"
