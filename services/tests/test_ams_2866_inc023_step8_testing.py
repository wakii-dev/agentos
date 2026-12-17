"""#2866 — INC-02.3 follows the AMS sheet 4.1–4.4 and AMS 08/12 (spec ams-inc-02-3-aegis AD-35):

* 4.1 right or wrong → 4.2; 4.2 «không thấy lỗi như mô tả» (data_ok: product, web image and CMS image config all present)
  → Bước 8: comment «Dear anh/chị [requester], em check theo thông tin mình cung cấp thì không thấy bị lỗi. Nhờ anh/chị
  kiểm tra lại giúp em.», Assignee = the ticket Monitor, Open → Testing;
* 4.2 thấy lỗi → 4.3/4.4 CMS → Bước 5 PL ICT2.1 (unchanged).

The whole branch is DATA on the conclusion table (columns ``to_testing`` / ``assignee_monitor``) handed to W1-02's own
inputs ``reply_to_testing`` / ``assignee`` — no W1 change. Runs the pack's own ``s03c_ticket_text`` derivations.
Offline, no DB. Red when reverted.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.workforce_seed import load_pack

PACK_ID, WF, TABLE = "ams-w4-channel-integration-check", "wf_ams_inc_02_3", "ams_w4_inc_02_3_conclusions"
# #3201 (AMS 14/12 FADS-53870 «comment khó hiểu»): says which page was opened, that its shot is attached and the error
# was not seen there, then asks for the steps that show it (#3006's sentence named no page and no check)
AMS_REPLY = ("Nhờ [~nvmau02] check lại giúp: em đã mở trang https://fptshop.com.vn/gio-hang (ảnh chụp trang đính kèm) "
             "nhưng chưa thấy lỗi như mô tả. Nếu vẫn tiếp tục có nhu cầu kiểm tra, Anh/Chị vui lòng ghi rõ các bước thao "
             "tác để thấy lỗi (ví dụ thêm sản phẩm vào giỏ, mở danh sách chọn) và upload lại hình ảnh lỗi cho chính xác ạ.")


def _steps() -> dict:
    w = next(x for x in load_pack(PACK_ID)["workflows"] if x["id"] == WF)
    return {s["id"]: s for s in w["definition"]["steps"]}


def _rows() -> dict:
    t = next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == TABLE)
    return {r["conclusion"]: r for r in t["rows"]}


def _s03c(conclusion: str, monitor: str = "monitor.mau023", page_link: str = "https://fptshop.com.vn/gio-hang") -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    r = _rows()[conclusion]
    row = {"cms": "yes", "found": "yes", "ref": "https://fptshop.com.vn/a/b", "web": "yes",
           "reply_cause": r["requester_reply_cause"], "reply_result": r["requester_reply_result"],
           "reporter_user": "nvmau02", "monitor_user": monitor, "assignee_monitor": r["assignee_monitor"],
           "page_link": page_link}
    out = asyncio.run(derive_column.execute(_steps()["s03c_ticket_text"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_only_data_ok_is_the_step_8_no_error_branch():
    rows = _rows()
    assert {k: (r["to_testing"], r["assignee_monitor"]) for k, r in rows.items()} == {
        "data_ok": (True, True), "ui_not_seen": (True, True), "ui_page_error": (False, False),
        "cms_not_published": (False, False),
        "web_image_missing": (False, False), "product_unresolved": (False, False)}
    # 4.2 thấy lỗi → Bước 5: the two data faults still move to «1. Confirm» (AD-31)
    assert {k: r["confirmed"] for k, r in rows.items()} == {
        "data_ok": False, "ui_not_seen": False, "ui_page_error": True, "cms_not_published": True, "web_image_missing": True,
        "product_unresolved": False}


@pytest.mark.parametrize("conclusion", ["ui_not_seen", "data_ok"])
def test_step_8_hands_the_monitor_as_assignee(conclusion):
    assert _s03c(conclusion)["assignee_user"] == "monitor.mau023"


def test_ui_not_seen_replies_the_ams_sentence():
    assert _s03c("ui_not_seen")["reply_text"] == AMS_REPLY


def test_a_reply_with_no_page_link_never_shows_the_placeholder():
    """#3201: {page_link} is filled from s00c; a ticket with no link reads «trang anh/chị báo», never «{page_link}»."""
    text = _s03c("ui_not_seen", page_link="")["reply_text"]
    assert "{page_link}" not in text and "em đã mở trang anh/chị báo (ảnh chụp trang đính kèm)" in text


def test_data_ok_does_not_claim_the_error_is_absent():
    """#2992: the AI saw the error (and the data is right), so the «không thấy bị lỗi» sentence would contradict it."""
    text = _s03c("data_ok")["reply_text"]
    assert text.startswith("Em đã vào trang") and "không thấy bị lỗi" not in text and "Dear" not in text


@pytest.mark.parametrize("conclusion", ["cms_not_published", "web_image_missing", "product_unresolved"])
def test_other_conclusions_hand_no_assignee(conclusion):
    assert _s03c(conclusion)["assignee_user"] == ""


def test_the_hand_off_uses_w1_02_own_inputs():
    from services.runtime.triggers.targets import check_declared_inputs  # noqa: F401  (contract helper exists)

    hi = _steps()["s03e_handoff"]["params"]["handoff_inputs"]
    assert hi["reply_to_testing"] == "${s03b_conclusion.rows_mapped.0.to_testing || false}"
    assert hi["assignee"] == "${s03c_ticket_text.rows_derived.0.assignee_user}"
    w102 = next(w for w in load_pack("ams-w1-ticket-coordination")["workflows"] if w["id"] == "wf_ams_w1_02")
    declared = {i["name"]: i for i in w102["definition"]["inputs"]}
    assert declared["reply_to_testing"]["type"] == "boolean" and declared["assignee"]["type"] == "string"
    assert set(hi) <= set(declared), sorted(set(hi) - set(declared))


def test_only_ui_not_seen_changes_the_type_to_support_request():
    """#3315 (AMS 17/12 «không phải lỗi thì chuyển Type Incident → Support Request»): the type changes when the page
    shows no error as described (ui_not_seen). A seen error (data_ok, ui_page_error, CMS / web image faults) and an
    unfound product stay an Incident. The value is DATA (table column) handed to W1-02's own `issue_type_to`, which
    writes issuetype after the approval card and only when it differs from the current type (INC-21.1 #2535)."""
    assert {k: r["issue_type_to"] for k, r in _rows().items()} == {
        "ui_not_seen": "Support Request", "data_ok": "", "ui_page_error": "", "cms_not_published": "",
        "web_image_missing": "", "product_unresolved": ""}
    sent = _steps()["s03e_handoff"]["params"]["handoff_inputs"]
    assert sent["issue_type_to"] == "${s03b_conclusion.rows_mapped.0.issue_type_to?}"

