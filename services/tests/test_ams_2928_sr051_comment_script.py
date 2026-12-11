"""#2928 — SR-05.1 1.10.1: the Jira comments follow the «Kịch bản comment» of the AMS v02 sheet.

Rows #3-#7 (done: «kiểm tra lại giúp em nhé.», «hỗ trợ cập nhật») are pinned in ``test_ams_2834_sr051_done_comment``.
Here: #8 (shop code not in the KSNH table / not readable ⇒ one comment to the requester, status kept), #10 (several
shops, some done ⇒ the done lines + «đang kiểm tra thêm», status kept) and #9 / #10-with-nothing-done (no comment at
all, the reason stays on the run for AMS). Real derivations through ``derive_column`` (offline)."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2834_sr051_done_comment import KHO, _rec, _steps, _text

NOT_IN_TABLE = ("Nhờ [~huongvtb] check lại thông tin shop 58900 trên ticket đang không khớp với bảng KSNH "
                "(không thấy mã 58900 trong bảng). Nếu vẫn cần tạo shop, anh/chị vui lòng cập nhật lại bảng KSNH "
                "trên ticket cho chính xác ạ.")
NO_SHOP_CODE = ("Nhờ [~huongvtb] check lại thông tin trên ticket: em chưa đọc được mã shop cần tạo "
                "(không có mã shop và bảng KSNH). Nếu vẫn cần tạo shop, anh/chị vui lòng cập nhật lại mô tả "
                "cho chính xác ạ.")
DONE_58900 = f"Em đã hỗ trợ tạo shop mới 58900 và kho con (mã kết nối VX900, {KHO})."


def test_the_version_is_1_10_1():
    from services.tests.test_dsms_aegis_w6_guards import _workflow
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.2"


# ── #8: the code is not in the table / cannot be read ⇒ ask the requester, keep the status ──────────────────────

def test_a_shop_code_missing_from_the_ksnh_table_asks_the_requester_and_keeps_the_status():
    out = _text([_rec("58900", "not_in_table", "waiting")])
    assert out["reply_text"] == NOT_IN_TABLE
    assert out["reply_ready"] is True and out["reply_only"] is True
    assert out["to_testing"] is False and out["done_text"] == "" and out["all_done"] is False


def test_an_unreadable_shop_code_asks_the_requester_to_complete_the_description():
    out = _text([_rec("", "no_shop_code", "waiting")])
    assert out["reply_text"] == NO_SHOP_CODE
    assert out["reply_only"] is True and out["to_testing"] is False


def test_the_request_to_the_requester_tags_anh_chi_without_a_valid_login():
    out = _text([_rec("", "no_shop_code", "waiting")], reporter="Nguyễn Văn A")
    assert out["reply_text"].startswith("Nhờ anh/chị check lại thông tin trên ticket:")


def test_the_internal_columns_for_8_keep_their_meaning():
    out = _text([_rec("58900", "not_in_table", "waiting")])
    assert out["reply_result"] == "Chưa tạo / cập nhật shop 58900 trên DSMS."
    assert out["reply_cause"] == "shop not_in_table."
    assert out["ticket_note"].startswith("Chưa tạo / cập nhật shop 58900 trên DSMS.")


# ── #10: several shops, some done ⇒ done lines + «đang kiểm tra thêm», no request, status kept ───────────────────

def test_some_shops_done_lists_them_and_says_the_rest_is_still_being_checked():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "unclear", "waiting")])
    assert out["reply_text"] == DONE_58900 + "\nShop 58901 em đang kiểm tra thêm, sẽ cập nhật lại trên ticket ạ."
    assert "Nhờ" not in out["reply_text"] and "kiểm tra lại" not in out["reply_text"]
    assert out["reply_only"] is True and out["to_testing"] is False and out["all_done"] is False
    assert out["done_text"] == ""


def test_several_pending_shops_are_named_once_and_a_blank_code_is_left_out():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "no_shop_type", "waiting"),
                 _rec("58902", "no_shop_type", "waiting"), _rec("", "no_shop_code", "waiting")])
    assert out["reply_text"].splitlines()[-1] == "Shop 58901, 58902 em đang kiểm tra thêm, sẽ cập nhật lại trên ticket ạ."


# ── #3073: a shop AMS chose to skip is «hỗ trợ sau», without the internal reason ──────────────────────────────────

LATER_58901 = "Shop 58901 em sẽ hỗ trợ sau, có cập nhật em báo lại trên ticket ạ."


def test_a_skipped_shop_next_to_a_done_one_is_told_as_supported_later():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "skipped", "waiting")])
    assert out["reply_text"] == DONE_58900 + "\n" + LATER_58901
    assert "đang kiểm tra thêm" not in out["reply_text"] and "AMS" not in out["reply_text"]
    assert out["reply_only"] is True and out["to_testing"] is False


def test_skipped_and_other_pending_shops_get_two_separate_lines_checking_first():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "skipped", "waiting"),
                 _rec("58902", "not_written", "waiting")])
    assert out["reply_text"].splitlines()[-2:] == [
        "Shop 58902 em đang kiểm tra thêm, sẽ cập nhật lại trên ticket ạ.", LATER_58901]


def test_several_skipped_shops_are_named_in_one_line():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "skipped", "waiting"),
                 _rec("58902", "skipped", "waiting")])
    assert out["reply_text"].splitlines()[-1] == "Shop 58901, 58902 em sẽ hỗ trợ sau, có cập nhật em báo lại trên ticket ạ."


def test_a_shop_whose_readback_shows_another_code_counts_as_not_done():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "created", "created")],
                rbs=[{"code": "58900"}, {"code": "58999"}])
    assert out["reply_text"].endswith("\nShop 58901 em đang kiểm tra thêm, sẽ cập nhật lại trên ticket ạ.")
    assert out["to_testing"] is False


def test_a_missing_ksnh_row_next_to_done_shops_is_part_of_the_10_reply_not_of_the_8_reply():
    out = _text([_rec("58900", "created", "created"), _rec("58999", "not_in_table", "waiting")])
    assert out["reply_text"] == DONE_58900 + "\nShop 58999 em đang kiểm tra thêm, sẽ cập nhật lại trên ticket ạ."


# ── #9 and #10 with nothing done: no comment ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("recs,rbs", [
    ([_rec("58900", "no_monitor", "waiting")], None),
    ([_rec("58900", "too_many_shops", "waiting")], None),
    ([_rec("58900", "skipped", "waiting")], None),
    ([_rec("58900", "unclear", "waiting")], None),
    ([_rec("58900", "value_mismatch", "waiting")], None),
    ([_rec("58900", "no_shop_type", "waiting")], None),
    ([_rec("58900", "not_written", "waiting")], None),
    ([_rec("58900", "created", "waiting")], None),                                          # no warehouse
    ([_rec("58900", "created", "unclear")], None),
    ([_rec("58900", "created", "created")], [{"code": "58999"}]),                           # read-back of another code
    ([_rec("58900", "not_written", "waiting"), _rec("58901", "unclear", "waiting")], None),  # nothing done, several
    ([], []),
])
def test_without_a_done_shop_and_not_8_there_is_nothing_to_tell_the_requester(recs, rbs):
    out = _text(recs, rbs)
    assert out["reply_text"] == "" and out["reply_ready"] is False and out["reply_only"] is False
    assert out["to_testing"] is False
    # the reason stays for AMS (the run's degraded reason reads ticket_note)
    assert out["ticket_note"] != "" or recs == []


# ── the hand-off ───────────────────────────────────────────────────────────────────────────────────────────────

def test_the_handoff_runs_only_when_there_is_a_reply_and_degrades_the_run_with_the_reason_otherwise():
    step = _steps()["s08b_handoff"]
    assert step["guard"] == "s07d_ticket_text.rows_derived.0.reply_ready"
    declared = step["degrade_when_skipped"]
    assert declared["reason"]
    (case,) = declared["cases"]
    assert case["when"] == "not s07d_ticket_text.rows_derived.0.reply_ready"
    assert "${s07d_ticket_text.rows_derived.0.ticket_note}" in case["reason"]


def test_the_handoff_gives_w1_02_the_reply_and_keeps_the_internal_lines():
    keys = _steps()["s08b_handoff"]["params"]["handoff_inputs"]
    ref = "${s07d_ticket_text.rows_derived.0.%s}"
    assert keys["reply_text"] == ref % "reply_text" and keys["reply_only"] == ref % "reply_only"
    assert keys["reply_to_testing"] == ref % "to_testing"
    for k in ("reply_result", "reply_cause", "ticket_note"):
        assert keys[k] == ref % k


def test_no_other_step_of_the_workflow_writes_a_comment_to_jira():
    steps = _steps()
    assert steps["s08a_jira_add_comment"]["guard"] == "False"
    writers = [i for i, s in steps.items() if s.get("skill_ref", {}).get("skill_id") == "mcp_jira_write_jira_add_comment"]
    assert writers == ["s08a_jira_add_comment"]
