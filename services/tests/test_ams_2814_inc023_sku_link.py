"""#2814 — INC-02.3: a fptshop product link with ``?sku=`` or «sku <digits>» ANYWHERE in the ticket counts as the
product (spec ams-inc-02-3-aegis AD-34). FADS-53270 put
``[https://ci-estore-v2.fptshop.com.vn/phu-kien/tai-nghe-choang-dau-havit-h220d?sku=00872443]`` at the top of the
description, without the «Tên/mã sản phẩm» label: W1-01 (``ams_required_fields`` · ``product_ref``) asked back
«thiếu link trang sản phẩm hoặc mã SKU», and INC-02.3 (``s00c_product_ref``) would not have read it either.

Both read the labelled row first, as before; a link without a SKU (home, collection, category) still asks back
(AMS to decide). Runs the packs' own expressions (W1-01 ``s03r_required`` through the #2333 helper, INC-02.3
``s00c_product_ref`` through ``_s00c``). Texts are the AI TEST ticket / synthetic. Offline, no DB. Red when reverted.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2333_required_data import _derive, _steps
from services.tests.test_s3_w4_inc02_3 import _s00c

ASK = "link trang web bị lỗi hoặc mã SKU"
FADS_53270 = ("[https://ci-estore-v2.fptshop.com.vn/phu-kien/tai-nghe-choang-dau-havit-h220d?sku=00872443]\r\n\r\n"
              "Khung search trên màn hình sku 00872443 bị nhảy xuống chồng đè lên text khác \r\n\r\nNhờ anh chị kiểm tra")
IMAGE = [{"id": "1", "filename": "loi.png", "mime_type": "image/png", "size": 68}]


def _missing(text: str) -> str:
    """W1-01 ``s03r_required`` for an INC-02.3 FADS ticket with an image: what it still asks for."""
    steps = _steps()
    vars_ = {
        "ticket": {"key": "FADS-1"},
        "s03r_required_agent_comments": {"rows": []},
        "s01a_jira_get_issue": {"summary": "[AI TEST] Lỗi sai UI web FPTShop", "description": text, "comments": [],
                                "attachments": IMAGE, "monitor_email": "mon@example.com",
                                "reporter_name": "nvmau02", "issuetype": "Incident"},
        "s02_detect": {"extraction": {"data": {}}},
        "s07a_project_key": {"rows_derived": [{"use_case": "INC-02.3", "route_note": "", "access_username": "",
                                               "project_key": "FADS"}]},
        "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_02_3", "needs_confirmation": 0}]},
        "s08j_access_login_state": {"rows_derived": [{"any_ready": 1}]},
    }
    vars_["s03l_line_values"] = {"rows_derived": [_derive(steps["s03l_line_values"], vars_)]}
    vars_["s03g_order_guard"] = {"rows_derived": [_derive(steps["s03g_order_guard"], vars_)]}
    return _derive(steps["s03r_required"], vars_)["missing_text"]


@pytest.mark.parametrize("text", [
    FADS_53270,                                                                   # link ?sku= at the top
    "Trang lỗi: https://fptshop.com.vn/dien-thoai/iphone-16?utm_source=a&sku=00912345 bị lệch",
    "Khung giá trên trang sản phẩm SKU: 00905860 bị tràn khung",                  # only «sku <digits>»
    "||*Tên/mã sản phẩm*|https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro|\n",  # labelled
    "https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14 bị lệch",                         # product link, no SKU
    "||banner||[https://fptshop.com.vn/collection/galaxy-z8-series]||",  # 2-segment page: INC-02.3 asks the API
    # #3006 (AMS 08/12, FADS-53248 / 53462): a UI error may sit on any page, only the link is needed
    "[https://ci-estore-v2.fptshop.com.vn/]\r\nLoại \"Máy lọc không khí\" bị mất icon",          # home page
    "[https://fptshop.com.vn/may-tinh-xach-tay] bị lệch",                                       # 1-segment category
])
def test_w1_01_no_longer_asks_for_a_product_the_ticket_gives(text):
    assert ASK not in _missing(text)


@pytest.mark.parametrize("text", [
    "https://notfptshop.com.vn/a/b bị lệch",                                                   # not FPTShop
    "Đơn 123456789012345 hiển thị lỗi",                                                        # not a SKU
])
def test_w1_01_still_asks_when_there_is_no_product_to_look_up(text):
    assert ASK in _missing(text)


def test_inc023_reads_the_unlabelled_link_of_fads_53270():
    got = _s00c("", FADS_53270)
    assert got["ref_text"] == ("https://ci-estore-v2.fptshop.com.vn/phu-kien/tai-nghe-choang-dau-havit-h220d"
                               "?sku=00872443")
    assert (got["slug"], got["sku"], got["resolvable"]) == (
        "phu-kien/tai-nghe-choang-dau-havit-h220d", "00872443", True)


def test_inc023_reads_a_bare_sku_and_keeps_the_labelled_row_first():
    bare = _s00c("", "Khung giá trên trang SKU: 00905860 bị tràn khung")
    assert (bare["ref_text"], bare["sku"], bare["need_lookup"]) == ("00905860", "00905860", True)
    labelled = _s00c("", "||*Tên/mã sản phẩm*|00930909|\nxem thêm https://fptshop.com.vn/a/b?sku=00111111")
    assert labelled["ref_text"] == "00930909"                     # the labelled row wins, as before
    handed = _s00c("00222222", FADS_53270)
    assert handed["ref_text"] == "00222222"                       # a handed product_ref still wins


def test_inc023_reads_an_unlabelled_product_link_without_a_sku():
    got = _s00c("", "Trang [https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro] lệch padding")
    assert got["ref_text"] == "https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro"
    assert (got["slug"], bool(got["resolvable"])) == ("may-tinh-xach-tay/macbook-pro-14-2023-m3-pro", True)


@pytest.mark.parametrize("desc", ["[https://ci-estore-v2.fptshop.com.vn/]", "https://fptshop.com.vn/may-tinh-xach-tay"])
def test_inc023_has_no_product_on_a_home_or_category_page(desc):
    got = _s00c("", desc)
    assert got["ref_text"] == "" and not bool(got["resolvable"])
