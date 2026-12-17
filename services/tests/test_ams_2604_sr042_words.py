"""#2604 (spec ams-sr-04-2) — trace TADS-67883 / TADS-67895 (2026-11-30).

* W1-02: the W1-04 hand-off reads reply_result / reply_cause as optional (reply_text is enough)
  ⇒ the SR-04.2 refusal conclusion no longer fails UNRESOLVED_REFERENCE.
* W1-01: wider approve / refuse words; «chưa đồng ý» is a refusal, not an approval.
Offline: packs + derive_column; no DB."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2465_sr042 import _derive, _steps

W1 = "ams-w1-ticket-coordination.json"
CONF = [{"use_case": "SR-04.2", "username": "36588", "label": "x", "active": True}]
REPLY = "trường hợp này CSKH không đồng ý xóa TKGĐ, nhờ anh/chị nhận tin giúp em nha."
ASK = "Dear anh/chị [~71176], nhờ Trưởng bộ phận CSKH xác nhận bằng cách comment trực tiếp."


def _facts(body, user="36588") -> dict:
    return _derive(W1, "wf_ams_w1_01", "s08c_confirm_facts", {
        "reporter": "Reporter Mẫu", "reporter_name": "71176",
        "comments": [{"author": "Bot", "author_name": "39668", "created": None, "body": ASK},
                     {"author": "Người", "author_name": user, "created": None, "body": body}],
        "confirmer": "", "quote": body, "evidence_image": "", "images": None,
        "use_case": "SR-04.2", "confirmers": CONF,
        "refusals": [{"use_case": "SR-04.2", "reply": REPLY}]})


def test_the_reply_hand_off_of_w1_02_needs_only_reply_text():
    st = _steps(W1, "wf_ams_w1_02")
    for sid in ("s08_reply_handoff", "s08k_reply_handoff"):
        hi = st[sid]["params"]["handoff_inputs"]
        assert hi["result"] == "${reply_result?}" and hi["cause"] == "${reply_cause?}"
        assert hi["reply_body"] == "${s04e_comment_text.rows_derived.0.reply_body || reply_text?}"  # #3344: assignee tag filled


@pytest.mark.parametrize("body", ["ok", "Oke", "okie nha", "okay", "dong y", "xac nhan",
                                  "comfirm", "xoá đi", "xóa giúp em", "cf", "Đồng ý"])
def test_more_approval_words_are_read(body):
    got = _facts(body)
    assert got["listed_latest"] == "approve" and got["use_listed"] == 1, got["opinions"]
    assert got["listed_refused"] is False


@pytest.mark.parametrize("body", ["chưa đồng ý", "đừng xoá", "không được xóa", "thôi khỏi xoá",
                                  "không ok", "ko oke", "không comfirm", "từ chối"])
def test_more_refusal_words_are_read_before_approval(body):
    got = _facts(body)
    assert got["listed_refused"] is True and got["use_listed"] == 0, got["opinions"]
    assert got["ok_approval"] == 0


@pytest.mark.parametrize("body", ["để em hỏi lại", "okaido", "bookmark"])
def test_other_text_is_no_opinion(body):
    assert _facts(body)["listed_latest"] == ""
