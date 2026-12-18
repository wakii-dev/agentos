"""#2536 T-5 — W1-01 recognises an INC-24.1 ticket and may hand it over (spec ams-inc-24-1-aegis R-13, §Design
«Dòng W1 đề xuất», review F6).

* ``ams_use_case_routes`` / ``ams_use_case_keywords`` / ``ams_use_case_fields`` carry exactly the §Design rows of
  INC-24.1 (two TADS keyword rows: «phân công» + «sale ecom» weight 2, «phân công» + «đã thanh toán / đẩy COD /
  hoàn tất» weight 1, both ``none_of`` «tư vấn» and «không / chưa / ko / k (tự (động)) (được) phân công» — INC-24.02).
* ``wf_ams_w1_01`` lists ``wf_ams_inc_24_1`` in ``s07c_action.allowed_targets`` (published); the dispatcher
  passes every input the target requires and nothing it does not declare.
* The new rows take no ticket away from a neighbour (INC-03.1 TTOL, INC-14.1 «hoàn tất đơn», INC-01.1 «COD») and
  an INC-24.02 ticket (đơn chưa / không được phân công) does not route to INC-24.1.

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``), not a re-implementation.
Texts are synthetic (no ticket key, no person). Offline, no DB. The golden W1-01 cases ``route_inc241_*`` /
``route_inc2402_*`` / ``route_inc141_complete_order_*`` / ``route_inc011_cod_*`` run the same rows end to end.
"""
from __future__ import annotations

from services.runtime.workforce_seed import load_pack
from services.tests.test_s1_w1_pack import _table, _w1_01_route

UC, WF, PROJECT = "INC-24.1", "wf_ams_inc_24_1", "TADS"
NONE_OF = ["(?i)tư\\s+vấn", "(?i)(?<![^\\W_])(không|chưa|ko|k)\\s+((tự\\s+(động\\s+)?)|(được\\s+)|(thấy\\s+)|(có\\s+)|(hệ\\s+thống\\s+))*phân\\s+công"]
KEYWORDS = [
    {"use_case": UC, "all_of": ["(?i)phân\\s+công", "(?i)sale\\s*-?\\s*ecom"], "none_of": NONE_OF, "weight": 2,
     "project": PROJECT, "image": ""},
    {"use_case": UC, "all_of": ["(?i)phân\\s+công", "(?i)đã\\s+thanh\\s+toán|đẩy\\s+COD|hoàn\\s+tất"],
     "none_of": NONE_OF, "weight": 1, "project": PROJECT, "image": ""},
    # Retest TADS-68621: «TTOL thành công đã đẩy shop vẫn phân công cho sale» (no «sale ecom», no «đã thanh toán»)
    # tied INC-03.1 / INC-03.2 on «TTOL» alone / Retest TADS-68621: hoà INC-03.1 / INC-03.2 chỉ vì «TTOL»
    {"use_case": UC, "all_of": ["(?i)phân\\s+công\\s+((cho|về)\\s+)?sale",
                                "(?i)TTOL\\s+thành\\s+công|thanh\\s+toán\\s+(online\\s+)?thành\\s+công|đã\\s+đẩy\\s+(đơn|shop)"],
     "none_of": NONE_OF, "weight": 2, "project": PROJECT, "image": ""},
]
# Synthetic copy of the TADS-68621 wording (summary + steps, no order code, no person)
# Bản synthetic cách viết TADS-68621 (tiêu đề + các bước, không mã đơn, không tên người)
TTOL_PUSHED = ("[RSA ecom] Đơn TTOL thành công đã đẩy shop vẫn phân công cho sale "
               "|Nền tảng/thiết bị có lỗi: |RSA Ecom| Thời gian đẩy đơn: 10:28 Thời gian phân công cho sale: 10:40 "
               "Đơn hàng TTOL thành công đã đẩy shop vẫn phân công cho sale")
# INC-03.1 / INC-03.2 sample tickets and the use case they must keep / Ticket mẫu INC-03.x và UC phải giữ
INC_03 = [
    ("Đơn TTOL thanh toán online chưa đẩy đơn về shop", "INC-03.1"),
    ("Đơn TTOL đã đẩy shop nhưng chưa ghi nhận tiền", "INC-03.1"),  # «đã đẩy shop» without «phân công»
    ("Đơn TTOL thành công nhưng chưa đẩy shop", "INC-03.1"),
    ("Đơn TTOL chuyển khoản có voucher chưa đẩy đơn về shop", "INC-03.2"),
]
ROUTE = {"use_case": UC, "needs_confirmation": 0, "workflow_id": WF, "concludes": True}
FIELDS = {"project": PROJECT, "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True,
          "monitor_ams_required": True,  # MR !1653 (chủ chọn A 18/12): AMS chọn Monitor ở lần duyệt đầu; epic waits for OQ-8
          "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}  # #2991 resync: ack_comment (#2841), required_in_use_case (#2798)

MINE = [  # the complaint of the use case, in the shapes the sheet names (paid online / pushed COD / completed)
    "Đơn ecom đã thanh toán online nhưng vẫn phân công về sale ecom",
    "Đơn đã đẩy COD về shop vẫn phân công cho sale-ecom xử lý",
    "Đơn hoàn tất rồi mà màn Quản lý phân công vẫn giao sale ecom",
    "Đơn đã thanh toán vẫn bị phân công lại",
    "Don da thanh toan van phan cong sale ecom",  # written without diacritics (kw_plain path)
    "Đơn TTOL đã thanh toán online vẫn phân công sale ecom",  # F6: 3 against INC-03.1's 2, no tie
    TTOL_PUSHED,  # retest TADS-68621: 2 against INC-03.1 / INC-03.2's 1
    "Don TTOL thanh cong da day shop van phan cong cho sale",  # same, without diacritics (kw_plain path)
    "Đơn thanh toán online thành công vẫn phân công về sale",
]
INC_24_02 = [  # đơn chưa / không được phân công (INC-24.02), with or without «tư vấn»
    "Đơn ecom chưa được phân công cho sale ecom",
    "Đơn ecom không tự phân công về sale ecom",
    "Đơn ecom không phân công sale ecom",
    "Đơn ecom không được tự phân công về sale ecom",
    "Đơn ecom chưa tự động phân công sale ecom",
    "Đơn ecom ko phân công sale ecom",
    "Đơn ecom k phân công sale ecom",
    "Đơn cần tư vấn đã thanh toán nhưng phân công sale ecom",
    # review !1387: INC-24.02 phrasings the «phân công cho sale» row must not take
    # / cách viết INC-24.02 mà dòng «phân công cho sale» không được lấy
    "Đơn đã đẩy shop nhưng không thấy phân công cho sale",
    "Đơn TTOL đã đẩy shop nhưng chưa có phân công cho sale",
    "Đơn đã đẩy đơn nhưng chưa được hệ thống phân công cho sale",
]
NEIGHBOURS = [  # sample tickets of other use cases: same route as before the INC-24.1 rows
    "Đơn TTOL thanh toán online chưa đẩy đơn về shop",
    "Hoàn tất đơn báo Thanh toán không thành công! Vui lòng thử lại",
    "Đơn COD thiếu phiếu thu trên báo cáo quỹ",
    "Hoàn tất đơn bị lỗi",
    "chuyển khoản không ghi nhận tiền",
]


def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")


def _rules() -> list:
    return _table(_w1(), "ams_use_case_keywords")


def _without(rules: list) -> list:
    return [r for r in rules if r["use_case"] != UC]


def test_the_three_tables_carry_exactly_the_design_rows():
    tables = {t["name"]: t for t in _w1()["tables"]}
    assert {n: tables[n]["version"] for n in ("ams_use_case_routes", "ams_use_case_keywords",
                                               "ams_use_case_fields")} == {
        "ams_use_case_routes": "1.25.1", "ams_use_case_keywords": "1.52.0", "ams_use_case_fields": "1.63.0"}  # #2977 resync: keywords 1.43.0 (#2909), fields 1.53.0 (#2746/#2798/#2841); INC-12.4 Nháp 12; #2579 INC-12.2
    assert [r for r in tables["ams_use_case_routes"]["rows"] if r["use_case"] == UC] == [ROUTE]
    assert [r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == UC] == KEYWORDS
    assert [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == UC] == [FIELDS]


def test_inc241_ticket_texts_route_to_inc241_on_tads_only():
    rules = _rules()
    for text in MINE:
        assert _w1_01_route(text, rules, project=PROJECT) == UC, text
        assert _w1_01_route(text, rules, project="FADS") != UC, text  # the rows are TADS-only


def test_an_inc2402_ticket_is_not_inc241():
    rules = _rules()
    for text in INC_24_02:
        assert _w1_01_route(text, rules, project=PROJECT) != UC, text


def test_the_new_rows_do_not_take_a_neighbours_ticket():
    rules = _rules()
    for text in NEIGHBOURS:
        got = _w1_01_route(text, rules, project=PROJECT)
        assert got == _w1_01_route(text, _without(rules), project=PROJECT) != UC, text


def test_inc03_sample_tickets_keep_their_use_case():
    """INC-03.1 / INC-03.2 tickets (TTOL not pushed to shop, with / without voucher) are not pulled into INC-24.1
    by the «đã đẩy shop / phân công cho sale» row / Ticket INC-03.x không bị kéo sang INC-24.1."""
    rules = _rules()
    for text, want in INC_03:
        assert _w1_01_route(text, rules, project=PROJECT) == want, text
        assert _w1_01_route(text, _without(rules), project=PROJECT) == want, text


def test_the_ttol_pushed_row_is_what_routes_tads_68621():
    """Without the third row the TADS-68621 wording ties INC-03.1 / INC-03.2 again (not INC-24.1)
    / Bỏ dòng thứ ba thì cách viết TADS-68621 lại hoà INC-03.1 / INC-03.2."""
    rules = _rules()
    third = KEYWORDS[2]
    assert third in rules
    assert _w1_01_route(TTOL_PUSHED, [r for r in rules if r != third], project=PROJECT) != UC


def test_the_rows_are_red_when_removed():
    """Without the two rows no INC-24.1 text routes to INC-24.1 (the tests above are not vacuous); without the
    ``none_of`` column an INC-24.02 text would."""
    rules = _rules()
    assert all(_w1_01_route(text, _without(rules), project=PROJECT) != UC for text in MINE)
    loose = _without(rules) + [{**r, "none_of": []} for r in KEYWORDS]
    assert _w1_01_route(INC_24_02[0], loose, project=PROJECT) == UC


def test_the_dispatcher_may_hand_over_to_inc241_and_its_contract_holds():
    w1 = _w1()
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.172.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert WF in dispatch["allowed_targets"]
    assert len(dispatch["allowed_targets"]) == len(set(dispatch["allowed_targets"]))
    me = next(w for w in load_pack("ams-w2-order-payment-investigation")["workflows"] if w["id"] == WF)
    assert me["status"] == "published"
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))  # else refused at run time
    assert {n for n, i in declared.items() if i.get("required")} <= passed


def test_a_monitor_outside_ams_monitors_is_chosen_on_w1_02_first():
    """MR !1653: dòng INC-24.1 bật monitor_ams_required ⇒ W1-01 chỉ chuyển INC-24.1 khi Monitor của
    ticket thuộc ams_monitors; ngoài danh sách ⇒ không chạy use case, W1-02 để AMS chọn Monitor ngay
    ở lần duyệt đầu. Red when the row is flipped back (Monitor ngoài danh sách đi thẳng vào use case)."""
    from services.tests.test_ams_2332_monitor_gate_by_route import _fields, _guard, _routes, _tables, _vars

    route = _routes()[UC]
    ams = _tables()["ams_monitors"][0]["username"]
    outside = _fields(UC, route, monitor="not.an.ams.monitor", project=PROJECT)
    assert (outside["monitor_ams_required"], outside["monitor"]) == (True, "")
    assert (_guard("s07e_fields_handoff", _vars(outside, route)),
            _guard("s07c_action", _vars(outside, route))) == (True, False)
    inside = _fields(UC, route, monitor=ams, project=PROJECT)
    assert inside["monitor"] == ams
    assert _guard("s07c_action", _vars(inside, route)) is True
