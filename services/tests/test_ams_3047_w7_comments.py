"""#3047 (spec ams-sr-data-export R-26, R-27, AD-45, AD-46): W7 comment texts.

R-26 — the confirm asks (table ams_data_export_asks) read exactly as the owner wrote them.
R-27 — the mail result flow's r04_decide builds the refuse reply (W1-04 reply_body) and the agree
team comment (W1-02 team_comment) from the replier's account and the sent subject; a reply that
lacks any of them degrades to «Cần xử lý» (mail_reply_incomplete), never a broken sentence."""
from __future__ import annotations

import pytest

import json
from pathlib import Path

from services.tests.test_ams_2613_w7_flow import _derive, _steps, _table

_W1 = json.loads((Path(__file__).resolve().parents[1]
                  / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json").read_text("utf-8"))

def _w1_table(name: str) -> list[dict]:
    return next(t for t in _W1["tables"] if t["name"] == name)["rows"]

RESULT_WF = "wf_ams_sr_data_export_mail_result"
SUBJECT = "[AMS] Xin duyệt xuất dữ liệu chuỗi ICT — ticket FADS-9701"


def _decide(verdict: str, *, sender="Duyet.Vien@mock.example", subject=SUBJECT,
            body="Anh không đồng ý xuất dữ liệu này.") -> dict:
    # #3149 (AD-52): the quote is cut ONCE in r03_reply_rows (body_own); r04 reads body_own
    body = _derive(_steps(RESULT_WF)["r03_reply_rows"],
                   {"items": [{"document": {"text": body}}], "report": []})["body_own"]
    step = _steps(RESULT_WF)["r04_decide"]
    row = {"status": "replied", "issue_key": "FADS-9701", "summary": "Xuất data",
           "ticket_error": "", "reporter_name": "NV-MOCK-2603", "monitor_name": "giamsatmau",
           "chains": _table("ams_data_export_chains"), "verdicts": [{"verdict": verdict}],
           "received_at": "2026-12-02T03:00:00+00:00", "sent_at": "2026-12-01T02:00:00+00:00",
           "read_failed": 0, "reply_sender": sender, "subject": subject, "reply_body": body,
           # #3045: the use case comes from the workflow that sent the mail
           "request_id": "handoff:wf_ams_sr_06_1.fptshop:ib_mail_send:FADS-9701",
           "routes": _w1_table("ams_use_case_routes"), "replies": _w1_table("ams_reject_replies"),
           # #3149: r04 inputs — no model item (regex decided), the table for the quote check
           "model_items": [], "words": _table("ams_data_export_words")}
    return _derive(step, row)


def test_confirm_asks_are_the_owner_sentences():
    rows = {r["key"]: r["sentence"] for r in _table("ams_data_export_asks")}
    assert rows["confirm_bod"] == ("Nhờ anh/chị {mention} cung cấp thêm confirm của BOD vì yêu cầu "
                                   "xuất data này có dữ liệu cá nhân của khách hàng")
    assert rows["confirm_tbp"] == ("Nhờ anh/chị {mention} cung cấp thêm confirm của Trưởng bộ phận "
                                   "cho yêu cầu này")


def test_refuse_reply_body_is_exact():
    out = _decide("refuse")
    assert out["outcome"] == "refuse" and out["to_account"] == "duyet.vien"
    assert out["refuse_body"] == (
        "Dear anh/chị [~NV-MOCK-2603], anh duyet.vien không đồng ý cho yêu cầu xuất dữ liệu của "
        "ticket này. Nhờ anh/chị kiểm tra lại thông tin.\nLý do: Anh không đồng ý xuất dữ liệu này.")


def test_agree_team_comment_is_exact_and_skips_the_narrative():
    out = _decide("agree")
    assert out["outcome"] == "agree"
    assert out["team_comment"] == (
        "Dear anh/chị {assignee}, nhờ anh chị xử lý tick này giúp em\nEm đính kèm tiêu đề mail đã "
        "được anh duyet.vien approve : " + SUBJECT)
    hand = _steps(RESULT_WF)["r05_w102"]["params"]["handoff_inputs"]
    assert hand["team_comment"] == "${r04_decide.rows_derived.0.team_comment}"
    assert hand["skip_narrative"] is True


@pytest.mark.parametrize("quote", [
    "From: AMS <ams@mock.example>\nSent: Monday\nSubject: xin duyệt",
    "Từ: AMS\nGửi: thứ Hai",
    "-----Original Message-----\nFrom: AMS",
    "On Mon, Dec 1, 2026 at 9:00 AM AMS <ams@mock.example> wrote:\n> xin duyệt",
    "> Nhờ anh duyệt giúp em\n> cảm ơn",
])
def test_the_quoted_previous_mail_is_cut_from_the_reason(quote):
    out = _decide("refuse", body="  Không đồng ý, thiếu confirm BOD.  \r\n\r\n" + quote)
    assert out["reason"] == "Không đồng ý, thiếu confirm BOD."
    assert out["refuse_body"].endswith("\nLý do: Không đồng ý, thiếu confirm BOD.")


def test_the_reason_is_capped_at_1000_chars():
    out = _decide("refuse", body="x" * 3000)
    assert out["reason"] == "x" * 1000


@pytest.mark.parametrize(("verdict", "overrides"), [
    ("refuse", {"sender": ""}),
    ("refuse", {"sender": "not-an-address"}),
    ("refuse", {"body": "\n\nFrom: AMS\nchỉ có phần trích"}),
    ("agree", {"sender": ""}),
    ("agree", {"subject": "   "}),
])
def test_missing_sender_reason_or_subject_degrades_to_review(verdict, overrides):
    out = _decide(verdict, **overrides)
    assert out["outcome"] == "reply-incomplete"
    assert out["to_w102"] == 0 and out["to_w104"] == 0
    cases = _steps(RESULT_WF)["r07_needs_review"]["degrade_when_skipped"]["cases"]
    assert any(c["review"] == "mail_reply_incomplete"
               and "'reply-incomplete'" in c["when"] for c in cases)


def test_result_flow_declares_the_new_mail_inputs():
    from services.tests.test_ams_2613_w7_flow import _wf

    names = {i["name"]: i for i in _wf(RESULT_WF)["definition"]["inputs"]}
    assert names["reply_sender"]["required"] is False and names["subject"]["required"] is False
