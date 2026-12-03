"""#2695 (spec ams-sr-04-2 R-9 / R-10 / AD-9, B 2026-12-03; replaces the #2653 title/description rule):
the customer phone by source, and the B4 sentence.

* the newest comment on the ticket that has a 10-digit phone wins, AgentOS's own comments left out;
* else the description's phone, else the title's, else the phone handed in (W1-01's own read, chat);
* the first source with a number wins: no cross-check between sources, no asking back because
  they differ (no ``phone_issue``);
* AgentOS comments are dropped by the shared #2403 path (ledger reader + ``_excluded_indexes``),
  never by wording or by an account name;
* B4 asks to update the phone «trên ticket» (not «trên mô tả ticket»).
Offline: packs + derive_column; no DB."""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2465_sr042 import W5, WF, _derive, _pack, _steps

BASE = {"issue_key": "TADS-1", "phone_input": "", "summary": "Xóa TKGĐ", "description": "",
        "monitor_email": "m@mock.example", "monitor_name": "Người Mẫu", "monitor": "nguoimau1",
        "reporter_name": "71176", "ticket_error": ""}
A, B, C = "0100000424", "0100000425", "0100000421"
T1, T2 = "2026-11-22T09:00:00.000+0700", "2026-11-22T10:00:00.000+0700"
NEW = f"Số điện thoại đúng là {C}"


def _facts(**over):
    return _derive(W5, WF, "s00b_ticket_facts", dict(BASE, **over))


def _c(body, created=T1):
    return {"author": "Người Mẫu", "author_name": "71176", "created": created, "body": body}


@pytest.mark.parametrize(("case", "over", "phone", "source"), [
    ("the newest comment's phone beats description and title",
     {"summary": f"Xóa TKGĐ {A}", "description": f"SĐT khách {B}", "comments": [_c(NEW)]}, C, "comment"),
    ("a comment with no phone ⇒ the description",
     {"summary": f"Xóa TKGĐ {A}", "description": f"SĐT khách {B}",
      "comments": [_c("Nhờ xử lý giúp em")]}, B, "description"),
    ("only on the title ⇒ the title", {"summary": f"Xóa TKGĐ - SĐT {A}", "description": "Nhờ huỷ giúp"},
     A, "title"),
    ("title ≠ description ⇒ the description, no question back",
     {"summary": f"Xóa TKGĐ - SĐT {A}", "description": f"Khách {B}"}, B, "description"),
    ("title = description ⇒ that phone",
     {"summary": f"Xóa TKGĐ {A}", "description": f"SĐT khách {A}"}, A, "description"),
    ("an AgentOS comment (index 0 excluded) with the old phone is ignored",
     {"description": f"SĐT khách {B}", "comments": [_c(f"Số cũ {A}")], "excluded_indexes": "0"},
     B, "description"),
    ("no source has a phone ⇒ the phone handed in, spaces dropped",
     {"summary": "Xóa TKGĐ", "description": "không có số", "phone_input": "0100 000 421"}, C, "input"),
    ("the ticket text beats the phone handed in",
     {"summary": "Xóa TKGĐ", "description": f"SĐT khách {B}", "phone_input": A}, B, "description"),
    ("the title beats the phone handed in", {"summary": f"Xóa TKGĐ {A}", "phone_input": C}, A, "title"),
    ("the newest comment wins, whatever its position in the list",
     {"comments": [_c(f"mới {B}", T2), _c(f"cũ {A}", T1)]}, B, "comment"),
    ("the newest comment is an AgentOS one ⇒ the next newest",
     {"comments": [_c(f"cũ {A}", T1), _c(f"AgentOS {B}", T2)], "excluded_indexes": "1"}, A, "comment"),
    ("a newer comment with no phone does not hide an older one with a phone",
     {"comments": [_c(f"SĐT {A}", T1), _c("Cảm ơn em", T2)]}, A, "comment"),
    ("the first phone of the winning comment",
     {"comments": [_c(f"{A} hoặc {B}")]}, A, "comment"),
    ("11 digits is not a phone ⇒ the next source",
     {"description": f"SĐT {B}", "comments": [_c("01000004241")]}, B, "description"),
    ("an excluded index is matched whole (index 10 does not exclude comment 1)",
     {"comments": [_c(f"SĐT {A}", T1), _c(f"SĐT {B}", T2)], "excluded_indexes": "10"}, B, "comment"),
    ("nothing anywhere ⇒ no phone", {"summary": "Xóa TKGĐ", "description": "KH cần xoá"}, "", ""),
])
def test_the_phone_by_source(case, over, phone, source):
    got = _facts(**over)
    assert got["phone"] == phone and got["phone_source"] == source, case
    assert got["phone_ok"] == (1 if phone else 0)
    assert (len(got["lookup"]) == 1) == bool(phone)
    assert "phone_issue" not in got


def test_an_agentos_comment_is_dropped_by_the_ledger_not_by_its_wording():
    """The real #2403 filter (twin step of the workflow) feeds ``excluded_indexes``: the newest
    comment is AgentOS's own (its created = a ledger row) and carries the old phone."""
    from services.tests._ams_required_check import required_check

    agentos = "2026-11-22T11:18:38.713+0700"
    comments = [_c(f"Số đúng là {B}", T1), _c(f"Số cũ {A}", agentos)]
    steps = _steps(W5, WF)
    twin = steps["s00d_comment_history"]["inputs"]["rows"][0]
    row = {**{k: v for k, v in twin.items() if k not in ("agent_comment_times", "comments")},
           "comments": comments, "agent_comment_times": [{"created": "2026-11-22T04:18:38.713000Z"}]}
    excluded = required_check([row])[0]["_excluded_indexes"]
    assert "1" in str(excluded).split("\n") and "0" not in str(excluded).split("\n")
    assert _facts(comments=comments, excluded_indexes=excluded)["phone"] == B
    assert _facts(comments=comments)["phone"] == A  # red when the ledger filter is not applied


def test_the_workflow_reads_the_ledger_the_same_way_as_w1():
    """AD-9: reader ticket_agent_comments + the shared required-check as a history twin
    (#2403 contract: test_ams_2403_agent_comments), consumed only through ``_excluded_indexes``."""
    steps = _steps(W5, WF)
    reader, twin, facts = (steps[s] for s in ("s00c_agent_comments", "s00d_comment_history",
                                              "s00b_ticket_facts"))
    assert reader["skill_ref"] == {"skill_id": "ticket_agent_comments", "version": "1.0.0"}
    assert reader["inputs"] == {"issue_key": "${issue_key}"}
    assert reader["depends_on"] == ["s00a_jira_get_issue"]
    assert twin["skill_ref"]["skill_id"] == "ams_ticket_required_check"
    row = twin["inputs"]["rows"][0]
    assert row["agent_comment_times"] == "${s00c_agent_comments.rows}"
    assert row["comments"] == "${s00a_jira_get_issue.comments?}" and row["required"] == []
    assert twin["guard"] == "s00c_agent_comments.rows.0"
    row = facts["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${s00d_comment_history.rows_derived.0._excluded_indexes?}"
    assert {"s00c_agent_comments", "s00d_comment_history"} <= set(facts["depends_on"])
    wf = next(w for w in _pack(W5)["workflows"] if w["id"] == WF)
    assert wf["version"] == "2.6.0"
    assert "phone_issue" not in json.dumps(wf)


B4 = ("Dear anh/chị [~71176], số điện thoại khách hàng trên ticket hiện không thuộc tài khoản "
      "gia đình nào nên không có gì để huỷ. Nhờ anh/chị kiểm tra lại số điện thoại và cập nhật "
      "số điện thoại trên ticket giúp em.")


def _text(outcome, **over):
    return _derive(W5, WF, "s06_ticket_text", {
        "issue_key": "TADS-1", "outcome": outcome, "family_line": "", "note_text": "",
        "phone_ok": 1, "has_monitor": 1, "ticket_unread": 0, "who": "[~71176]",
        "evidence_ref": None, "evidence_filename": "x.png", "monitor_name": "Người Mẫu",
        "members": None, "evidence_ref_now": None, "evidence_filename_now": "y.png", **over})


def test_b4_is_the_sentence_b_chose_word_for_word():
    got = _text("no_family")
    assert got["reply_text"] == B4
    assert "mô tả" not in got["reply_text"] and "mô tả" not in got["reply_action"]
    assert got["reply_result"].startswith("Khách hàng theo số điện thoại trên ticket")


def test_a_ticket_with_no_phone_asks_for_one_without_naming_where():
    got = _text("missing_info", phone_ok=0)
    assert got["requester_ask"] == 1
    assert got["reply_text"] == ("Dear anh/chị [~71176], ticket chưa có số điện thoại khách hàng "
                                 "(10 chữ số), nhờ anh/chị bổ sung.")
    assert got["reply_cause"] == "Ticket chưa có số điện thoại khách hàng (10 chữ số)."
    assert "tiêu đề" not in got["reply_text"] + got["reply_cause"] + got["reply_action"]
