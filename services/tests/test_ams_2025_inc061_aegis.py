"""#2025 (spec ams-inc-06-1) — INC-06.1 2.0.0 «Lệch trạng thái giao hàng ĐH ↔ NVC», offline, no DB.

* Moved from W4 (1.0.3, mock rsa-by-project + replay_web) to W2 as a hand-written fragment; Long Châu only, read-only;
  every aegis lookup (``lc-rsa-order-read``, ``lc-shipment-read``) as the chosen Monitor (``item_actor_sso`` +
  ``for_each.actor_from``); the Monitor step comes from the shared block ``ams_monitor_chosen`` (#2303).
* RSA ``getOrderHistory.shipment`` gives the delivery status RSA SHOWS (``statusCodeCurrent``) and the ``planningId``;
  ``getShipmentBooking(planningId)`` gives the booking shipment holds. Exactly one state per order: read_failed /
  order_not_found / no_shipment / shipment_missing / rsa_shipment_mismatch / carrier_unverified (Long Châu Delivery is off
  at aegis, so RSA = shipment cannot be called «all match»).
* Mismatches go to Bước 5 with no PL / team in the table yet (spec OQ-2: AMS picks on the W1-02 card, a typed PL wins).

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
    "s02b_compare_facts": ("column_derive", "1.0.1"),
    "s03a_detect": ("rule_table_decision", "1.1.0"),
    "s03b_conclusion": ("table_lookup", "1.0.0"),
    "s03c_ticket_text": ("column_derive", "1.0.1"),
    "s03d_handoff": ("workflow_handoff", "1.3.0"),
}
STATES = ["read_failed", "order_not_found", "no_shipment", "shipment_missing", "rsa_shipment_mismatch",
          "carrier_unverified"]  # #2417: #2414's order_shipment_mismatch removed (false alarm on an LCD order on the road)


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
    assert wf["version"] == "2.2.0" and wf["status"] == "published"  # 2.2.0: order_shipment_mismatch removed (#2417); #2367 (code in name); #2414: + order_shipment_mismatch; 2.0.1: #2334/#2335
    frag = json.loads(FRAGMENT.read_text("utf-8"))
    assert frag["include_blocks"][0]["block"] == "ams_monitor_chosen"
    assert "ib_monitor_email" not in [s["id"] for s in frag["workflow"]["definition"]["steps"]]  # the block, not a copy
    assert all(w["id"] != WF for w in _pack(W4)["workflows"])
    assert "workflow:" + WF in pack["intent_labels"] and pack_v2.workflow_scope(pack, WF) == ["long_chau"]
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-rsa-order-read": "item_actor_sso", "lc-shipment-read": "item_actor_sso"}
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "lc-shipment-read")
    assert (server["allow_tools"], server["delegation_level"], server["token_strategy"]) == (
        ["getShipmentBooking"], "L0", "user")
    steps = _steps()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"]) for sid, s in steps.items()} == STEPS
    assert "ib_monitor_email" in steps["s00b_ticket_facts"]["depends_on"]
    for sid in ("s01a_get_order_history", "s02a_get_shipment_booking"):
        fe = steps[sid]["for_each"]
        assert (fe["actor_from"], fe["max_items"], fe["on_item_error"]) == ("${lookup.monitor_email}", 10, "continue"), sid
    body = json.dumps(wf, ensure_ascii=False)
    for old in ("rsa-by-project", "replay_web", "getOrderShipment", "lc-delivery-read", "wf_ams_w1_04"):
        assert old not in body, old


def test_one_state_per_order_and_one_rule_per_state():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == STATES
    assert all(r["conditions"] == [{"column": "state", "op": "==", "value": r["id"]}] for r in rules)
    assert [r["id"] for r in rules if "Bước 5" in r["reason"]] == ["shipment_missing", "rsa_shipment_mismatch"]


def test_mismatches_rank_for_the_ticket_and_carry_no_pl_yet():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.36.0"  # 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334)
    assert [(r["conclusion"], r["pl"], r["team"]) for r in table["rows"] if r["use_case"] == "INC-06.1"] == [
        ("rsa_shipment_mismatch", None, None), ("shipment_missing", None, None)]
    assert _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["pl_rank"] == ["rsa_shipment_mismatch", "shipment_missing"]


def test_one_hand_off_to_w1_02_single_card_with_the_chosen_monitor():
    hand = _steps()["s03d_handoff"]["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["single_card"] is True
    assert hand["handoff_inputs"]["monitor"] == "${monitor}"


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
    assert case["expect"]["decisions"]["outputs.s03a_detect.decisions.0.check_id"] == "carrier_unverified"
