"""#2321 T-9 — W1-01 recognises an INC-02.1 ticket and may hand it over (spec ams-inc-02-1-aegis R-13, AD-5, AD-14).

* ``ams_use_case_keywords`` carries exactly the five FADS rows of AD-14 for INC-02.1 (one phrase of weight 1,
  four auxiliary phrases of 0.25); the rows are FADS-only.
* ``wf_ams_w1_01`` lists ``wf_ams_inc_02_1`` in ``s07c_action.allowed_targets`` (it is published now: a hand-over
  reaches only a published workflow, activities/handoff.py step 4); the dispatcher passes every input the
  target requires and nothing the target does not declare (#2323).
* The new rows take no ticket away from a neighbour: INC-02.2 / INC-02.3 / INC-03.1 sample tickets route
  exactly as they did without the INC-02.1 rows.

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``), not a re-implementation.
Titles are synthetic (no ticket key, no person). Offline, no DB.
"""
from __future__ import annotations

from services.runtime.workforce_seed import load_pack
from services.tests.test_s1_w1_pack import _table, _w1_01_route

UC = "INC-02.1"
WF = "wf_ams_inc_02_1"
AD14 = [
    {"use_case": UC, "all_of": ["(?i)sai\\ số\\ tiền|không\\ add\\ được\\ (KM|khuyến\\ mãi)|l[ỗo]i\\ thanh\\ toán"],
     "none_of": [], "weight": 1, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)gi[ỏo]\\ hàng"], "none_of": [], "weight": 0.25, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)khuyến\\ mãi|\\bKM\\b"], "none_of": [], "weight": 0.25, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)thanh\\ toán"], "none_of": [], "weight": 0.25, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)Web[/\\s-]?App\\s+FPT\\s*Shop\\b"],  # #2583: «Web/App FPT Shop» form only
     "none_of": [], "weight": 0.25, "project": "FADS"},
]

MINE = [  # the sheet title of the use case + the shapes of the three complaints it names
    "Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán, "
    "không add được KM, lỗi thanh toán)",
    "Giỏ hàng không add được KM, số tiền thanh toán sai",
    "Sai số tiền ở màn hình thanh toán trên Web FPTShop",
    "Lỗi thanh toán khi đặt hàng trên app",
    "Không add được khuyến mãi vào giỏ hàng",
    "gio hang khong add duoc KM",                     # written without diacritics (kw_plain path)
]
NEIGHBOURS = [  # sample tickets of other use cases: same route as before the INC-02.1 rows
    "Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout)",
    "hình ảnh sản phẩm bị lỗi trên web",
    "lệch padding trên trang sản phẩm",
    "Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)",
    "Trang chi tiết sản phẩm thiếu thông số",
    "App hiển thị sai thông số RAM",
    "TTOL thanh toán online chưa đẩy đơn về shop",
    "chuyển khoản không ghi nhận tiền",
    "kiểm tra đơn hàng giúp em, log thao tác của đơn",
    "hoá đơn điện tử chưa xuất",
]


def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")


def _rules() -> list:
    return _table(_w1(), "ams_use_case_keywords")


def test_the_keyword_rows_are_exactly_the_five_ad14_rows_and_fads_only():
    table = next(t for t in _w1()["tables"] if t["name"] == "ams_use_case_keywords")
    assert table["version"] == "1.52.0"
    assert [r for r in table["rows"] if r["use_case"] == UC] == AD14
    assert {r["project"] for r in table["rows"] if r["use_case"] == UC} == {"FADS"}


def test_inc021_ticket_texts_route_to_inc021():
    rules = _rules()
    for text in MINE:
        assert _w1_01_route(text, rules) == UC, text


def test_the_new_rows_do_not_take_a_neighbours_ticket():
    rules = _rules()
    without = [r for r in rules if r["use_case"] != UC]
    for text in NEIGHBOURS:
        got = _w1_01_route(text, rules)
        assert got == _w1_01_route(text, without) != UC, text
    # the neighbours kept their rows
    assert len([r for r in rules if r["use_case"] == "INC-02.3"]) == 16  # #2764: + «sai giao diện / kích thước»; #2803: + 7 UI rows; #3371: + «vỡ / lỗi ảnh», «thumbnail»
    assert len([r for r in rules if r["use_case"] == "INC-02.2"]) == 3


def test_one_auxiliary_phrase_alone_routes_to_inc021_in_fads_ad14_side_effect():
    """AD-14 gives four auxiliary phrases 0.25 each and no other use case scores them, so a FADS text with ONLY one
    of them («giỏ hàng», «khuyến mãi», «thanh toán», «FPTShop») and no stronger row of a neighbour routes to
    INC-02.1. Documented, not endorsed: raise it with the owner before widening AD-14 (see #2321 report)."""
    rules = _rules()
    assert _w1_01_route("lỗi layout giỏ hàng", rules) == UC        # the case #2321 changed in test_s3_w4_inc02_3.py
    assert _w1_01_route("xem lại khuyến mãi", rules) != UC          # SR-23.2's own «khuyến mãi» row scores higher
    # a strong row of a neighbour still wins
    assert _w1_01_route("TTOL thanh toán online chưa đẩy đơn về shop", rules) != UC


def test_the_rows_are_red_when_removed():
    """Without the five rows the INC-02.1 ticket texts route nowhere near INC-02.1 (the test above is not vacuous)."""
    without = [r for r in _rules() if r["use_case"] != UC]
    assert all(_w1_01_route(text, without) != UC for text in MINE)


def test_the_dispatcher_may_hand_over_to_inc021_and_its_contract_holds():
    w1 = _w1()
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.172.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert WF in dispatch["allowed_targets"]
    assert len(dispatch["allowed_targets"]) == len(set(dispatch["allowed_targets"]))
    me = next(w for w in load_pack("ams-w4-channel-integration-check")["workflows"] if w["id"] == WF)
    assert me["status"] == "published" and me["version"] == "1.7.3"  # #3204 hiển thị (1.7.1 cờ tắt, 1.7.2 cờ ở s00b, 1.7.3 cờ chặn s00h); 1.6.2 #3188 chưa thu tiền; 1.6.1 #3183; 1.5.3 #3043 greeting; #3037; #3024
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))      # else refused at run time
    assert {n for n, i in declared.items() if i.get("required")} <= passed
    own = ("issue_key", "project_key", "issue_type", "product_ref", "promotion_code", "order_or_payment_code",
           "sku", "order_code", "pl", "as_of")                          # the use case's own inputs (spec §Design)
    extra = [i for i in me["definition"]["inputs"] if i["name"] not in own]
    assert extra and all(i.get("handoff_only") and not i["required"] and i.get("advanced") for i in extra)
    assert all(not declared[n].get("handoff_only") for n in own)


def test_the_route_row_and_the_fields_row_stay():
    tables = {t["name"]: t for t in _w1()["tables"]}
    assert {"use_case": UC, "workflow_id": WF, "needs_confirmation": 0, "concludes": False} in tables["ams_use_case_routes"]["rows"]
    assert [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == UC] == [
        {"project": "FADS", "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True,
         "monitor_ams_required": False}]
