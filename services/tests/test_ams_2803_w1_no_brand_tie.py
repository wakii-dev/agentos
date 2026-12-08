"""#2803 — FADS UI tickets stop tying «mơ hồ INC-02.1 / SR-17.1»; INC-02.3 asks back with Assignee = Monitor
(spec ams-inc-02-3-aegis AD-33). Mentor test 08/12, W1-01 1.100.4:

* FADS-53247 («mất icon … trang chủ») and FADS-53257 («Lỗi sai UI … khung search nhảy xuống chồng đè lên text»)
  stopped «mơ hồ giữa INC-02.1 / SR-17.1»: two ``ams_use_case_keywords`` rows match EVERY FADS ticket — INC-02.1
  «FPTShop» (the brand) and SR-17.1 «shop» (no word boundary, so it matched inside «FPTShop»), 0.25 each.
* FADS-53248 (INC-02.3 asks back for a link / SKU) got no Assignee: ``ams_use_case_fields`` had no FADS · INC-02.3
  row, so the scan handed W1-02 neither ``monitor_only`` nor ``assignee_from_monitor``.

Fix (data only): «shop» only as a whole word; «FPTShop» only with an INC-02.1 business word; seven generic UI rows for
INC-02.3; FADS · INC-02.3 ``monitor_only = true`` like INC-02.1 / INC-02.2. Routing runs the pack's own
``s07a_project_key`` (``_w1_01_route``). Texts are the AI TEST tickets / synthetic. Offline, no DB. Red when reverted.
"""
from __future__ import annotations

import re

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests.test_2259_w1_pack import _s07d
from services.tests.test_s1_w1_pack import _table, _w1_01_route

SHOP_OLD, SHOP_NEW = "(?i)shop", "(?i)(?<![a-z0-9])shop"
BRAND = "(?i)Web/App\\ FPTShop|\\bFPTShop\\b"
BUSINESS = "(?i)gi[ỏo]\\ hàng|thanh\\ toán|khuyến\\ mãi|\\bKM\\b"
UI_ROWS = ["(?i)\\bUI\\b", "(?i)\\bicons?\\b",
           "(?i)(ch[ồo]ng\\ (ch[ée]o|l[êe]n|đ[èe])|đ[èe]\\ l[êe]n|b[ịi]\\ đ[èe])",
           "(?i)nh[ảa]y\\ (xu[ốo]ng|l[êe]n|d[òo]ng|ra)",
           "(?i)tr[àa]n\\ (khung|m[àa]n|vi[ềe]n|ra\\ ngo[àa]i)",
           "(?i)b[ịi]\\ (m[ée]o|m[ờ]|che\\ khu?[ấa]t)\\b",
           "(?i)sai\\ v[ịi]\\ tr[íi]"]

MENTOR = {  # the three AI TEST tickets of 08/12 (summary + description)
    "FADS-53247": '[AI TEST] Lỗi mất icon "Máy lọc không khí" trên trang chủ Web FPTShop '
                  '[https://ci-estore-v2.fptshop.com.vn/]\r\n\r\nBlock Gợi ý cho bạn\r\n\r\n'
                  'Loại "Máy lọc không khí" bị mất icon',
    "FADS-53257": "[AI TEST] Lỗi sai UI web FPTShop [https://ci-estore-v2.fptshop.com.vn/phu-kien/"
                  "tai-nghe-choang-dau-havit-h220d?sku=00872443]\r\n\r\nKhung search trên màn hình sku 00872443 bị "
                  "nhảy xuống chồng đè lên text khác \r\n\r\nNhờ anh chị kiểm tra",
    "FADS-53248": "[AI TEST] Lỗi sai giao diện web FPTShop - Sai kích thước banner ||Link||https://fptshop.com.vn/||"
                  "\r\n||banner||[https://fptshop.com.vn/collection/galaxy-z8-series]\r\nGiao tết đến nhà||\r\n"
                  "|Mô tả|Banner trên đang bị sai kích thước trên web FPTShop|",
}
UI_TEXTS = ["Trang thanh toán web FPTShop hiển thị sai vị trí nút",
            "Banner khuyến mãi trên trang chủ FPTShop bị méo",
            "Ảnh sản phẩm bị mờ trên web FPTShop",
            "Lỗi mất icon trên trang chủ web FPTShop",
            "Nội dung tràn khung trên app FPTShop"]
NEIGHBOURS = {  # sample texts of the other use cases: same route before and after #2803
    "Thay đổi khu vực shop 12345 trên DSMS": "SR-17.1",
    "Shop 58001 cần thay đổi khu vực": "SR-17.1",
    "Đổi tỉnh thành cho shop 1234": "SR-17.1",
    "Giỏ hàng không add được KM, số tiền thanh toán sai": "INC-02.1",
    "Sai số tiền ở màn hình thanh toán trên Web FPTShop": "INC-02.1",
    "Lỗi thanh toán khi đặt hàng trên app": "INC-02.1",
    "gio hang khong add duoc KM": "INC-02.1",
    "Web không hiển thị thông số kỹ thuật của sản phẩm": "INC-02.2",
    "Sai thông số hình ảnh sản phẩm": "INC-02.2",
    "Trang sản phẩm hiển thị thông số bị tràn khung": "INC-02.2",       # «thông số» stays INC-02.2 (AD-26)
}


def _rules() -> list:
    return _table(load_pack("ams-w1-ticket-coordination"), "ams_use_case_keywords")


def _before() -> list:
    """The table as W1-01 1.101.0 shipped it: old «shop», brand alone, no generic UI rows."""
    out = []
    for r in _rules():
        if r["use_case"] == "INC-02.3" and r["all_of"] in [[p] for p in UI_ROWS]:
            continue
        if r["all_of"] == [SHOP_NEW]:
            r = dict(r, all_of=[SHOP_OLD])
        if r["all_of"] == [BRAND, BUSINESS]:
            r = dict(r, all_of=[BRAND])
        out.append(r)
    return out


@pytest.mark.parametrize("key", ["FADS-53247", "FADS-53257"])
def test_the_mentor_tickets_no_longer_tie(key):
    assert _w1_01_route(MENTOR[key], _before()) == ""             # «mơ hồ giữa INC-02.1 / SR-17.1»
    assert _w1_01_route(MENTOR[key], _rules()) == "INC-02.3"


def test_the_asked_back_ticket_still_routes_to_inc023():
    assert _w1_01_route(MENTOR["FADS-53248"], _rules()) == "INC-02.3"


@pytest.mark.parametrize("text", UI_TEXTS)
def test_ui_wording_without_a_sheet_keyword_routes_to_inc023(text):
    assert _w1_01_route(text, _rules()) == "INC-02.3"


@pytest.mark.parametrize("text,want", list(NEIGHBOURS.items()))
def test_the_neighbours_keep_their_route(text, want):
    assert _w1_01_route(text, _rules()) == _w1_01_route(text, _before()) == want


def test_the_brand_alone_scores_nothing():
    """No keyword at all ⇒ «không có từ khoá» (AMS chọn tay), never a tie between two brand-name rows."""
    assert _w1_01_route("Nhờ kiểm tra giúp trang này web FPTShop", _rules()) == ""
    hit = [r for r in _rules() if all(re.search(p, "web FPTShop fptshop.com.vn") for p in r["all_of"])]
    assert hit == []


def test_shop_matches_a_word_never_inside_fptshop():
    for text in ("FPTShop", "https://fptshop.com.vn/", "ci-estore-v2.fptshop.com.vn"):
        assert not re.search(SHOP_NEW, text), text
    for text in ("shop 12345", "mã shop", "Shop FPT", "(shop)", "shopcode 58001"):
        assert re.search(SHOP_NEW, text), text


def test_the_ui_rows_are_fads_only_and_exclude_thong_so():
    rows = [r for r in _rules() if r["use_case"] == "INC-02.3" and r["all_of"] in [[p] for p in UI_ROWS]]
    assert len(rows) == len(UI_ROWS)
    assert all(r["project"] == "FADS" and r["weight"] == 1 and r["none_of"] == ["(?i)th[ôo]ng\\ s[ốo]"] for r in rows)
    assert _w1_01_route("Lỗi mất icon trên trang chủ", _rules(), project="TADS") != "INC-02.3"


def test_inc023_scan_writes_the_monitor_as_assignee_like_inc021_and_inc022():
    """FADS-53248: with the monitor_only row the scan hands W1-02 ``monitor_only`` ⇒ W1-02 ``s02e_transform``
    writes Assignee = Monitor and no PL / transition (PL ICT2.1 comes with INC-02.3's conclusion)."""
    table = next(t for t in load_pack("ams-w1-ticket-coordination")["tables"] if t["name"] == "ams_use_case_fields")
    rows = {r["use_case"]: r for r in table["rows"] if r["project"] == "FADS"}
    assert rows["INC-02.3"] == {"project": "FADS", "use_case": "INC-02.3", "pl": "", "epic": "", "assignee": "",
                                "monitor_only": True, "monitor_ams_required": False}
    assert {k: v for k, v in rows["INC-02.3"].items() if k != "use_case"} == {
        k: v for k, v in rows["INC-02.1"].items() if k != "use_case"}
    got = _s07d(project_key="FADS", use_case="INC-02.3", route="wf_ams_inc_02_3", ticket_monitor="")
    assert got["monitor_only"] is True and got["applies"] == 1
    without = [r for r in table["rows"] if r["use_case"] != "INC-02.3"]
    old = _s07d(project_key="FADS", use_case="INC-02.3", route="wf_ams_inc_02_3", ticket_monitor="",
                fields_cfg=without)
    assert old["monitor_only"] is False and old["assignee_from_monitor"] is False   # FADS-53248
