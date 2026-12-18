"""#2486 (spec ams-sr-04-2) — SR-04.2 after the CI test of TADS-67589 / TADS-67642.

* routing: the real titles («Xóa TKGĐ», «Hủy tài khoản gia đình») reach SR-04.2, not SR-04.1
  (ams_use_case_keywords 1.17.0).
* confirm gate (W1-01 1.65.0): a comment of ANY listed username counts, whatever sentence the
  extractor picked; a confirmation read from an IMAGE is trusted (no list); an unlisted comment
  still fails.
* wf_ams_sr_04_2 2.1.0: the ticket is read through jira-requester-read (the «jira» owner binding
  never existed ⇒ auth); an unread ticket is read_failed for the Monitor, never «ticket thiếu SĐT /
  Monitor» to the requester; the comment opens with a tag, not «Dear anh/chị».
Offline: packs + derive_column + the route library definition; no DB."""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2411_2413_w1_label_assignee_classify import _classify
from services.tests.test_ams_2465_sr042 import W5, WF, _derive, _steps, _table

W1_01 = "wf_ams_w1_01"
UC = "SR-04.2"


# ── routing ──────────────────────────────────────────────────────────────
TITLES = [
    ("tads_67642", "[AI TEST] [FLC-CSKH] V/V Calllog 5044527 Xóa TKGĐ - KH Mẫu - SĐT 0100000421 "),
    ("tkgd_no_d", "Xoa TKGD - SĐT 0100000421 "),
    ("huy_o_u_accent", "Hủy tài khoản gia đình theo yêu cầu khách - SĐT 0100000421 "),
    ("xoa_a_accent", "Xoá tài khoản gia đình - SĐT 0100000421 "),
]


@pytest.mark.parametrize(("case", "text"), TITLES, ids=[t[0] for t in TITLES])
def test_real_titles_route_to_sr_04_2(case, text):
    got = _classify(text, key="TADS-1")
    assert got["use_case"] == UC, (case, got["scores"])
    assert got["kw_hits"] == [UC], (case, got["scores"])


def test_sr_04_1_words_still_route_to_sr_04_1():
    got = _classify("Ẩn lịch sử mua hàng của khách - SĐT 0100000421 ", key="TADS-2")
    assert got["use_case"] == "SR-04.1", got["scores"]


# ── W1-01 confirm gate ───────────────────────────────────────────────────
LISTED = [{"use_case": UC, "username": "36588", "label": "36588 - vai trò", "active": True}]


def _c(author: str, user: str, body: str) -> dict:
    return {"author": author, "author_name": user, "created": None, "body": body}


def _gate(comments, *, confirmer="", quote="", image="", images=None) -> dict:
    facts = _derive("ams-w1-ticket-coordination.json", W1_01, "s08c_confirm_facts", {
        "reporter": "Reporter Mẫu", "reporter_name": "31184", "comments": comments,
        "confirmer": confirmer, "quote": quote, "evidence_image": image, "images": images,
        "use_case": UC, "confirmers": LISTED})
    k = _steps("ams-w1-ticket-coordination.json", W1_01)["s08k_confirm_gate"]["inputs"]["rows"][0]
    row = {"needs_confirmation": 1, "status": "0. OPEN", "open_cfg": []}
    for name, ref in k.items():
        if ref.startswith("${s08c_confirm_facts.rows_derived.0."):
            row[name] = facts[ref.split(".")[-1].split(" ")[0].rstrip("}")]
    gate = _derive("ams-w1-ticket-coordination.json", W1_01, "s08k_confirm_gate", row)
    return {**facts, **gate}


def test_a_listed_comment_counts_even_when_the_extractor_picked_another_one():
    comments = [_c("Người Khác", "99999", "cf"), _c("Trưởng CSKH Mẫu", "36588", "confirm")]
    got = _gate(comments, confirmer="Người Khác", quote="cf")
    assert (got["use_listed"], got["confirmation_approved"]) == (1, "ok")
    assert got["confirmer_use"] == "Trưởng CSKH Mẫu"


def test_an_unlisted_comment_alone_does_not_count():
    got = _gate([_c("Người Khác", "99999", "cf")], confirmer="Người Khác", quote="cf")
    assert (got["use_listed"], got["confirmation_approved"]) == (0, "")


def test_the_reporter_cannot_confirm_even_if_listed():
    got = _gate([_c("Reporter Mẫu", "36588", "cf")], confirmer="Reporter Mẫu", quote="cf")
    assert got["confirmation_approved"] == ""


def test_a_confirmation_read_from_an_image_is_trusted_without_the_list():
    img = [{"file": "mail.png", "text": "Anh Mẫu: đồng ý xoá tài khoản gia đình"}]
    got = _gate([], confirmer="Anh Mẫu", quote="đồng ý xoá tài khoản gia đình",
                image="mail.png", images=img)
    assert (got["image_confirm"], got["confirmation_approved"]) == (1, "ok")


# ── wf_ams_sr_04_2 2.1.0 ─────────────────────────────────────────────────
def test_the_ticket_is_read_with_the_runner_pat_like_the_other_flows():
    steps = _steps(W5, WF)
    assert steps["s00a_jira_get_issue"]["skill_ref"] == {
        "skill_id": "mcp_jira_requester_read_jira_get_issue", "version": "1.1.0"}
    pack = json.loads((__import__("pathlib").Path(__file__).resolve().parents[1] / "runtime"
                       / "workforce_seed" / "packs" / W5).read_text("utf-8"))
    keys = [m["server_key"] for m in pack["mcp_servers"]]
    assert "jira-requester-read" in keys
    # #2746 (7a46b6d50): W5 now also declares «jira» for SR-01.2's monitor lookup
    # (jira_get_user_access, runner_pat); SR-04.2 itself still uses no «jira» skill
    assert not [sid for sid, s in steps.items()
                if (s.get("skill_ref") or {}).get("skill_id", "").startswith("mcp_jira_jira_")]


def _state(**over) -> str:
    row = {"ticket_unread": 0, "phone_ok": 1, "has_monitor": 1, "customer_id": "C1",
           "find_status": "", "family_id": "F1", "family_name": "", "status": "ACTIVE",
           "member_count": 2, "family_read_status": "", **over}
    return _derive(W5, WF, "s01c_family_state", row)["state"]


def test_an_unread_ticket_is_read_failed_not_missing_info():
    assert _state(ticket_unread=1, phone_ok=0, has_monitor=0) == "read_failed"
    assert _state(phone_ok=0) == "missing_info"
    assert _state() == "active"


def _text(**over) -> dict:
    row = {"issue_key": "TADS-1", "outcome": "done", "family_line": "", "note_text": "TADS-1: x",
           "phone_ok": 1, "has_monitor": 1, "ticket_unread": 0, "who": "[~31184]",
           "monitor_name": "70480", "evidence_ref": None, "evidence_filename": "f.png", **over}
    return _derive(W5, WF, "s06_ticket_text", row)


def test_an_unread_ticket_goes_to_the_monitor_and_never_asks_the_requester():
    got = _text(outcome="read_failed", ticket_unread=1, phone_ok=0, has_monitor=0, who="")
    assert (got["reply_to"], got["to_w102"]) == ("monitor", 0)
    assert "SĐT" not in got["reply_cause"] and "số điện thoại" not in got["reply_cause"]
    assert "Jira" in got["reply_cause"] and "Jira" in got["reply_result"]
    assert got["reply_greeting"] == "[~70480]"


def test_the_comment_tags_the_requester_instead_of_dear():
    got = _text()
    assert got["reply_greeting"] == "[~31184]"
    # #2497: the sentence itself now opens «Dear anh/chị [~reporter], …» (B's wording)
    assert _text()["reply_text"].startswith("Dear anh/chị [~31184], ")
