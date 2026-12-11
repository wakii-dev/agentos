"""#3096 (FADS-53618): an SR-23.1 ticket whose action line already says what to check
(«Mô tả hành động cần check: kiểm tra …») has its «mong muốn» (owner 2026-12-11), and a missing
SR-23.1 field asks for that field only — not all four. Offline: the W1-01 steps from the pack,
the pinned library skill; the ticket text is FADS-53618's description verbatim."""
from __future__ import annotations

import pytest

from services.tests._ams_required_check import required_check
from services.tests.test_ams_2333_required_data import _derive, _rows, _steps
from services.tests.test_ams_sr221_missing_fields_one_comment import _ask_styles

#: FADS-53618 description as Jira returned it (run_aba83d4f4f034ccf, s01a_jira_get_issue)
FADS_53618 = (" \r\n\r\nSố đơn hàng: 314381061191793593393161\r\n"
              "Mô tả hành động cần check: kiểm tra user đã chỉnh sửa gì trên đơn hàng \r\n"
              "Mã user thao tác: 106119")
SUMMARY = "Check log đơn hàng"


def _w1_ask(description: str) -> dict:
    req_row = required_check([{
        "use_case": "SR-23.1", "required": _rows(), "summary": SUMMARY, "description": description,
        "attachments": [], "comments": [], "provided": {}, "agent_comment_times": [],
    }])[0]
    vals = _derive(_steps()["s03r_required_values"], {
        "s03r_required": {"rows_derived": [req_row]},
        "s01a_jira_get_issue": {"summary": SUMMARY, "description": description},
        "s07a_project_key": {"rows_derived": [{"use_case": "SR-23.1"}]},
    })
    ask = _derive(_steps()["s03b_ask_reasons"], {
        "s03r_required": {"rows_derived": [req_row]},
        "s03r_required_values": {"rows_derived": [vals]},
        "s03_evaluator": {"verdict": {"reasons": ["ticket còn thiếu thông tin"] if vals["missing_text"] else [],
                                      "by_check": {"missing_fields": 1 if vals["missing_text"] else 0}}},
        "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "[~reporter]", "unlisted_note": ""}]},
        "ticket": {"key": "FADS-53618"},
        "s07a_project_key": {"rows_derived": [{"route_note": "", "use_case": "SR-23.1"}]},
        "s01a_jira_get_issue": {"reporter_name": "reporter"},
        "table": {"ams_ask_styles": _ask_styles()},
    })
    return {"present": vals["present"], "missing_text": vals["missing_text"], "asks": ask["unique_asks"]}


def test_fads_53618_action_line_that_says_what_to_check_is_the_goal_nothing_is_asked():
    out = _w1_ask(FADS_53618)
    assert out["present"] == [1, 1, 1, 1]
    assert out["missing_text"] == "" and out["asks"] == []


@pytest.mark.parametrize("action_line", [
    "Mô tả hành động cần check:",                      # empty label
    "Mô tả hành động cần check: kiểm tra giúp cảm ơn",  # no content after the check verb
    "Mô tả hành động cần check: hủy đơn",               # an action, not what to check
])
def test_an_action_line_without_what_to_check_still_misses_the_goal(action_line):
    desc = FADS_53618.replace(
        "Mô tả hành động cần check: kiểm tra user đã chỉnh sửa gì trên đơn hàng ", action_line)
    assert _w1_ask(desc)["present"][3] == 0


def test_only_the_missing_field_is_asked_not_all_four():
    out = _w1_ask("Số đơn hàng: 314381061191793593393161\nHành động: hủy đơn sau khi tạo đơn.\n"
                  "Mã user thao tác: 106119")
    assert out["present"] == [1, 1, 1, 0]
    assert out["asks"] == ["thiếu kết quả cần làm rõ"]


def test_every_sr231_row_has_its_own_ask():
    asks = [r["ask"] for r in _rows() if r["use_case"] == "SR-23.1"]
    assert len(asks) == 4 and len(set(asks)) == 4 and all(a.startswith("thiếu ") for a in asks)
