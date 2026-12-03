"""#2576 (spec ams-sr-04-2) — trace TADS-67795 / TADS-67794 (2026-11-30).

* (4) W1-01 re-reads the comments right before the ask (a parallel run's ask is seen).
* (5) a listed confirmer's refusal (latest opinion wins) ⇒ no ask; W1-02 gets the conclusion
  (PL / Epic, 3. Testing, «Dear anh/chị [~reporter], <reply>»); an unlisted refusal is told once.
Offline: packs + derive_column; no DB."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2465_sr042 import _derive, _pack, _steps, _table

W1 = "ams-w1-ticket-coordination.json"
CONF = [{"use_case": "SR-04.2", "username": "36588", "label": "x", "active": True}]
REPLY = "trường hợp này CSKH không đồng ý xóa TKGĐ, nhờ anh/chị nhận tin giúp em nha."


def _facts(comments, quote="") -> dict:
    return _derive(W1, "wf_ams_w1_01", "s08c_confirm_facts", {
        "reporter": "Reporter Mẫu", "reporter_name": "71176", "comments": comments,
        "confirmer": "", "quote": quote, "evidence_image": "", "images": None,
        "use_case": "SR-04.2", "confirmers": CONF,
        "refusals": [{"use_case": "SR-04.2", "reply": REPLY}]})


def _c(user, body):
    return {"author": "Người " + user, "author_name": user, "created": None, "body": body}


ASK = "Dear anh/chị [~71176], nhờ Trưởng bộ phận CSKH xác nhận bằng cách comment trực tiếp."


@pytest.mark.parametrize("body", ["không comfirm", "ko đồng ý", "K cf nhé", "từ chối", "không xoá"])
def test_a_listed_refusal_concludes_without_asking(body):
    got = _facts([_c("39668", ASK), _c("36588", body)], quote=body)
    assert got["listed_refused"] is True
    assert got["ok_approval"] == 0
    assert got["refusal_text"] == "Dear anh/chị [~71176], " + REPLY


def test_the_latest_listed_opinion_wins():
    got = _facts([_c("36588", "không đồng ý"), _c("36588", "confirm")], quote="confirm")
    assert got["listed_refused"] is False and got["use_listed"] == 1
    got = _facts([_c("36588", "confirm"), _c("36588", "không confirm")])
    assert got["listed_refused"] is True and got["use_listed"] == 0


def test_an_unlisted_refusal_is_told_once_and_does_not_conclude():
    got = _facts([_c("39668", ASK), _c("110803", "không đồng ý")])
    assert got["listed_refused"] is False
    assert "ý kiến không đồng ý của [~110803] chưa được ghi nhận" in got["unlisted_note"]
    assert got["unlisted_users"] == []


def test_the_refusal_hands_w1_02_the_conclusion_and_the_ask_is_skipped():
    st = _steps(W1, "wf_ams_w1_01")
    r = st["s07r_refused_handoff"]
    hi = r["params"]["handoff_inputs"]
    assert hi["reply_only"] is True and hi["reply_to_testing"] is True
    assert "listed_refused" in r["guard"] and "listed_refused" in st["s05_jira_add_comment"]["guard"]
    assert {"pl", "epic", "monitor", "reply_text"} <= set(hi)
    w = next(w for w in _pack(W1)["workflows"] if w["id"] == "wf_ams_w1_02")
    declared = {i["name"] if isinstance(i, dict) else i for i in w["definition"]["inputs"]}
    assert set(hi) <= declared
    assert _table("ams_confirm_refusals")["rows"][0]["use_case"] == "SR-04.2"


def test_the_ask_dedupes_against_comments_re_read_just_before_it():
    st = _steps(W1, "wf_ams_w1_01")
    assert "s05r_reread_comments" in st["s05a_ask_text"]["depends_on"]
    assert st["s05a_ask_text"]["inputs"]["rows"][0]["comments"].startswith(
        "${s05r_reread_comments.comments")
