"""#2764 — a FADS «sai giao diện / sai kích thước» ticket reaches INC-02.3 (spec ams-inc-02-3-aegis AD-32).

FADS-53195 / FADS-53202 («[AI TEST] Lỗi sai giao diện web FPTShop - Sai kích thước banner»): W1-01 1.95.8 stopped
«mơ hồ giữa INC-02.1 / SR-17.1 (điểm từ khoá bằng nhau)» (run_2f4577b459a34e12), so INC-02.3 never ran and W1-02
only set the Monitor. The ticket matched no INC-02.3 row, only two 0.25 rows: INC-02.1 «FPTShop» and SR-17.1
«shop» (no word boundary, so it matches inside «FPTShop»). ``ams_use_case_keywords`` 1.34.0 adds ONE FADS row for
INC-02.3 (data, no step changed). The two 0.25 rows stay: fixing «shop» alone turns six INC-02.2 sample tickets
that tie today (AMS picks by hand) into a wrong INC-02.1 route (``test_the_low_rows_stay_as_they_are``).

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``). Texts are synthetic, shaped like
the reported ticket (no person, no key). Offline, no DB. Red when reverted: each test below.
"""
from __future__ import annotations

from services.runtime.workforce_seed import load_pack
from services.tests.test_s1_w1_pack import _table, _w1_01_route

UC = "INC-02.3"
NEW_ROW = {"use_case": UC, "all_of": ["(?i)sai\\ (giao\\ di[ệe]n|k[íi]ch\\ th[ưu][ớo]c)"],
           "none_of": ["(?i)th[ôo]ng\\ s[ốo]"], "weight": 1, "project": "FADS"}
REPORTED = ("[AI TEST] Lỗi sai giao diện web FPTShop - Sai kích thước banner ||Link||https://fptshop.com.vn/||\n"
            "||banner||[https://fptshop.com.vn/collection/galaxy-z8-series]\nGiao tết đến nhà||\n"
            "|Mô tả|Banner trên đang bị sai kích thước trên web FPTShop|")
MINE = [REPORTED,
        "Lỗi sai giao diện trên web FPTShop",
        "Banner trang chủ bị sai kích thước",
        "loi sai giao dien web fptshop",                   # written without diacritics
        "Sai kich thuoc anh banner tren app"]
NEIGHBOURS = {  # sample texts of the use cases next door: same route as before #2764
    "Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán)": "INC-02.1",
    "Sai số tiền ở màn hình thanh toán trên Web FPTShop": "INC-02.1",
    "Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)": "INC-02.2",
    "Sai thông số kích thước màn hình trên trang sản phẩm": "INC-02.2",   # «thông số» stays INC-02.2
    "Vỡ giao diện trang chi tiết sản phẩm": UC,
    "Thay đổi khu vực shop 12345 trên DSMS": "SR-17.1",
    "Shop 58001 cần thay đổi khu vực": "SR-17.1",
}


def _rules() -> list:
    return _table(load_pack("ams-w1-ticket-coordination"), "ams_use_case_keywords")


def _before() -> list:
    return [r for r in _rules() if r != NEW_ROW]


def test_the_new_row_is_one_fads_row_that_excludes_thong_so():
    assert [r for r in _rules() if r == NEW_ROW] == [NEW_ROW]
    assert len(_before()) == len(_rules()) - 1
    assert _w1_01_route("Lỗi sai giao diện trên web", _rules(), project="TADS") != UC


def test_the_reported_ticket_routes_to_inc023():
    rules = _rules()
    for text in MINE:
        assert _w1_01_route(text, rules) == UC, text
    assert _w1_01_route(REPORTED, _before()) == ""              # the tie of run_2f4577b459a34e12


def test_the_neighbours_keep_their_route():
    rules, before = _rules(), _before()
    for text, want in NEIGHBOURS.items():
        assert _w1_01_route(text, rules) == _w1_01_route(text, before) == want, text


def test_the_low_rows_stay_blocked_per_spec():
    """#2764 kept SR-17.1 «shop» and INC-02.1 «FPTShop» tied at 0.25 (changing one alone routes tied tickets
    wrong); #2583 (keywords 1.39.0, spec OQ-1/D-1a after review !1163) blocks both instead — «shop» now
    needs a khu-vực context word (w 0.5) and «FPTShop» only counts in the «Web/App FPT Shop» form, so the
    reported ticket still ties (AMS picks) instead of sliding to INC-02.1."""
    rules = _rules()
    assert {"use_case": "SR-17.1", "all_of": ["(?i)shop",
            "(?i)(khu\\s+vực|tỉnh\\s+thành|ASM|RSM|phụ\\s+trách|vùng\\s+miền|DSMS)"],
            "none_of": [], "weight": 0.5, "project": ""} in rules
    assert {"use_case": "INC-02.1", "all_of": ["(?i)Web[/\\s-]?App\\s+FPT\\s*Shop\\b"],
            "none_of": [], "weight": 0.25, "project": "FADS"} in rules
