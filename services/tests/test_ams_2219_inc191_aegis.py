"""#2219 (spec ams-inc-19-1-aegis) — INC-19.1 2.0.0 «Đơn hàng huỷ cọc không chi tiền», AMS v02 INC-19.01,
offline, no DB.

* Moved from W3 (1.0.5, mock rsa-by-project / fund-report / ar) to W2 as a hand-written fragment; Long Châu
  only, read-only; every aegis lookup (``lc-rsa-order-read``, ``lc-refund-read``) as the ticket's Monitor
  (``item_actor_sso`` + ``for_each.actor_from``), up to 10 orders, an item error never stops the run.
* Bước 4.1: an order is cancelled iff its ``orderStatus`` is in the step's DATA; only cancelled orders get a
  refund-slip read. Bước 4.4: a slip ⇔ a ``refundCode`` (aegis answers ``{}`` for none); its status name is
  the step's DATA. RSA 403 ⇒ ``order_not_found`` (#2190 R-20).
* The rule table concludes EXACTLY once per reachable order fact; ``no_refund_line`` ⇒ Bước 5 PL1.1 ·
  team payment · PayNT (``ams_w2_conclusions``), everything else Bước 8; one hand-off to WF-W1-02.
* No evidence image (B 18/11: data, no image) and no ``getPaymentHistory`` read (it decides nothing).

Red when reverted: each test below (the golden pins the run-level behaviour).
"""
from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path

import pandas as pd

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W3 = PACKS / "ams-w3-finance-reconciliation.json"
FRAGMENT = PACKS / "authoring" / "fragments" / "wf_ams_inc_19_1.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_inc_19_1"
PREFIX = "99001000000000000001"
STEPS = {
    "s00a_jira_get_issue": ("mcp_jira_jira_get_issue", "1.0.3"),
    "s00m_monitor_email": ("mcp_jira_jira_get_user_access", "1.0.2"),  # #2218-pattern
    "s00b_ticket_facts": ("column_derive", "1.0.1"),
    "s01a_get_order_history": ("mcp_lc_rsa_order_read_get_order_history", "1.0.0"),
    "s01b_order_facts": ("column_derive", "1.0.1"),
    "s02a_get_refund_by_order_code": ("mcp_lc_refund_read_get_refund_by_order_code", "1.0.0"),
    "s02e_fund_plan": ("column_derive", "1.0.1"),  # #2645 Bước 4.2 Báo cáo quỹ
    "s02f_get_fund_report": ("mcp_lc_fund_report_read_get_fund_report", "1.0.0"),
    "s02b_refund_facts": ("column_derive", "1.0.1"),
    "s02c_evidence_rows": ("column_derive", "1.0.1"),  # #2484: ảnh bằng chứng RSA + AR
    "s02d_refund_evidence": ("table_evidence_image", "1.1.0"),
    "s03a_detect": ("rule_table_decision", "1.1.0"),
    "s03b_conclusion": ("table_lookup", "1.0.0"),
    "s03c_ticket_text": ("column_derive", "1.0.1"),
    "s03d_handoff": ("workflow_handoff", "1.3.0"),  # #2259: single_card + business_keys need 1.3.0
}


def _pack(path: Path = W2) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(step_id: str, row: dict) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = _steps()[step_id]["params"]
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _fires(rules: list[dict], fact: dict) -> list[str]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def test_moved_to_w2_as_the_fragment_long_chau_only_read_only_as_the_monitor():
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    wf = _wf(pack)
    assert wf["version"] == "2.14.1" and wf["status"] == "published"  # 2.14.1: không truyền ô ngày bắt đầu khi kết luận (#3343); 2.13.0: comment ngắn mỗi tình huống một câu, voucher_paid Bước 8 (TEST INC-19.1 09/12); 2.11.1: cột «Thanh toán (lịch sử đơn)» không nêu tên hệ thống (#2752); 2.11.0: ngày giờ tạo đơn, cột Huỷ, ảnh gọn, chứng từ không chỉ của reporter (#2758); 2.10.0: chứng từ ⇒ PL1.1 (#2704); 2.9.0: comment mỗi đơn một dòng theo mẫu AMS + ảnh mọi nhánh (#2699); 2.8.2: BCQ chưa đọc ⇒ read_failed; 2.8.1: ảnh bằng chứng thêm cột Báo cáo quỹ; 2.8.0: Báo cáo quỹ «Chi tiền hủy cọc» ⇒ bcq_refunded Bước 8 (#2645); 2.7.0: Bước 4.2 đọc Báo cáo quỹ lc-fund-report-read (#2645); 2.6.0: ticket có cả no_payment lẫn no_refund_line ⇒ Bước 8 thắng, chưa chuyển Payment (#2642); 2.5.1: paid theo cờ isPayment (rà !957); 2.5.0: đơn huỷ chưa ghi nhận thanh toán ⇒ no_payment → Bước 8 (#2632, TADS-67959); 2.4.0 (2.4.1 ảnh tiếng Việt): trạng thái RSA tiếng Việt, tag Assignee team, bỏ dòng Đính kèm (#2588); 2.3.0: comment gọn + tag người báo, ảnh ghi rõ bảng tóm tắt (#2569); 2.2.1: ảnh AR lỗi ghi «Chưa đọc được»; 2.2.0: ảnh RSA + AR, Epic, comment gọn (#2484); #2367 (code in name); 2.1.2: + voucher_code (handoff_only, #2414); 2.1.0: Monitor do người chạy chọn (#2218); 2.0.1: #2259 single_card  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    assert json.loads(FRAGMENT.read_text("utf-8"))["workflow"] == wf  # the shipped one IS the fragment
    assert all(w["id"] != WF for w in _pack(W3)["workflows"])
    assert "workflow:" + WF in pack["intent_labels"] and pack_v2.workflow_scope(pack, WF) == ["long_chau"]
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-refund-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso",
        "lc-fund-report-read": "item_actor_sso"}  # #2645 Bước 4.2 Báo cáo quỹ
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "lc-refund-read")
    assert (server["allow_tools"], server["delegation_level"], server["token_strategy"]) == (
        ["getRefundByOrderCode"], "L0", "user")
    steps = _steps()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"]) for sid, s in steps.items()} == STEPS
    for sid in ("s01a_get_order_history", "s02a_get_refund_by_order_code"):
        fe = steps[sid]["for_each"]
        assert fe["actor_from"] == "${lookup.monitor_email}", sid
        assert fe["max_items"] == 10 and fe["on_item_error"] == "continue", sid
    body = json.dumps(wf, ensure_ascii=False)
    fe = steps["s02f_get_fund_report"]["for_each"]  # #2645: Báo cáo quỹ thật qua aegis (không phải mock fund_report v1)
    assert (fe["actor_from"], fe["max_items"], fe["on_item_error"]) == ("${lookup.monitor_email}", 30, "continue")
    for old in ("mcp_rsa_get_order", "mcp_fund_report", "get_deposit_refund", "getPaymentHistory",
                "wf_ams_w1_04"):  # #2484: table_evidence_image quay lại (ảnh RSA + AR theo vận hành)
        assert old not in body, old


def test_only_cancelled_orders_get_a_slip_read_and_cancelled_is_the_step_s_data():
    row = _steps()["s01b_order_facts"]["inputs"]["rows"][0]
    assert row["cancelled_status"] == [2]
    hist = [{"orderCode": f"{PREFIX}906", "orderStatus": 2, "orderStatusName": "Cancelled", "modifiedDate": "2026-11-01T03:30:00Z",
             "modifiedBy": "NV-1", "reasonCancel": "Khách huỷ",
             "payment": {"methods": [{"details": [{"name": "Ví MoMo", "amount": 150000}]}]}},
            {"orderCode": f"{PREFIX}904", "orderStatus": 1, "orderStatusName": "Confirmed"}, None]
    base = {"codes": [f"{PREFIX}906", f"{PREFIX}904", f"{PREFIX}905"], "hist": hist, "monitor_email": "m@mock.example",
            "report": [{"status": "succeeded"}, {"status": "succeeded"},
                       {"status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}]}
    got = _derive("s01b_order_facts", {**base, "cancelled_status": [2]})
    assert got["cancelled_codes"] == [f"{PREFIX}906"]
    assert got["cancel_lookup"] == [{"order_code": f"{PREFIX}906", "monitor_email": "m@mock.example"}]
    third = got["orders"][2]
    assert (third["found"], third["failed"], third["refused"]) == (0, 1, 1)  # RSA 403 ⇒ refused, not a lookup error
    assert _derive("s01b_order_facts", {**base, "cancelled_status": [1]})["cancelled_codes"] == [f"{PREFIX}904"]


def test_a_slip_is_a_refund_code_and_its_status_name_is_the_step_s_data():
    row = {**_steps()["s02b_refund_facts"]["inputs"]["rows"][0], "fr_plan": [], "fr_items": [], "fr_report": []}
    assert row["refund_status_names"] == {"0": "Chờ duyệt", "1": "Đã duyệt", "2": "Từ chối duyệt"}
    orders = [{"order_code": c, "found": 1, "failed": 0, "refused": 0, "cancelled": 1, "status_name": "Cancelled",
               "modified": "", "modified_by": "", "reason_cancel": "", "pay": []} for c in ("A", "B")]
    slip = {"refundCode": "RF-1", "status": 2, "refundAmount": 150000, "paymentMethodName": "Hoàn qua ví",
            "reasonReject": "Sai tài khoản"}
    got = _derive("s02b_refund_facts", {**row, "orders": orders, "cancelled_codes": ["A", "B"],
                                        "rf_items": [slip, {}], "rf_report": [{"status": "succeeded"}] * 2})
    a, b = got["facts"]
    assert (a["has_refund"], a["refund_status"], b["has_refund"]) == (1, 2, 0)
    assert "Từ chối duyệt" in a["refund_text"] and "lý do từ chối: Sai tài khoản" in a["refund_text"]
    assert got["n_no_refund"] == 1
    failed = _derive("s02b_refund_facts", {**row, "orders": orders[:1], "cancelled_codes": ["A"],
                                           "rf_items": [None], "rf_report": [{"status": "failed"}]})
    assert failed["facts"][0]["read_failed"] == 1 and failed["n_no_refund"] == 0  # never "no slip" on an error


def test_the_rules_conclude_exactly_once_on_every_reachable_order_fact():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    seen = set()
    for failed, found, cancelled, has_refund, paid, refunded, proof, voucher in itertools.product((0, 1), repeat=8):
        if (not found and (cancelled or has_refund or paid or refunded)) or (not cancelled and (has_refund or refunded)):
            continue
        if voucher and not paid:   # voucher_only ⇒ BCQ has a receipt ⇒ paid
            continue
        fact = {"read_failed": failed, "order_found": found, "cancelled": cancelled, "has_refund": has_refund,
                "paid": paid, "bcq_refunded": refunded, "proof": proof, "bcq_voucher_only": voucher}
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        seen.update(fired)
    assert seen == {r["id"] for r in rules} == {
        "order_read_failed", "order_not_found", "not_cancelled", "refund_line", "no_refund_line", "no_payment",
        "bcq_refunded", "proof_received", "voucher_paid"}  # #2704 proof after the ask; 2.13.0 voucher ⇒ Bước 8
    # #2632 (TADS-67959): cancelled, no AR slip and no payment on the order ⇒ Bước 8 (ask for the payment proof),
    # never Bước 5 Payment; an AR slip still wins whatever the payment says
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 0, "paid": 0, "bcq_refunded": 0, "proof": 0, "bcq_voucher_only": 0}) == ["no_payment"]
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 0, "paid": 1, "bcq_refunded": 0, "proof": 0, "bcq_voucher_only": 0}) == ["no_refund_line"]
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 1, "paid": 0, "bcq_refunded": 0, "proof": 0, "bcq_voucher_only": 0}) == ["refund_line"]
    # #2645 2.8.0: Báo cáo quỹ «Chi tiền hủy cọc» while AR has no slip ⇒ Bước 8, never Payment
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 0, "paid": 1,
                          "bcq_refunded": 1, "proof": 1, "bcq_voucher_only": 0}) == ["bcq_refunded"]
    # #2704: no payment on record but the Reporter attached a proof after the ask ⇒ AMS checks it, then Payment
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 0, "paid": 0, "bcq_refunded": 0,
                          "proof": 1, "bcq_voucher_only": 0}) == ["proof_received"]
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 1, "paid": 0, "bcq_refunded": 0,
                          "proof": 1, "bcq_voucher_only": 0}) == ["refund_line"]
    reason = {r["id"]: r["reason"] for r in rules}
    assert reason["no_refund_line"].startswith("Bước 4.4 → Bước 5")
    # TEST INC-19.1 (09/12, TADS-68506): cọc thu toàn bộ bằng voucher ⇒ huỷ đơn hệ thống tự hoàn voucher ⇒ Bước 8,
    # không chuyển Payment; một AR slip / BCQ chi vẫn thắng
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 0, "paid": 1, "bcq_refunded": 0,
                          "proof": 0, "bcq_voucher_only": 1}) == ["voucher_paid"]
    assert _fires(rules, {"read_failed": 0, "order_found": 1, "cancelled": 1, "has_refund": 1, "paid": 1, "bcq_refunded": 0,
                          "proof": 0, "bcq_voucher_only": 1}) == ["refund_line"]
    for rid in ("order_not_found", "not_cancelled", "refund_line", "no_payment", "voucher_paid"):
        assert "→ Bước 8" in reason[rid], rid


def test_no_slip_routes_to_pl1_1_team_payment_and_a_typed_pl_wins():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.67.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334); 1.24.0: + INC-06.1 rsa_shipment_mismatch / shipment_missing (#2025); #2205 SR-24.01 rows (above ci 1.22.0 = SR-13.1 #2172)
    assert [(r["conclusion"], r["pl"], r["team"], r["labels"], r["epic"]) for r in table["rows"] if r["use_case"] == "INC-19.1"] == [
        ("no_refund_line", "PL1.1", "payment", ["PayNT"], "TADS-2778"),  # #2484: Epic 1.6.4.AMS
        ("proof_received", "PL1.1", "payment", ["PayNT"], "TADS-2778")]  # #2704: same Payment row, AMS confirmed in chat
    assert _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["pl_rank"] == ["proof_received", "no_refund_line"]
    mapped = [{"order_code": "A", "check_id": "refund_line", "pl": "", "reason": "Bước 8"},
              {"order_code": "B", "check_id": "no_refund_line", "pl": "PL1.1", "team": "payment", "labels": ["PayNT"],
               "reason": "Bước 5"}]
    data = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    row = {"issue_key": "TADS-1", "issue_type": "Incident", "mapped": mapped, "n_orders": 2, "n_dropped": 0,
           "facts": [], "pl_rank": ["no_refund_line"], "pl_in": None, "evidence_ref": None,
           "evidence_filename": "refund-evidence-r.png", **{k: data[k] for k in ("short_by_check", "team_names")}}
    got = _derive("s03c_ticket_text", row)
    assert (got["handoff_pl"], got["handoff_team"], got["handoff_labels"]) == ("PL1.1", "payment", ["PayNT"])
    assert _derive("s03c_ticket_text", {**row, "pl_in": "PL2.1"})["handoff_pl"] == "PL2.1"
    reply = _derive("s03c_ticket_text", {**row, "mapped": mapped[:1]})
    assert reply["handoff_pl"] is None and reply["conclusion_sentence"] is None  # #2758: bỏ «Không đơn nào cần chuyển PL.» (#2484 cũ)


def test_one_hand_off_to_w1_02_with_jira_s_issue_type_and_the_labels():
    hand = _steps()["s03d_handoff"]["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["item_key"] == "${issue_key}:conclusion"
    # #2259 (OQ-1, conclusion branch): one open W1-02 card per ticket, compared on these inputs
    assert hand["single_card"] is True
    assert hand["business_keys"] == ["assignee", "assignee_team", "pl", "monitor"]
    assert set(hand["business_keys"]) <= set(hand["handoff_inputs"])
    assert hand["handoff_inputs"]["issue_type"] == "${s00a_jira_get_issue.issuetype || issue_type}"
    assert hand["handoff_inputs"]["labels"] == "${s03c_ticket_text.rows_derived.0.handoff_labels?}"
    # #2484 (vận hành TADS-67604): ảnh RSA + AR đính kèm khi chuyển PL (thay quyết định «không ảnh» 18/11)
    assert hand["handoff_inputs"]["evidence_files"] == "${s03c_ticket_text.rows_derived.0.evidence_files}"


def test_the_golden_is_green_and_its_broken_twin_is_red(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    workflows = compile_workflows(_pack(), "long_chau")
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path / "ok", workflows, tenant="long_chau")
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    code, _, _ = run_golden(GOLDEN / f"{WF}_broken.jsonl", tmp_path / "broken", workflows, tenant="long_chau")
    assert code == 1


def test_the_golden_is_red_when_cancelled_is_no_longer_the_status_2(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s01b_order_facts")
    step["inputs"]["rows"][0]["cancelled_status"] = []
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path, compile_workflows(pack, "long_chau"),
                                 tenant="long_chau")
    assert code == 1
    assert {"a_no_slip", "b_approved", "f_four_orders"} <= {c["id"] for c in scores["cases"] if not c["strict"]}


def test_ops_2484_epic_evidence_and_short_comment():
    """#2484 (vận hành TADS-67604): Epic TADS-2778 «1.6.4.AMS. Đơn hàng hủy cọc không chi tiền» theo dòng kết luận,
    ảnh bằng chứng RSA + AR (table_evidence_image) chỉ đính kèm khi chuyển PL, comment không còn «Bước x → Bước y»
    hay dòng «Kết luận ticket». Đỏ khi hoàn lại."""
    pack = _pack()
    steps = {s["id"]: s for s in _wf(pack)["definition"]["steps"]}
    assert steps["s02d_refund_evidence"]["skill_ref"]["skill_id"] == "table_evidence_image"
    hand = steps["s03d_handoff"]["params"]["handoff_inputs"]
    assert hand["epic"] == "${s03c_ticket_text.rows_derived.0.handoff_epic?}"
    assert hand["evidence_files"] == "${s03c_ticket_text.rows_derived.0.evidence_files}"
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert [r["epic"] for r in table["rows"] if r["use_case"] == "INC-19.1" and r["conclusion"] == "no_refund_line"] == ["TADS-2778"]
    golden = Path(__file__).resolve().parent / "fixtures/workflow_golden/wf_ams_inc_19_1.jsonl"
    for case in map(json.loads, golden.read_text("utf-8").splitlines()):
        note = (case.get("expect") or {}).get("decisions", {}).get("outputs.s03c_ticket_text.rows_derived.0.ticket_note")
        if note:
            assert "Bước 4" not in note and "Kết luận ticket" not in note, case["id"]


def test_2632_no_payment_is_read_from_the_order_and_asks_the_reporter_for_the_proof():
    """TADS-67959: «thanh toán: chưa có» on a cancelled order went to Bước 5 (Payment, KhiemHT); ops: ask the
    reporter for the payment proof first (Bước 8). ``paid`` comes from the same RSA payment lines as ``pay_text``."""
    def facts(payment):
        hist = [{"orderCode": "B", "orderStatus": 2, "orderStatusName": "Cancelled", "payment": payment}]
        s01 = _steps()["s01b_order_facts"]["inputs"]["rows"][0]
        o = _derive("s01b_order_facts", {"codes": ["B"], "hist": hist, "report": [{"status": "ok"}],
                                          "monitor_email": "m@example.com", "cancelled_status": s01["cancelled_status"]})
        data = _steps()["s02b_refund_facts"]["inputs"]["rows"][0]
        return _derive("s02b_refund_facts", {"orders": o["orders"], "cancelled_codes": o["cancelled_codes"],
                                             "rf_items": [{}], "rf_report": [{"status": "ok"}], "project": "TADS",
                                             "use_case": "INC-19.1",
                                             "refund_status_names": data["refund_status_names"]})["facts"][0]
    got = facts({"isPayment": False, "methods": []})
    assert (got["paid"], got["pay_text"]) == (0, "chưa có")
    got = facts({"isPayment": False, "methods": [{"details": [{"name": "Chuyển khoản", "amount": 136000}]}]})
    assert got["paid"] == 1 and "136000" in got["pay_text"]
    # review !957: a collected order without method lines is NOT asked for a proof
    got = facts({"isPayment": True, "methods": []})
    assert got["paid"] == 1 and got["pay_text"].startswith("đã thu")
    assert "no_payment" not in _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["pl_rank"]  # no PL ⇒ Bước 8
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert not [r for r in table["rows"] if r["use_case"] == "INC-19.1" and r["conclusion"] == "no_payment"]
    data = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    mapped = [{"order_code": "B", "check_id": "no_payment", "pl": "", "reason": "Bước 8"}]
    facts = [{"order_code": "B", "order_found": 1, "read_failed": 0, "cancelled": 1, "has_refund": 0, "paid": 0,
              "status_name": "Cancelled", "cancel_text": "", "pay_text": "chưa có", "refund_text": ""}]
    row = {"issue_key": "TADS-1", "issue_type": "Incident", "mapped": mapped, "n_orders": 1, "n_dropped": 0,
           "facts": facts, "pl_rank": data["pl_rank"], "pl_in": None, "evidence_ref": None, "reporter_name": "nv.mau01",
           "evidence_filename": "e.png", **{k: data[k] for k in ("short_by_check", "team_names", "status_vi")}}
    got = _derive("s03c_ticket_text", row)
    assert got["handoff_pl"] is None
    text = " ".join(got["order_lines"])
    assert "chứng từ đã thanh toán" in text and "[~nv.mau01]" in text and "kiểm tra giúp" not in text


def test_2642_mixed_ticket_no_payment_wins_and_payment_waits_for_the_proof():
    """Ops 02/12 (TADS-67959 follow-up): one ticket = one status/assignee. An order without payment (no_payment,
    Bước 8) and an order waiting for Payment (no_refund_line, Bước 5) on the same ticket ⇒ Bước 8 wins: no PL /
    no assignee, the Payment order is named as ready for 4.4, both move together once the proof arrives."""
    data = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]

    def run(checks):
        mapped, facts = [], []
        for code, check, pl in checks:
            mapped.append({"order_code": code, "check_id": check, "pl": pl, "team": "payment" if pl else "",
                           "assignee": "khiemht" if pl else "", "reason": check})
            facts.append({"order_code": code, "order_found": 1, "read_failed": 1 if check == "order_read_failed" else 0, "cancelled": 1, "has_refund": 0,
                          "paid": 0 if check == "no_payment" else 1, "status_name": "Cancelled", "cancel_text": "",
                          "pay_text": "chưa có" if check == "no_payment" else "Chuyển khoản 1000", "refund_text": ""})
        row = {"issue_key": "TADS-1", "issue_type": "Incident", "mapped": mapped, "n_orders": len(checks),
               "n_dropped": 0, "facts": facts, "pl_rank": data["pl_rank"], "pl_in": None, "evidence_ref": "ref-1",
               "reporter_name": "nv.mau01", "evidence_filename": "e.png",
               "team_pic": [{"project": "TADS", "team": "payment", "assignee": "pic.payment"}],
               **{k: data[k] for k in ("short_by_check", "team_names", "status_vi")}}
        return _derive("s03c_ticket_text", row)

    got = run([("A", "no_payment", ""), ("B", "no_refund_line", "PL5")])
    assert (got["hold_step8"], got["has_pl"]) == (1, 0)
    assert got["handoff_pl"] is None and got["handoff_assignee"] is None
    # #2699: the evidence image goes to the ticket on every branch, Bước 8 included
    assert got["evidence_files"] == [{"ref": "ref-1", "filename": "e.png"}]
    a, b = got["order_lines"]
    assert "chứng từ đã thanh toán" in a
    assert "đủ điều kiện chuyển Payment, AMS chuyển khi có chứng từ" in b and "pic.payment" not in b
    assert got["conclusion_sentence"].startswith("Chưa chuyển Payment: nhờ [~nv.mau01] bổ sung chứng từ")
    # only the Payment order ⇒ unchanged: PL + assignee
    got = run([("B", "no_refund_line", "PL5")])
    assert (got["hold_step8"], got["has_pl"], got["handoff_pl"], got["handoff_assignee"]) == (0, 1, "PL5", "khiemht")
    assert "đủ điều kiện" not in got["order_lines"][0] and got["conclusion_sentence"] is None
    assert "[~pic.payment] kiểm tra giúp" in got["order_lines"][0]  # the PIC is tagged only when it moves
    # only no_payment ⇒ unchanged wording of the closing sentence
    got = run([("A", "no_payment", "")])
    assert got["has_pl"] == 0 and got["conclusion_sentence"] is None  # #2758: câu «Không đơn nào cần chuyển PL.» bỏ
    # an unread order still wins the closing sentence (rerun first), and nothing moves to Payment
    got = run([("A", "no_payment", ""), ("B", "no_refund_line", "PL5"), ("C", "order_read_failed", "")])
    assert (got["has_pl"], got["handoff_pl"]) == (0, None)
    assert got["conclusion_sentence"].startswith("Còn đơn chưa đọc được")


def test_2699_one_line_per_order_in_the_ams_template_and_the_image_on_every_branch():
    """#2699 (AMS chị Ngân, TADS-68149): «Đơn X, ngày mua …, trạng thái Đơn hủy lúc … bởi user … do … ⇒ AR có phiếu chi
    đã duyệt: RF… hoàn …đ qua đối tác …, nhờ [~reporter] kiểm tra lại» / «⇒ BCQ, chi tiết đơn hàng RSA chưa ghi nhận
    line thu, nhờ … cung cấp thêm chứng từ…»; no per-voucher list in the comment (it is in the image)."""
    a, b = "80006221161795768722919", "80202858161794997035707"
    orders = [{"order_code": a, "failed": 0, "refused": 0, "found": 1, "status": 5, "status_name": "Cancelled", "cancelled": 1,
               "modified": "2026-11-27 15:40", "modified_by": "42109", "reason_cancel": "Khách có nhu cầu huỷ cọc chi tiền",
               "pay_flag": 1, "pay": [{"name": "PMH 20k", "amount": 20000}, {"name": "PMH 20k", "amount": 20000}]},
              {"order_code": b, "failed": 0, "refused": 0, "found": 1, "status": 5, "status_name": "Cancelled", "cancelled": 1,
               "modified": "2026-11-18 17:23", "modified_by": "42109", "reason_cancel": "Bị hủy do yêu cầu của khách hàng",
               "pay_flag": 0, "pay": []}]
    slip = {"refundCode": "RF4709FCA07-1795768818479", "status": 1, "refundAmount": 950000, "paymentMethodName": "Zalopay",
            "partnerName": "ZaloPay", "approvalOrRejectDate": "2026-11-27T15:56:00", "approvalOrRejectBy": "42980"}
    data = _steps()["s02b_refund_facts"]["inputs"]["rows"][0]
    facts = _derive("s02b_refund_facts", {**{k: data[k] for k in ("refund_status_names", "bcq_receipt_prefix",
                                                                     "bcq_cancel_refund_types")},
                                          "cancelled_codes": [a, b], "orders": orders, "project": "TADS", "use_case": "INC-19.1",
                                          "rf_items": [slip, None], "rf_report": [{"status": "succeeded"}] * 2,
                                          "fr_plan": [], "fr_items": [], "fr_report": []})["facts"]
    assert [(f["order_date"], f["refund_amount"], f["refund_partner"]) for f in facts] == [
        ("27/11/2026", 950000, "ZaloPay"), ("18/11/2026", None, "")]
    text = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    got = _derive("s03c_ticket_text", {**text, "facts": facts, "issue_key": "TADS-68149", "n_orders": 2, "n_dropped": 0,
                                       "pl_in": None, "reporter_name": "70480", "team_pic": [], "evidence_ref": "ref-1",
                                       "mapped": [{"order_code": a, "check_id": "refund_line", "reason": "", "pl": ""},
                                                  {"order_code": b, "check_id": "no_payment", "reason": "", "pl": ""}]})
    # TEST INC-19.1 2.13.0 (chị Ngân 09/12): mỗi tình huống một câu, không ngày mua / giờ huỷ / người huỷ (ảnh đã có)
    assert got["order_lines"] == [
        f"Đơn {a} AR đã có phiếu chi RF4709FCA07-1795768818479 (đã duyệt), nhờ [~70480] kiểm tra lại.",
        f"Chi tiết đơn hàng {b} trên RSA chưa ghi nhận line thu, nhờ [~70480] cung cấp thêm chứng từ đã thanh toán."]
    assert not got["ticket_note"].startswith("Kiểm ")
    assert "PMH 20k" not in got["ticket_note"] and "Báo cáo quỹ:" not in got["ticket_note"]
    assert got["evidence_files"] == [{"ref": "ref-1", "filename": text["evidence_filename"]}]


def test_2704_a_proof_attached_after_the_ask_goes_to_payment_through_the_ams_card():
    """#2704 (AMS chị Ngân, TADS-68149): the Reporter attaches a file AFTER AgentOS's comment asking for a payment
    proof ⇒ proof_received → PL1.1 team Payment; the card shows the files; a rejection asks the Reporter again (W1-02);
    Start Date = the day of AgentOS's first «Kiểm N đơn» comment. AgentOS never reads the file."""
    ask = {"author_name": "106123", "created": "2026-12-03T13:49:42.208+0700",
           "body": "Kiểm 2 đơn:\n- Đơn … ⇒ BCQ, chi tiết đơn hàng RSA chưa ghi nhận line thu, nhờ [~70480] cung cấp thêm chứng từ đã thanh toán"}
    before = {"filename": "cu.png", "author_name": "70480", "created": "2026-12-03T10:00:00.000+0700"}
    after = {"filename": "screenshot-1.png", "author_name": "70480", "created": "2026-12-03T13:58:30.000+0700"}
    other = {"filename": "ams.png", "author_name": "106123", "created": "2026-12-03T14:00:00.000+0700"}
    base = {"description": "Đơn 80202858161794997035707", "summary": "x", "max_orders": 10, "monitor_email": "m@x",
            "order_code": None, "order_codes_in": None, "reporter_name": "70480", "monitor_name": "106123"}
    got = _derive("s00b_ticket_facts", {**base, "comments": [ask], "attachments": [before, after, other]})
    assert (got["proof"], got["proof_text"], got["first_check_date"]) == (1, "screenshot-1.png lúc 2026-12-03 13:58", "2026-12-03")
    # no ask yet ⇒ an attachment is not a proof; a file sent before the ask is not one either
    assert _derive("s00b_ticket_facts", {**base, "comments": [], "attachments": [after]})["proof"] == 0
    assert _derive("s00b_ticket_facts", {**base, "comments": [ask], "attachments": [before, other]})["proof"] == 0
    text = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    fact = {"order_code": "80202858161794997035707", "order_found": 1, "read_failed": 0, "cancelled": 1, "status_name": "Cancelled",
            "order_date": "18/11/2026", "cancel_at": "2026-11-18 17:23", "cancel_by": "42109", "cancel_reason": "Khách huỷ"}
    out = _derive("s03c_ticket_text", {**text, "facts": [fact], "issue_key": "TADS-68149", "n_orders": 1, "n_dropped": 0,
                                       "pl_in": None, "reporter_name": "70480", "evidence_ref": "ref-1",
                                       "team_pic": [{"project": "TADS", "team": "payment", "assignee": "KhiemHT"}],
                                       "proof_text": got["proof_text"], "first_check_date": got["first_check_date"],
                                       "mapped": [{"order_code": fact["order_code"], "check_id": "proof_received", "pl": "PL1.1",
                                                   "team": "payment", "labels": ["PayNT"], "epic": "TADS-2778", "reason": ""}]})
    assert out["order_lines"] == [
        "Đã có chứng từ thanh toán đính kèm ticket, nhờ anh/chị [~KhiemHT] kiểm tra giúp."]  # 2.13.0: mẫu chị Ngân
    assert (out["handoff_pl"], out["handoff_team"], out["handoff_epic"]) == ("PL1.1", "payment", "TADS-2778")
    assert (out["handoff_start"], out["handoff_reject_ask"]) == ("2026-12-03", True)
    assert "screenshot-1.png lúc 2026-12-03 13:58" in out["handoff_proof_note"]
    hand = _steps()["s03d_handoff"]["params"]["handoff_inputs"]
    assert "start_on_conclusion" not in hand  # #3343: W1-02 writes Start Date when it moves the ticket; nothing passed
    assert {k: hand[k] for k in ("reject_asks_reporter", "proof_note")} == {
        "reject_asks_reporter": "${s03c_ticket_text.rows_derived.0.handoff_reject_ask?}",
        "proof_note": "${s03c_ticket_text.rows_derived.0.handoff_proof_note?}"}


def test_2757_proof_from_anyone_but_the_monitor_or_agentos_order_time_cancel_text_and_a_short_image():
    """#2758 (vận hành chị Ngân, TADS-68252): (a) the payment proof counts whoever attached it after AMS's ask — ops
    attach the accountant's confirmation themselves — except the Monitor and AgentOS's own evidence image; a file with no
    author never counts; (b) «ngày mua» carries the time: RSA createdDate in VN time (SR-22.2 created_n shape), else the
    13 trailing digits of the order code; (c) image: «Ngày tạo đơn» column, «Đơn hủy lúc … bởi user … do …», short title."""
    ask = {"author_name": "106123", "created": "2026-12-04T17:18:11.564+0700",
           "body": "Kiểm 2 đơn:\n- Đơn … ⇒ BCQ, chi tiết đơn hàng RSA chưa ghi nhận line thu, nhờ [~chiennd22] cung cấp thêm chứng từ đã thanh toán"}
    base = {"description": "Đơn 80202858161794997035707", "summary": "x", "max_orders": 10, "monitor_email": "m@x",
            "order_code": None, "order_codes_in": None, "reporter_name": "chiennd22", "monitor_name": "106123", "comments": [ask]}
    by_ops = {"filename": "screenshot-1.png", "author_name": "thuyptt45", "created": "2026-12-04T17:22:32.000+0700"}
    by_monitor = {"filename": "ams.png", "author_name": "106123", "created": "2026-12-04T17:30:00.000+0700"}
    agentos = {"filename": "tom-tat-evidence-run_74fa490967314fbd.png", "author_name": "thuyptt45",
               "created": "2026-12-04T17:40:00.000+0700"}
    no_author = {"filename": "x.png", "created": "2026-12-04T17:50:00.000+0700"}
    got = _derive("s00b_ticket_facts", {**base, "attachments": [by_ops, by_monitor, agentos, no_author]})
    assert (got["proof"], got["proof_text"]) == (1, "screenshot-1.png lúc 2026-12-04 17:22")
    assert _derive("s00b_ticket_facts", {**base, "attachments": [by_monitor, agentos, no_author]})["proof"] == 0

    step = _steps()["s02b_refund_facts"]
    row = {**step["inputs"]["rows"][0], "rf_items": [], "rf_report": [], "fr_plan": [], "fr_items": [], "fr_report": []}
    a, b, c = "80006221161795768722919", "80202858161794997035707", "99001000000000000001901"
    def order(code, created):
        return {"order_code": code, "failed": 0, "refused": 0, "found": 1, "status": 2, "status_name": "Cancelled",
                "cancelled": 1, "modified": "2026-11-27 15:40", "modified_by": "42109", "reason_cancel": "Khách huỷ cọc",
                "created": created, "pay_flag": 0, "pay": []}
    orders = [order(a, "2026-11-27T15:38:42.919"), order(b, "2026-11-18T10:17:00Z"), order(c, "")]
    facts = {f["order_code"]: f for f in _derive("s02b_refund_facts", {**row, "orders": orders, "cancelled_codes": [a, b, c]})["facts"]}
    assert facts[a]["order_time"] == "27/11/2026 15:38"  # RSA createdDate, VN time
    assert facts[b]["order_time"] == "18/11/2026 17:17"  # «Z» is not VN time ⇒ from the order code
    assert facts[c]["order_time"] == ""  # mock code without a timestamp, no createdDate
    assert facts[a]["cancel_text"] == "Đơn hủy lúc 2026-11-27 15:40 bởi user 42109 do Khách huỷ cọc"
    assert _derive("s02c_evidence_rows", facts[a])["created_info"] == "27/11/2026 15:38"

    img = _steps()["s02d_refund_evidence"]
    assert img["params"]["columns"][:2] == ["Mã đơn", "Ngày tạo đơn"]
    assert {"as": "Ngày tạo đơn", "from": "created_info"} in img["params"]["column_map"]
    assert img["inputs"]["title"] == "Tóm tắt kiểm tra đơn huỷ cọc (${issue_key})" and len(img["inputs"]["source_note"]) < 120
    assert img["inputs"]["filename"] == "${s02b_refund_facts.rows_derived.0.evidence_filename}"  # #2774: from the orders' data, still matches W1's evidence_file_pattern


def test_2_13_start_date_reads_the_short_comment_and_voucher_goes_to_step_8():
    """TEST INC-19.1 (chị Ngân 09/12): 2.13.0 comments no longer start with «Kiểm N đơn» — Start Date still finds the
    Monitor's first check comment; an order whose Báo cáo quỹ receipts are ALL Voucher goes to Bước 8 (TADS-68506)."""
    base = {"description": "Đơn 80202858161794997035707", "summary": "x", "max_orders": 10, "monitor_email": "m@x",
            "order_code": None, "order_codes_in": None, "reporter_name": "70480", "monitor_name": "106123",
            "attachments": []}
    for body in ("Chi tiết đơn hàng 80202858161794997035707 trên RSA chưa ghi nhận line thu, nhờ [~70480] cung cấp thêm",
                 "Đơn 80202858161794997035707 thu cọc bằng voucher, huỷ đơn hệ thống tự hoàn voucher",
                 "Kiểm 1 đơn:\n- Đơn …"):
        c = {"author_name": "106123", "created": "2026-12-03T13:49:42.208+0700", "body": body}
        assert _derive("s00b_ticket_facts", {**base, "comments": [c]})["first_check_date"] == "2026-12-03", body
    other = {"author_name": "70480", "created": "2026-12-02T10:00:00.000+0700", "body": "Đơn 80202858161794997035707 lỗi"}
    assert _derive("s00b_ticket_facts", {**base, "comments": [other]})["first_check_date"] == ""
    text = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    code = "80006106081796179882585"
    fact = {"order_code": code, "order_found": 1, "read_failed": 0, "cancelled": 1, "status_name": "Cancelled",
            "has_refund": 0, "paid": 1, "bcq_refunded": 0, "proof": 0, "bcq_voucher_only": 1}
    [cid] = _fires(_steps()["s03a_detect"]["params"]["rules"], fact)
    out = _derive("s03c_ticket_text", {**text, "facts": [fact], "issue_key": "TADS-68506", "n_orders": 1, "n_dropped": 0,
                                       "pl_in": None, "reporter_name": "70480", "evidence_ref": "ref-1", "team_pic": [],
                                       "mapped": [{"order_code": code, "check_id": cid, "pl": "", "reason": ""}]})
    assert cid == "voucher_paid" and out["handoff_pl"] is None
    assert out["ticket_note"] == (f"Đơn {code} thu cọc bằng voucher, huỷ đơn hệ thống tự hoàn voucher, nhờ [~70480] "
                                  "kiểm tra lại.")
