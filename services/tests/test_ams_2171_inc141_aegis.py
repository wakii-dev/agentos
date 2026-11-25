"""#2171 (spec ams-inc-14-1-aegis) — wf_ams_inc_14_1 2.0.0 «hoàn tất đơn báo Thanh toán không thành công», LC / TADS.

AMS v02: ticket (shop, order code, error image — Bước 2.1) → RSA order (lc-rsa-order-read.getOrderHistory) → isPayment
(lc-payment-read.getPaymentHistory by the order's payment code), both as the ticket's Monitor → ONE rule table → paid ⇒
WF-W1-02 (PL1.1 · team payment · PayNT + the isPayment image), the rest ⇒ WF-W1-04 reply. Pinned:

* R-1 — read-only: no approval, no 'bấm Thanh toán' (check_order_payment / rsa-pharmacy gone), every MCP call a read;
* R-2 — both aegis reads run as the Monitor (item_actor_sso); RSA's 403 = no such order (#2190 R-20), any other
  failed read stops the run with the reason (no reply, no hand-off);
* R-3 — the order code from «SO/Chứng từ» or «h3. SO», the shop from the ticket, an image attachment; any missing ⇒
  missing_info, no RSA call;
* R-4 — four rules in order missing_info → order_not_found → paid → not_paid; no cause diagnosis;
* R-5 — the PL / team / label is table data (ams_w2_conclusions), the person comes from W1 ams_team_pic (KhiemHT);
* R-7 — W1 binds the Monitor first (ams_use_case_fields monitor_only), the hand-off carries issue_key + Monitor.

Offline: the shipped pack, the real ``derive_column`` op and the golden file, no DB. Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._golden_fake_engine import compiled_definition
from services.tests.test_ams_2121_sr23_gapfix import _derive, _pack, _steps, _table

ROOT = Path(__file__).resolve().parents[2]
W1 = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, UC = "wf_ams_inc_14_1", "INC-14.1"
DECISION = "outputs.s03a_detect.decisions.0.check_id"


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _cases() -> dict[str, dict]:
    rows = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _ticket(desc: str, attachments: list | None = None) -> dict:
    """One s00b input row for a ticket with a Monitor / Một dòng đầu vào s00b cho ticket có Monitor."""
    return {"description": desc, "reporter": "nv.mau", "comments": [], "monitor_email": "m@mock.example",
            "attachments": [{"filename": "loi.png", "mime_type": "image/png"}] if attachments is None else attachments,
            "ticket_error": None, "typed": None}


def test_read_only_on_aegis_as_the_monitor():
    wf = _wf()
    assert wf["version"] == "2.0.6" and wf["status"] == "published"  # 2.0.5: + voucher_code (handoff_only, #2414); 2.0.3: #2259 (single_card); 2.0.2: #2239; 2.0.1: #2231  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-payment-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso"}
    steps = wf["definition"]["steps"]
    assert not [s for s in steps if s.get("type") == "approval"]
    assert {s["skill_ref"]["skill_id"] for s in steps}.isdisjoint(
        {"mcp_rsa_check_order_payment", "mcp_rsa_get_order"})
    calls = [s for s in compiled_definition(_pack(), WF)["steps"] if s.get("activity") == "mcp_call"]
    got = {(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"]) for s in calls}
    assert got == {("jira", "jira_get_issue", "read"), ("lc-rsa-order-read", "getOrderHistory", "read"),
                   ("lc-payment-read", "getPaymentHistory", "read")}
    assert "rsa-pharmacy" not in {s["server_key"] for s in _pack()["mcp_servers"]}
    reads = _steps(WF)
    for sid in ("s01a_get_order_history", "s02a_get_payment_history"):
        assert reads[sid]["for_each"]["actor_from"].endswith(".monitor_email}"), sid


def test_four_rules_in_v02_order():
    rules = _steps(WF)["s03a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["missing_info", "order_not_found", "paid", "not_paid"]
    on = {r["id"]: {(c["column"], c["value"]) for c in r["conditions"]} for r in rules}
    assert on["paid"] >= {("is_payment", 1), ("order_ok", 1)} and on["not_paid"] >= {("is_payment", 0)}


def test_ticket_facts_read_both_description_shapes_and_name_what_is_missing():
    code = "99001000000000000001402"
    table, h3 = _derive(WF, "s00b_ticket_facts", [
        _ticket(f"||*SO/Chứng từ*|{code}|\n||*Shop*|99001|"),
        _ticket(f"h3. SO\n{code}\nh3. Shop\n99001")])
    for row in (table, h3):
        assert (row["code"], row["shop"], row["complete"], row["go"]) == (code, "99001", 1, 1)
    short, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n||*Shop*|80006|", [])])
    assert (short["code"], short["shop"], short["complete"], short["lookup"]) == ("8662400", "80006", 0, [])
    assert short["missing"] == ["ảnh lỗi thao tác (ảnh chụp màn hình báo lỗi khi bấm hoàn tất đơn)"]


def test_paid_goes_to_w1_02_with_the_table_row_and_the_rest_to_w1_04():
    steps = _steps(WF)
    paid, reply = steps["s03e_handoff"], steps["s03f_handoff"]
    assert (paid["params"]["target_workflow"], reply["params"]["target_workflow"]) == ("wf_ams_w1_02", "wf_ams_w1_04")
    assert paid["guard"].endswith("check_id == 'paid'")
    assert reply["guard"].endswith("['missing_info', 'order_not_found', 'not_paid']")
    assert {"assignee_team", "labels", "pl", "evidence_files", "ticket_note", "monitor"} <= set(
        paid["params"]["handoff_inputs"])
    assert {"result", "cause", "requester_action", "keep_status"} <= set(reply["params"]["handoff_inputs"])
    table = _table("ams_w2_conclusions")
    assert [(r["conclusion"], r["pl"], r["team"], r["labels"]) for r in table["rows"] if r["use_case"] == UC] == [
        ("paid", "PL1.1", "payment", ["PayNT"])]
    w1 = json.loads(W1.read_text("utf-8"))
    pic = next(t for t in w1["tables"] if t["name"] == "ams_team_pic")["rows"]
    assert {r["assignee"] for r in pic if (r["project"], r["team"]) == ("TADS", "payment")} == {"KhiemHT"}
    fields = next(t for t in w1["tables"] if t["name"] == "ams_use_case_fields")
    assert any(r["use_case"] == UC and r["project"] == "TADS" and r["monitor_only"] for r in fields["rows"])


def test_golden_covers_each_conclusion_and_the_stops():
    absent = {"$present": False}
    got = {cid: (c["expect"]["decisions"].get(DECISION, absent), c["expect"]["decisions"]["run.status"])
           for cid, c in _cases().items()}
    assert {v[0] for v in got.values() if v[0] != absent} >= {"missing_info", "order_not_found", "paid", "not_paid"}
    assert got["f_rsa_403_not_found"] == ("order_not_found", "succeeded")  # #2190 R-20: RSA 403 = no such order
    assert got["h_no_monitor"] == (absent, "degraded")
    stop = _cases()["h_no_monitor"]["expect"]["decisions"]
    assert (stop["steps.s03e_handoff.status"], stop["steps.s03f_handoff.status"], stop["writes"]) == (
        "skipped", "skipped", 0)
    for cid in ("c_missing_image", "d_missing_code_and_shop"):
        assert _cases()[cid]["expect"]["decisions"]["calls.lc-rsa-order-read.getOrderHistory"] == 0, cid


def test_ticket_facts_edge_shapes():
    """Review pass 1: shop with Jira inline markup, no phone cut into a shop, a word in the SO cell, unread ticket."""
    # Shop label with inline markup is read (FADS / #2107 shape) / Nhãn shop có markup Jira vẫn đọc được
    markup, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n|h3. _*Shop*_|30757|")])
    assert (markup["shop"], markup["complete"]) == ("30757", 1)
    # A phone number is not a shop: no digits cut out of it, the shop stays missing / Số điện thoại không thành mã shop
    phone, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|8662400|\n||*Shop*|1900123456|")])
    assert (phone["shop"], phone["missing"]) == ("", ["mã shop"])
    # A word in the SO cell must not shadow the 23-digit code of the text / Chữ ở ô SO không che mã 23 số
    word, = _derive(WF, "s00b_ticket_facts", [_ticket("||*SO/Chứng từ*|Khongco|\n||*Shop*|80006|\n99001000000000000001402")])
    assert (word["code"], word["complete"]) == ("99001000000000000001402", 1)
    # Unreadable ticket: never concludes, never looks up / Không đọc được ticket: không kết luận, không tra
    row = _ticket("", [])
    row.update(monitor_email="", ticket_error="http_404")
    bad, = _derive(WF, "s00b_ticket_facts", [row])
    assert (bad["can_conclude"], bad["complete"], bad["go"], bad["ticket_unread"]) == (0, 0, 0, 1)


def _check_row(**kw) -> dict:
    """One s02b input row for a readable, matching order / Một dòng đầu vào s02b cho đơn đọc được, khớp shop."""
    row = {"complete": 1, "order_found": 1, "shop_match": 1, "order_is_payment": None, "payment_code": "PC-1",
           "pay_lines": [], "total": 250000, "pay_status": "succeeded", "hist_is_payment": True,
           "real_amount": 250000, "qr": [], "transfers": []}
    row.update(kw)
    return row


def test_ispayment_only_from_a_real_boolean_and_never_silent():
    """Review pass 1: a non-boolean isPayment never becomes «not paid»; no isPayment at all ⇒ -1 ⇒ s03a stops loud."""
    ok, = _derive(WF, "s02b_check", [_check_row()])
    assert (ok["is_payment"], ok["ready"]) == (1, 1)
    text, = _derive(WF, "s02b_check", [_check_row(hist_is_payment="true")])  # string from a drifting connector
    assert (text["is_payment"], text["ready"]) == (-1, 0)
    none, = _derive(WF, "s02b_check", [_check_row(hist_is_payment=None, pay_status="failed")])
    assert (none["is_payment"], none["ready"]) == (-1, 0)
    over, = _derive(WF, "s02b_check", [_check_row(real_amount=300000)])  # overpaid: no negative «còn thiếu»
    assert "còn thiếu 0đ" in over["amount_text"]
    steps = _steps(WF)
    assert steps["s03a_detect"]["guard"].endswith(".ready == 1")
    assert steps["s03a_detect"]["degrade_when_skipped"]["cases"][0]["when"].endswith(".ready == 0")


def test_order_sentence_never_borrows_the_ticket_shop():
    """Review pass 1: RSA without a shop code ⇒ the sentence says so, it does not print the ticket's shop as RSA's."""
    base = {"order_code": "8662400", "ticket_shop": "80006", "monitor_email": "m@x", "found_code": "8662400",
            "item_status": "succeeded", "item_reason": None, "item_code": None, "status": 1, "status_name": "Confirmed",
            "shop_code": None, "total": 1000, "payment": {"paymentCode": "PC-1"}}
    row, = _derive(WF, "s01b_order_facts", [base])
    assert "shop 80006" not in row["order_sentence"] and "không có mã shop" in row["order_sentence"]
