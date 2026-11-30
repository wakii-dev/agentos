"""#2389 — W1-01 recognises an INC-02.2 ticket (spec ams-inc-02-2-aegis AD-16, AD-10, R-12, T-5).

* ``ams_use_case_keywords`` 1.16.0 carries exactly the three FADS rows of AD-16 (owner OQ-10 (a): no exclusion
  rule; SR «chỉnh / cập nhật thông số» stays out; «CMS» / «thông tin» alone route nowhere).
* ``wf_ams_w1_01`` 1.62.0 lists ``wf_ams_inc_02_2`` in ``s07c_action.allowed_targets``; the dispatcher's
  hand-over keys ⊂ the target's inputs and the target requires nothing the dispatcher does not pass (#2323).
* The new rows do not take a ticket away from a neighbour (INC-02.1 / INC-02.3 / INC-04.x / SR-23.x).

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``), not a re-implementation.
``wf_ams_inc_02_2`` is ``published`` from 1.2.2 (owner 2026-11-25, spec AD-24) — a hand-over to a
non-published target is refused at run time (activities/handoff.py step 4); the pin is in test_s3_w4_pack.
Titles are synthetic, shaped like the anonymised AD-16 sample (no ticket key, no person). Offline, no DB.
"""
from __future__ import annotations

from services.runtime.workforce_seed import load_pack
from services.tests.test_s1_w1_pack import _table, _w1_01_route

UC = "INC-02.2"
WF = "wf_ams_inc_02_2"
TS = "(?i)th[ôo]ng\\ s[ốo]"
AD26 = [
    {"use_case": UC, "all_of": ["(?i)(sai|thi[ếe]u|l[ỗo]i|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)\\ "
                                "th[ôo]ng\\ (tin|s[ốo])\\ (s[ảa]n\\ ph[ẩa]m|k[ỹy]\\ thu[ậa]t)"],
     "none_of": [], "weight": 1, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)(sai|thi[ếe]u|l[ỗo]i|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)",
                                "(?i)(th[ôo]ng\\ s[ốo]|th[ôo]ng\\ tin\\ s[ảa]n\\ ph[ẩa]m)"],
     "none_of": [], "weight": 1, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)(\\bweb\\b|\\bapp\\b|\\bdetail\\b|chi\\ ti[ếe]t\\ s[ảa]n\\ ph[ẩa]m|"
                                "trang\\ s[ảa]n\\ ph[ẩa]m)",
                                "(?i)(th[ôo]ng\\ s[ốo]|th[ôo]ng\\ tin\\ (chi\\ ti[ếe]t|s[ảa]n\\ ph[ẩa]m|"
                                "k[ỹy]\\ thu[ậa]t)|(sai|thi[ếe]u|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)"
                                "\\ th[ôo]ng\\ tin)"],
     "none_of": [], "weight": 0.5, "project": "FADS"},
]

MINE = [  # the sheet / AD-16 / AD-26 Incident shapes (with & without diacritics, plus tie-break with hình ảnh)
    "Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)",
    "Web không hiển thị thông số kỹ thuật của sản phẩm",
    "Sai thông số trên trang sản phẩm",
    "Trang chi tiết sản phẩm thiếu thông số",
    "Thiếu thông số kỹ thuật điện thoại mới",
    "App hiển thị sai thông số RAM",
    "Sai thông số hình ảnh sản phẩm",
    "sai thong so hinh anh san pham",
    "Sai thong so hình ảnh sản phẩm",
    "Chi tiết sản phẩm sai thông tin sản phẩm",
    "Web FPTShop lỗi chi tiết sản phẩm bị thiếu thông tin",
    "Sai thông tin sản phẩm, hình ảnh sản phẩm hiển thị khác mô tả",
]
PURE_UI_023 = [
    "Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout)",
    "Lỗi font chữ và cỡ chữ trên trang sản phẩm",
    "Vỡ giao diện trang chi tiết sản phẩm",
    "Căn lề bị lệch, sai màu nền nút mua hàng trên web",
    "hình ảnh sản phẩm bị lỗi trên web",
]
NOT_MINE = [  # SR «chỉnh / cập nhật thông số», generic words — AD-16 / AD-26 route none of them here
    "Nhờ cập nhật thông số sản phẩm",
    "Chỉnh sửa thông số kỹ thuật cho SKU mới",
    "thông tin sản phẩm",
    "CMS lỗi",
]
NEIGHBOURS = [  # ticket texts of other use cases: the route must be the same as before the INC-02.2 rows
    "Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán)",
    "Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout)",
    "hình ảnh sản phẩm bị lỗi trên web",
    "lệch padding trên trang sản phẩm",
    "Lỗi UI ở trang chi tiết",
    "kiểm tra đơn hàng giúp em, log thao tác của đơn",
    "không áp được khuyến mãi trên web",
    "hoá đơn điện tử chưa xuất",
]

def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")

def _rules() -> list:
    return _table(_w1(), "ams_use_case_keywords")

def test_the_keyword_rows_are_exactly_the_three_ad16_rows():
    w1 = _w1()
    table = next(t for t in w1["tables"] if t["name"] == "ams_use_case_keywords")
    assert table["version"] == "1.25.0"  # #2321: + the five INC-02.1 FADS rows (1.25.0)
    assert [r for r in table["rows"] if r["use_case"] == UC] == AD26
    joined = " ".join(p for r in AD26 for p in r["all_of"])
    assert "CMS" not in joined                                   # AD-16: never «CMS» alone

def test_inc022_ticket_texts_route_to_inc022_only_in_fads():
    rules = _rules()
    for text in MINE:
        assert _w1_01_route(text, rules) == UC, text
    for text in PURE_UI_023:
        assert _w1_01_route(text, rules) == "INC-02.3", text
    for text in NOT_MINE:
        assert _w1_01_route(text, rules) != UC, text
    # the rows are FADS-only: the same text in another project scores no INC-02.2 row
    assert {r["project"] for r in rules if r["use_case"] == UC} == {"FADS"}

def test_the_new_rows_do_not_take_a_neighbours_ticket():
    rules = _rules()
    without = [r for r in rules if r["use_case"] != UC]
    for text in NEIGHBOURS:
        got = _w1_01_route(text, rules)
        assert got == _w1_01_route(text, without) != UC, text
    # INC-02.3 has 6 UI rows (5 sheet + 1 pure UI font/cỡ chữ/căn lề/vỡ giao diện/màu); all exclude «thông số»
    inc023 = [r for r in rules if r["use_case"] == "INC-02.3"]
    assert len(inc023) == 6 and all(TS in (r.get("none_of") or []) for r in inc023)
    assert len([r for r in rules if r["use_case"] == "INC-02.1"]) == 5  # #2321 T-9 (AD-14)
    assert not [r for r in rules if r["use_case"].startswith("INC-04")]

def test_the_dispatcher_may_hand_over_to_inc022_and_its_contract_holds():
    w1 = _w1()
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.82.0"  # #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2389: W1-01 1.72.0 (ams_use_case_keywords 1.18.0, AD-26); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm)
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert WF in dispatch["allowed_targets"]
    assert len(dispatch["allowed_targets"]) == len(set(dispatch["allowed_targets"]))
    assert "product_ref" not in dispatch["handoff_inputs"]      # not widened for 50 other targets
    me = next(w for w in load_pack("ams-w4-channel-integration-check")["workflows"] if w["id"] == WF)
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))
    assert {n for n, i in declared.items() if i.get("required")} <= passed
    extra = [i for i in me["definition"]["inputs"] if i["name"] not in ("issue_key", "project_key",
                                                                         "issue_type", "product_ref", "sku", "pl")]
    assert extra and all(i.get("handoff_only") and not i["required"] and i.get("advanced") for i in extra)
    assert me["version"] == "1.2.6"  # 1.2.2 = published (AD-24), 1.2.3 = AD-25, 1.2.4 = AD-27, 1.2.5/1.2.6 = AD-28; inputs as 1.2.1
