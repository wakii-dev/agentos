"""#3371 — a FADS «lỗi ảnh / vỡ ảnh / thumbnail» ticket reaches INC-02.3 (spec ams-inc-02-3-aegis AD-45).

FADS-54236 («[AI TEST] - INC-02.3 Web/App FPTShop Lỗi ảnh thumbnail của sku …» + «bị lỗi vỡ ảnh»): the AI read the
code INC-02.3 correctly, but ``ams_use_case_route`` takes the CONTENT over the code (``use_case_base = kw_pick or
code``) and the ticket matched no INC-02.3 row — only INC-02.1 «Web/App FPT Shop» (0.25) — so W1-01 1.163.1 handed it to
INC-02.1, which read payment data and ended degraded (run_d9f7d1d800244a39). ``ams_use_case_keywords`` 1.52.0 adds TWO
FADS rows for INC-02.3 (a broken / lost picture; «thumbnail»). Data only, no step changed, W1-01 keeps its version.

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``). Texts are synthetic. Offline, no DB.
Red when reverted: each test below.
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests.test_s1_w1_pack import _table, _w1_01_route

UC = "INC-02.3"
NONE_OF = ["(?i)th[ôo]ng\\ s[ốo]"]
REPORTED = ("[AI TEST] - INC-02.3 Web/App FPTShop Lỗi ảnh thumbnail của sku 00909920 "
            "[https://ci-estore-v2.fptshop.com.vn/may-loc-nuoc/may-loc-nuoc-ro-sunhouse-11-loi-sha8899kl]\n\n"
            "Truy cập detail ảnh sku bị lỗi vỡ ảnh")
MINE = [REPORTED,
        "Web/App FPTShop lỗi giao diện – Trang chủ vỡ ảnh banner",
        "Ảnh sản phẩm bị lỗi trên trang danh mục",
        "Mất ảnh thumbnail ở trang chi tiết",
        "Web FPTShop không hiện ảnh sản phẩm",
        "loi anh san pham tren web FPTShop"]                  # written without diacritics
NEIGHBOURS = {  # same route as before #3371
    "Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán)": "INC-02.1",
    "Sai số tiền ở màn hình thanh toán trên Web FPTShop": "INC-02.1",
    "Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)": "INC-02.2",
    "Sai thông số kích thước màn hình trên trang sản phẩm": "INC-02.2",
    "Vỡ giao diện trang chi tiết sản phẩm": UC,
    "Lỗi sai giao diện trên web FPTShop": UC,
    "Thay đổi khu vực shop 12345 trên DSMS": "SR-17.1",
}


def _rules() -> list:
    return _table(load_pack("ams-w1-ticket-coordination"), "ams_use_case_keywords")


def _new_rows(rules: list) -> list:
    """The two rows #3371 added: the broken-picture phrase and «thumbnail» (the older «hình ảnh sản phẩm» row stays)."""
    return [r for r in rules if r["use_case"] == UC and r["project"] == "FADS" and r["weight"] == 1 and any(
        p == "(?i)\\bthumbnail\\b" or "(v[ỡo]|l[ỗo]i|m[ấa]t" in p for p in r["all_of"])]


def _before() -> list:
    new = _new_rows(_rules())
    return [r for r in _rules() if r not in new]


def test_two_fads_rows_exclude_thong_so_and_the_table_is_1_52_0():
    pack = load_pack("ams-w1-ticket-coordination")
    assert next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")["version"] == "1.52.0"
    new = _new_rows(_rules())
    assert len(new) == 2 and len(_before()) == len(_rules()) - 2
    assert all(r["none_of"] == NONE_OF and r["weight"] == 1 and r["project"] == "FADS" for r in new)


def test_the_reported_ticket_routes_to_inc023_and_not_before():
    rules, before = _rules(), _before()
    # FADS-54236 (run_d9f7d1d800244a39) went to INC-02.1; this synthetic text may also tie (route ""), never INC-02.3
    assert _w1_01_route(REPORTED, before) in ("INC-02.1", "")
    for text in MINE:
        assert _w1_01_route(text, rules) == UC, text


def test_the_neighbours_keep_their_route():
    rules, before = _rules(), _before()
    for text, want in NEIGHBOURS.items():
        assert _w1_01_route(text, rules) == _w1_01_route(text, before) == want, text


@pytest.mark.parametrize("text", [REPORTED, "Lỗi ảnh thumbnail sản phẩm"])
def test_another_project_is_not_routed_by_the_fads_rows(text):
    assert _w1_01_route(text, _rules(), project="TADS") == _w1_01_route(text, _before(), project="TADS")
