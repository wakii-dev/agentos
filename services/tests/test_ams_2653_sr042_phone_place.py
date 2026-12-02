"""#2653 (spec ams-sr-04-2, B 2026-12-02): the customer phone by where it is written.

* title and description disagree ⇒ no lookup, no cancel; ask to make them the same;
* only on the title ⇒ ask to add it to the description;
* only in the description, or both the same ⇒ the description's number, as before;
* a phone handed in (W1-01's own read, chat) is used only when the ticket text has none.
Offline: packs + derive_column; no DB."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2465_sr042 import W5, WF, _derive

BASE = {"issue_key": "TADS-1", "phone_input": "", "summary": "", "description": "",
        "monitor_email": "m@mock.example", "monitor_name": "Người Mẫu", "monitor": "nguoimau1",
        "reporter_name": "71176", "ticket_error": ""}
A, B = "0100000424", "0100000425"


def _facts(**over):
    return _derive(W5, WF, "s00b_ticket_facts", dict(BASE, **over))


@pytest.mark.parametrize(("summary", "description", "given", "issue", "phone"), [
    (f"Xóa TKGĐ - SĐT {A}", f"Khách {B}", "", "mismatch", ""),
    (f"Xóa TKGĐ - SĐT {A}", "Nhờ huỷ giúp", "", "title_only", ""),
    (f"Xóa TKGĐ - SĐT {A}", "Nhờ huỷ giúp", A, "title_only", ""),
    ("Xóa TKGĐ", f"SĐT khách {B}", "", "", B),
    (f"Xóa TKGĐ {A}", f"SĐT khách {A}", "", "", A),
    ("Xóa TKGĐ", f"SĐT khách {B}", A, "", B),
    ("Xóa TKGĐ", "không có số", A, "", A),
])
def test_the_phone_by_where_it_is_written(summary, description, given, issue, phone):
    got = _facts(summary=summary, description=description, phone_input=given)
    assert got["phone_issue"] == issue and got["phone"] == phone
    assert got["phone_ok"] == (1 if phone else 0)
    assert (len(got["lookup"]) == 1) == bool(phone)


@pytest.mark.parametrize(("issue", "words"), [
    ("mismatch", "tiêu đề và mô tả ticket đang khác nhau"),
    ("title_only", "cập nhật thêm số điện thoại khách hàng vào mô tả ticket"),
    ("", "ticket chưa có số điện thoại khách hàng (10 chữ số)"),
])
def test_the_ask_says_what_to_fix(issue, words):
    got = _derive(W5, WF, "s06_ticket_text", {
        "issue_key": "TADS-1", "outcome": "missing_info", "family_line": "", "note_text": "",
        "phone_ok": 0, "has_monitor": 1, "ticket_unread": 0, "who": "[~71176]",
        "evidence_ref": None, "evidence_filename": "x.png", "monitor_name": "Người Mẫu",
        "members": None, "evidence_ref_now": None, "evidence_filename_now": "y.png",
        "phone_issue": issue})
    assert got["requester_ask"] == 1 and words in got["reply_text"]
    assert got["reply_text"].startswith("Dear anh/chị [~71176], ")
