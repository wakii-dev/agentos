"""#2025 (spec ams-inc-06-1) — INC-06.1 2.0.0 «Lệch trạng thái giao hàng ĐH ↔ NVC», offline, no DB.

* Moved from W4 (1.0.3, mock rsa-by-project + replay_web) to W2 as a hand-written fragment; Long Châu only, read-only;
  every aegis lookup (``lc-rsa-order-read``, ``lc-shipment-read``) as the chosen Monitor (``item_actor_sso`` +
  ``for_each.actor_from``); the Monitor step comes from the shared block ``ams_monitor_chosen`` (#2303).
* RSA ``getOrderHistory.shipment`` gives the delivery status RSA SHOWS (``statusCodeCurrent``) and the ``planningId``;
  ``getShipmentBooking(planningId)`` gives the booking shipment holds. Exactly one state per order: read_failed /
  order_not_found / no_shipment / shipment_missing / rsa_shipment_mismatch / carrier_unverified (Long Châu Delivery is off
  at aegis, so RSA = shipment cannot be called «all match»).
* Mismatches go to Bước 5 with no PL / team in the table yet (spec OQ-2: AMS picks on the W1-02 card, a typed PL wins).
* #2499 (2.3.0, luật AMS duyệt 23/11/2026, aegis !388): RSA's delivery status is also compared with the CARRIER's own
  status (``lc-carrier-read.getCarrierDelivery`` as the Monitor; carrier → IntegrationProviderId in
  ``ams_carrier_providers``; both sides folded to a phase by ``ams_delivery_status_phase``). carrier_unverified is gone:
  carrier_mismatch / rsa_shipment_mismatch / shipment_missing ⇒ PL1.1 team shipment; carrier_unreadable ⇒ back to the
  Monitor (assignee = Monitor, confirmed false); carrier_match ⇒ reply to the reporter (reply_result / reply_cause).

Red when reverted: each test below (the golden pins the run-level behaviour).
"""
from __future__ import annotations

import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W4 = PACKS / "ams-w4-channel-integration-check.json"
FRAGMENT = PACKS / "authoring" / "fragments" / "wf_ams_inc_06_1.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_inc_06_1"
STEPS = {
    "s00a_jira_get_issue": ("mcp_jira_jira_get_issue", "1.0.3"),
    "ib_monitor_email": ("mcp_jira_jira_get_user_access", "1.0.2"),  # block ams_monitor_chosen (#2303)
    "s00b_ticket_facts": ("column_derive", "1.0.1"),
    "s01a_get_order_history": ("mcp_lc_rsa_order_read_get_order_history", "1.0.0"),
    "s01b_order_facts": ("column_derive", "1.0.1"),
    "s02a_get_shipment_booking": ("mcp_lc_shipment_read_get_shipment_booking", "1.0.0"),
    "s02h_get_old_bookings": ("mcp_lc_shipment_read_get_shipment_booking", "1.0.0"),  # #2795 lịch sử book NVC
    "s02c_carrier_lookup": ("column_derive", "1.0.1"),
    "s02d_get_carrier_delivery": ("mcp_lc_carrier_status_read_get_carrier_delivery_status", "1.0.0"),
    "s02g_get_lcd_delivery": ("mcp_lc_delivery_read_get_lcd_delivery", "1.0.0"),  # #2656
    "s02b_compare_facts": ("column_derive", "1.0.1"),
    "s02e_evidence_rows": ("column_derive", "1.0.1"),  # #2683: ảnh so sánh RSA ↔ vận đơn ↔ hãng
    "s02f_delivery_evidence": ("table_evidence_image", "1.1.0"),  # #2683
    "s02i_booking_history": ("column_derive", "1.0.1"),  # #2795
    "s02j_history_evidence": ("table_evidence_image", "1.1.0"),  # #2795
    "s03a_detect": ("rule_table_decision", "1.1.0"),
    "s03b_conclusion": ("table_lookup", "1.0.0"),
    "s03c_ticket_text": ("column_derive", "1.0.1"),
    "s03d_handoff": ("workflow_handoff", "1.3.0"),
}
STATES = ["read_failed", "order_not_found", "no_shipment", "shipment_missing", "rsa_shipment_mismatch",
          "carrier_mismatch", "carrier_unreadable", "carrier_match"]  # #2499: carrier_unverified split in three; #2417: no order_shipment_mismatch


def _pack(path: Path = W2) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def test_moved_to_w2_as_the_fragment_on_the_monitor_block_long_chau_only_read_only():
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    wf = _wf(pack)
    assert wf["version"] == "2.11.0" and wf["status"] == "published"  # 2.10.0: «Dear {assignee}…» + Epic TADS-47652, NVC chưa đọc được ⇒ dự án (#2807); 2.9.0: lịch sử book NVC (#2795); 2.8.1: câu kết luận bỏ «⇒ chuyển PL1.1» (#2791); 2.7.1: chữ ảnh bằng chứng không nêu tên hệ thống (#2752); 2.7.0: comment Jira ngắn — kết luận đầu, bảng một dòng mỗi đơn, skip_narrative (#2768); 2.6.0: ảnh so sánh đính kèm Jira (#2683); 2.5.0: LCD đọc trực tiếp lcd-service lc-delivery-read (#2656); 2.4.1: deliveryId khác RSA ⇒ chưa đọc được; 2.4.0: carrier read qua BE Helpdesk lc-carrier-status-read theo mã đơn (NTSALES-7089); 2.3.0: carrier compare (#2499); 2.2.0: order_shipment_mismatch removed (#2417); #2367 (code in name); #2414: + order_shipment_mismatch; 2.0.1: #2334/#2335
    frag = json.loads(FRAGMENT.read_text("utf-8"))
    assert frag["include_blocks"][0]["block"] == "ams_monitor_chosen"
    assert "ib_monitor_email" not in [s["id"] for s in frag["workflow"]["definition"]["steps"]]  # the block, not a copy
    assert all(w["id"] != WF for w in _pack(W4)["workflows"])
    assert "workflow:" + WF in pack["intent_labels"] and pack_v2.workflow_scope(pack, WF) == ["long_chau"]
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-carrier-status-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso",
        "lc-delivery-read": "item_actor_sso",  # #2656 LCD
        "lc-shipment-read": "item_actor_sso"}
    for key, tool in (("lc-shipment-read", "getShipmentBooking"), ("lc-carrier-status-read", "getCarrierDeliveryStatus"),
                      ("lc-carrier-read", "getCarrierDelivery")):  # lc-carrier-read stays in the pack until PROD
        server = next(s for s in pack["mcp_servers"] if s["server_key"] == key)
        assert (server["allow_tools"], server["delegation_level"], server["token_strategy"]) == ([tool], "L0", "user")
    steps = _steps()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"]) for sid, s in steps.items()} == STEPS
    assert "ib_monitor_email" in steps["s00b_ticket_facts"]["depends_on"]
    for sid in ("s01a_get_order_history", "s02a_get_shipment_booking", "s02d_get_carrier_delivery", "s02g_get_lcd_delivery"):
        fe = steps[sid]["for_each"]
        assert (fe["actor_from"], fe["max_items"], fe["on_item_error"]) == ("${lookup.monitor_email}", 10, "continue"), sid
    body = json.dumps(wf, ensure_ascii=False)
    for old in ("rsa-by-project", "replay_web", "getOrderShipment", "wf_ams_w1_04"):  # lc-delivery-read is back (#2656)
        assert old not in body, old


def test_one_state_per_order_and_one_rule_per_state():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == STATES
    assert all(r["conditions"] == [{"column": "state", "op": "==", "value": r["id"]}] for r in rules)
    assert [r["id"] for r in rules if "Bước 5: PL1.1, team Shipment" in r["reason"]] == [
        "shipment_missing", "rsa_shipment_mismatch", "carrier_mismatch", "carrier_unreadable", "carrier_match"]  # #2774: a match goes too; #2807: NVC chưa đọc được cũng chuyển dự án
    assert [r["id"] for r in rules if "Monitor kiểm tay trên portal" in r["reason"]] == []
    assert [r["id"] for r in rules if "Bước 8: phản hồi người báo" in r["reason"]] == []  # #2774 (TADS-68356)


def test_mismatches_go_to_pl1_1_team_shipment_and_a_match_replies_to_the_reporter():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.64.0"  # 1.59.0: INC-26.01 epic TADS-2610 (#2681); 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334)
    rows = [r for r in table["rows"] if r["use_case"] == "INC-06.1"]
    assert [(r["conclusion"], r["pl"], r["team"]) for r in rows] == [
        ("rsa_shipment_mismatch", "PL1.1", "shipment"), ("shipment_missing", "PL1.1", "shipment"),
        ("carrier_mismatch", "PL1.1", "shipment"), ("carrier_unreadable", "PL1.1", "shipment"),
        ("carrier_match", "PL1.1", "shipment")]  # #2774: lệch lúc báo; #2807 (TADS-68433): NVC chưa đọc được
    assert {r["epic"] for r in rows} == {"TADS-47652"}  # #2807: Epic gán cứng, AMS sửa được trên thẻ
    match = rows[-1]
    assert match["requester_reply_result"] and match["requester_reply_cause"]
    assert _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["pl_rank"] == [
        "carrier_mismatch", "rsa_shipment_mismatch", "shipment_missing", "carrier_unreadable"]
    team = next(t for t in _pack(PACKS / "ams-w1-ticket-coordination.json")["tables"] if t["name"] == "ams_team_pic")
    assert ("TADS", "shipment", "DungDV18") in {(r["project"], r["team"], r["assignee"]) for r in team["rows"]}


def test_one_hand_off_to_w1_02_single_card_with_the_chosen_monitor():
    hand = _steps()["s03d_handoff"]["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["single_card"] is True
    assert hand["handoff_inputs"]["monitor"] == "${monitor}"
    for key in ("confirmed", "reply_result", "reply_cause"):  # #2499: Monitor branch + reply branch
        assert hand["handoff_inputs"][key] == "${s03c_ticket_text.rows_derived.0.%s?}" % (
            "handoff_confirmed" if key == "confirmed" else key)
        assert key in hand["business_keys"]


def test_the_golden_is_green_and_its_broken_twin_is_red(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    workflows = compile_workflows(_pack(), "long_chau")
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path / "ok", workflows, tenant="long_chau")
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    code, _, _ = run_golden(GOLDEN / f"{WF}_broken.jsonl", tmp_path / "broken", workflows, tenant="long_chau")
    assert code == 1


def test_the_golden_is_red_when_the_status_compare_is_dropped(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s02b_compare_facts")
    facts = next(d for d in step["params"]["derivations"] if d["as"] == "facts")
    facts["expr"] = facts["expr"].replace("!= o['rsa_code']", "== '__never__'")
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    assert {"b_rsa_behind", "c_rsa_ahead"} <= {c["id"] for c in scores["cases"] if not c["strict"]}



def test_an_lcd_order_still_on_the_road_is_not_a_mismatch():
    """#2417 (E2E TADS-67485, run_3b4260cc01e24236): RSA Completed + shipment inDelivered is the normal LCD flow (the shop
    completes, then the driver delivers) — #2414 called it a mismatch. The golden case k pins «khớp» (Bước 8)."""
    body = json.dumps(_wf(), ensure_ascii=False)
    assert "order_shipment_mismatch" not in body and "order_ship_ok" not in body
    case = next(json.loads(line) for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
                if json.loads(line).get("id") == "k_completed_in_delivery")
    # #2656: LCD is read directly at lcd-service (atHome = still on the road) ⇒ «khớp» with RSA inDelivered (Bước 8);
    # before (#2499) LCD was not read at all and went back to the Monitor
    assert case["expect"]["decisions"]["outputs.s03a_detect.decisions.0.check_id"] == "carrier_match"


def test_the_carrier_tables_come_from_the_shipment_sources():
    """#2499: IntegrationProviderId = appsettings CI / UAT of shipment-execution-api + shipment-webhook-api; carrier codes =
    lc-cart CarrierName; detail_read = the clients with a detail-order handler in shipment-integration-api."""
    tables = {t["name"]: t for t in _pack()["tables"]}
    prov = {r["provider"]: r for r in tables["ams_carrier_providers"]["rows"]}
    assert {p: (r["carrier_code"], r["detail_read"]) for p, r in prov.items()} == {
        "grab": ("1", 1), "vnpost": ("2", 1), "viettelpost": ("3", 0), "ahamove": ("4", 1), "ghn": ("5", 1),
        "lcd": ("6", 0), "xanhsm": ("12", 1)}  # shipment EnumCarrier XanhSM = 12
    assert prov["ghn"]["provider_id"] == "84BDA175-05A9-4AC1-93E6-A7CB0FE081B0"
    phases = tables["ams_delivery_status_phase"]["rows"]
    rsa = {r["status"]: r["phase"] for r in phases if r["source"] == "rsa"}
    assert rsa == {"CREATED": "progress", "CONFIRMED": "progress", "PICKING": "progress", "INDELIVERED": "progress",
                   "DELIVERED": "delivered", "CANCELED": "canceled", "INRETURN": "return", "RETURN": "return"}
    # review #2499: shipment maps Ahamove FAILED to return / inReturn itself ⇒ one «return» phase (no false
    # mismatch); GHN retries after DELIVERY_FAIL ⇒ still in progress
    car = {(r["source"], r["status"], r["sub_status"]): r["phase"] for r in phases}
    assert car[("ahamove", "COMPLETED", "FAILED")] == car[("ahamove", "COMPLETED", "RETURNED")] == "return"
    assert car[("ghn", "DELIVERY_FAIL", "")] == "progress"
    assert {r["phase"] for r in phases} == {"progress", "delivered", "canceled", "return"}
    assert {r["source"] for r in phases} == {"rsa", "ghn", "ahamove", "grab", "xanhsm", "lcd"}  # VNPost answers names ⇒ Monitor; lcd #2656
    lcd = {r["status"]: r["phase"] for r in phases if r["source"] == "lcd"}
    assert (lcd["ATHOME"], lcd["COMPLETED"], lcd["CANCELLED"], lcd["FAILED"]) == ("progress", "delivered", "canceled", "return")
    assert not [r for r in phases if r["status"] != r["status"].upper() or r["sub_status"] != r["sub_status"].upper()]


def test_the_golden_is_red_when_the_carrier_compare_is_dropped(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s02b_compare_facts")
    facts = next(d for d in step["params"]["derivations"] if d["as"] == "facts")
    facts["expr"] = facts["expr"].replace("q['car_phase'] != q['rsa_phase']", "False")
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    assert {"l_carrier_mismatch", "p_carrier_failed_delivery"} <= {c["id"] for c in scores["cases"] if not c["strict"]}


# ── #2683: ảnh so sánh RSA ↔ vận đơn ↔ hãng đính kèm Jira (AMS 03/12/2026) ──────────────────

def _derive_rows(step: str, row: dict) -> dict:
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[step]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_the_evidence_rows_map_every_state_and_count_the_mismatches():
    facts = [
        {"order_code": "A", "state": "carrier_mismatch", "provider_name": "Ahamove", "tracking": "T-1",
         "rsa_code": "delivered", "rsa_name": "Giao hàng thành công", "rsa_at": "2026-12-02 15:36",
         "ship_code": "delivered", "ship_at": "2026-12-02 15:36", "car_status": "CANCELLED", "car_sub": "",
         "car_note": "Đơn hàng bị hủy", "car_at": "2026-12-02 16:00"},
        {"order_code": "B", "state": "carrier_match", "provider_name": "Long Châu Delivery", "tracking": "T-2",
         "rsa_code": "confirmed", "rsa_name": "Tạo vận đơn nhà vận chuyển thành công", "rsa_at": "",
         "ship_code": "confirmed", "ship_at": "", "car_status": "processing", "car_sub": "", "car_note": "Đang xử lý",
         "car_at": ""},
        {"order_code": "C", "state": "carrier_unreadable", "provider_name": "Grab", "tracking": "",
         "rsa_code": "confirmed", "rsa_name": "", "rsa_at": "", "ship_code": "", "ship_at": "", "car_status": "",
         "car_sub": "", "car_note": "", "car_at": ""},
        {"order_code": "D", "state": "order_not_found", "provider_name": "", "tracking": "", "rsa_code": "",
         "rsa_name": "", "rsa_at": "", "ship_code": "", "ship_at": "", "car_status": "", "car_sub": "",
         "car_note": "", "car_at": ""},
    ]
    got = _derive_rows("s02e_evidence_rows", {"facts": facts})
    rows = {r["order_code"]: r for r in got["rows"]}
    assert (got["n_orders"], got["n_mismatch"]) == (4, 1)
    assert rows["A"] == {"order_code": "A", "carrier_name": "Ahamove", "tracking": "T-1",
                         "rsa_text": "Giao hàng thành công (2026-12-02 15:36)",
                         "ship_text": "delivered (2026-12-02 15:36)",
                         "car_text": "Đơn hàng bị hủy (2026-12-02 16:00)", "result": "Lệch",
                         "next": "Team Shipment check"}  # #2807 (tester 08/12): cột NVC rút gọn như comment
    assert (rows["B"]["result"], rows["B"]["car_text"]) == ("Khớp", "Đang xử lý")
    assert (rows["C"]["result"], rows["C"]["car_text"], rows["C"]["ship_text"]) == ("Chưa đọc được NVC",
                                                                                 "Chưa đọc được", "–")
    assert (rows["D"]["result"], rows["D"]["rsa_text"], rows["D"]["carrier_name"]) == ("Không tìm thấy đơn", "–", "–")
    assert {r["result"] for r in got["rows"]} <= {"Lệch", "Khớp", "Chưa có vận đơn", "Chưa đọc được NVC",
                                                  "Chưa đọc được", "Không tìm thấy đơn"}


def test_every_state_of_the_detector_has_a_result_and_a_next_step():
    for state in STATES:
        got = _derive_rows("s02e_evidence_rows", {"facts": [{"order_code": "X", "state": state}]})
        assert got["rows"][0]["result"] != state and got["rows"][0]["next"] != "", state


def test_the_image_is_built_from_the_facts_and_attached_on_every_branch():
    steps = _steps()
    img = steps["s02f_delivery_evidence"]
    assert img["depends_on"] == ["s02e_evidence_rows"] and img["inputs"]["filename"] == "so-sanh-giao-hang-${run_id}.png"
    assert img["params"]["columns"] == ["Mã đơn", "NVC", "Mã vận đơn", "Trạng thái giao trên đơn", "Vận đơn (shipment)",
                                        "Trạng thái ở NVC", "Kết quả", "Hướng xử lý"]
    assert img["params"]["highlight"] == {"column": "Kết quả", "equals": "Lệch"}
    assert "s02b_compare_facts.rows_derived.0.facts" in json.dumps(steps["s02e_evidence_rows"]["inputs"])
    text = steps["s03c_ticket_text"]
    assert "s02f_delivery_evidence" in text["depends_on"]
    files = next(d["expr"] for d in text["params"]["derivations"] if d["as"] == "evidence_files")
    assert "has_pl" not in files  # attached whether the ticket goes to a PL, back to the reporter or to the Monitor
    assert steps["s03d_handoff"]["params"]["handoff_inputs"]["evidence_files"] == \
        "${s03c_ticket_text.rows_derived.0.evidence_files}"
