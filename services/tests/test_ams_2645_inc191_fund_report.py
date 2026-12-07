"""#2645 (vận hành TADS-67959: «thanh toán» phải có căn cứ Báo cáo quỹ) — INC-19.1 2.7.0 Bước 4.2.

Pinned (red when the property is broken):
  * s02e_fund_plan: shop = the first 5 digits of the order code; 3 windows of 3 days from the order's creation day
    (the last 13 digits = epoch ms, Vietnam time), across month / year / leap-day boundaries;
  * s02b: a receipt row (documentTypeId 1_x) of the order on Báo cáo quỹ ⇒ paid, even when the RSA history shows no
    payment (no_payment no longer fires); duplicate rows across windows counted once; a failed read ⇒ «chưa đọc được»
    and the RSA history decides as before; no row ⇒ «không có chứng từ thu từ dd/mm đến dd/mm»;
  * the boundary contract: skill outputs == fixture output_schema keys == aegis response.select keys (!465).
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_ams_2219_inc191_aegis import _derive, _steps

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tools" / "mcp_mock" / "fixtures" / "lc-fund-report-read.json"
LIB = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "library-lc.json"
#: aegis kong-routes/apis/lc-be-myself-service/tools.yaml response.select (MR !465), restated on purpose.
ITEM_KEYS = ["orderCode", "documentTypeId", "documentTypeName", "transactionType", "shortPaymentType",
             "transactionAmount", "paymentCode", "shopCode", "transactionTime", "transactionCreatedDate"]
TOTAL_KEYS = ["transactionAmount", "transactionAmountReceived", "transactionAmountRefund", "transactionAmountCash",
              "transferAmount", "cardAmount", "voucherAmount", "codAmount", "ewalletDepositAmount",
              "paymentGatewayAmount"]


def _plan(codes):
    return _derive("s02e_fund_plan", {"codes": codes, "monitor_email": "m@example.com", "n_windows": 3})["plan"]


def test_windows_come_from_the_order_code():
    plan = _plan(["80006316581794997745534", "80046000001767225599999", "80046000001709251200000"])
    got = [(p["order_code"][-4:], p["shop_code"], p["from_date"], p["to_date"]) for p in plan]
    assert got == [
        ("5534", "80006", "2026-11-18", "2026-11-20"), ("5534", "80006", "2026-11-21", "2026-11-23"),
        ("5534", "80006", "2026-11-24", "2026-11-26"),
        ("9999", "80046", "2026-01-01", "2026-01-03"), ("9999", "80046", "2026-01-04", "2026-01-06"),
        ("9999", "80046", "2026-01-07", "2026-01-09"),
        ("0000", "80046", "2024-03-01", "2024-03-03"), ("0000", "80046", "2024-03-04", "2024-03-06"),
        ("0000", "80046", "2024-03-07", "2024-03-09")]
    assert all(p["monitor_email"] == "m@example.com" for p in plan)
    assert _plan(["abc", "123"]) == []


def _facts(fr_items, fr_report, pay=None):
    code = "80006316581794997745534"
    plan = _plan([code])
    o = {"order_code": code, "found": 1, "failed": 0, "refused": 0, "cancelled": 1, "status_name": "Cancelled",
         "modified": "", "modified_by": "", "reason_cancel": "", "pay_flag": 0, "pay": pay or []}
    data = _steps()["s02b_refund_facts"]["inputs"]["rows"][0]
    return _derive("s02b_refund_facts", {
        "orders": [o], "cancelled_codes": [code], "rf_items": [{}], "rf_report": [{"status": "succeeded"}],
        "project": "TADS", "use_case": "INC-19.1", "refund_status_names": data["refund_status_names"],
        "fr_plan": plan, "fr_items": fr_items, "fr_report": fr_report,
        "bcq_receipt_prefix": data["bcq_receipt_prefix"]})["facts"][0]


def _row(doc="1_6", amount=300000, kind="Tiền mặt", code="80006316581794997745534"):
    return {"orderCode": code, "documentTypeId": doc, "documentTypeName": "Thu tiền đặt cọc" if doc == "1_6"
            else "Chi tiền hủy cọc", "transactionType": kind, "transactionAmount": amount, "paymentCode": "PM1",
            "transactionCreatedDate": "2026-11-18T17:30:00"}


def test_a_receipt_on_bcq_is_paid_even_without_rsa_payment_and_is_counted_once():
    ok = [{"status": "succeeded"}] * 3
    page = {"totalCount": 1, "items": [_row()], "total": []}
    f = _facts([page, page, {"totalCount": 0, "items": []}], ok)
    assert (f["paid"], f["bcq_paid"], f["bcq_read"]) == (1, 1, 1)
    assert f["pay_text"] == ("Báo cáo quỹ: Thu tiền đặt cọc 300000đ (Tiền mặt, 18/11); lịch sử đơn RSA: chưa có")
    # a payout row (2_x) or another order's row is not a receipt
    f = _facts([{"items": [_row(doc="2_7"), _row(code="80006000000000000000001")]}] * 3, ok)
    assert (f["paid"], f["bcq_paid"]) == (0, 0)


def test_no_row_names_the_window_and_a_failed_read_falls_back_to_rsa():
    ok = [{"status": "succeeded"}] * 3
    f = _facts([{"totalCount": 0, "items": []}] * 3, ok)
    assert f["paid"] == 0
    assert f["pay_text"] == "Báo cáo quỹ: không có chứng từ thu từ 18/11 đến 26/11; lịch sử đơn RSA: chưa có"
    f = _facts([{}, {}, {}], [{"status": "succeeded"}, {"status": "failed"}, {"status": "succeeded"}],
               pay=[{"name": "Chuyển khoản", "amount": 136000}])
    assert (f["paid"], f["bcq_read"], f["read_failed"]) == (1, 0, 1)  # rà !971 (b): never guess Payment
    assert f["pay_text"] == "Báo cáo quỹ: chưa đọc được; lịch sử đơn RSA: Chuyển khoản 136000đ"
    # rà !971 (a): a missing report is not «read»
    f = _facts([{"items": []}] * 3, [{"status": "succeeded"}])
    assert (f["bcq_read"], f["read_failed"]) == (0, 1) and "không có chứng từ" not in f["pay_text"]


def test_the_boundary_contract_and_the_monitor_session():
    lib = json.loads(LIB.read_text("utf-8"))
    sk = next(s for s in lib["skills"] if s["skill_id"] == "mcp_lc_fund_report_read_get_fund_report")
    assert (sk["mcp_server"], sk["tools"], sk["delegation_level"], sk["credential"]) == (
        "lc-fund-report-read", ["getFundReport"], "L0", "required")
    assert [o["name"] for o in sk["spec"]["outputs"]] == ["totalCount", "items", "total"]
    assert sk["spec"]["operations"][0]["params"]["arguments"] == {
        "shopCode": "${shop_code}", "orderCode": "${order_code}", "fromDate": "${from_date}", "toDate": "${to_date}"}
    tool = json.loads(FIX.read_text("utf-8"))["tools"][0]
    props = tool["output_schema"]["properties"]
    assert list(props) == ["totalCount", "items", "total"]
    assert list(props["items"]["items"]["properties"]) == ITEM_KEYS
    assert list(props["total"]["items"]["properties"]) == TOTAL_KEYS
    for case in tool["fixture_overrides"].values():
        assert all(list(r) == ITEM_KEYS for r in case["items"])
    st = _steps()
    assert st["s02f_get_fund_report"]["params"] == {"shop_code": "${lookup.shop_code}", "order_code": "${lookup.order_code}",
                                                     "from_date": "${lookup.from_date}", "to_date": "${lookup.to_date}"}


def test_a_cancel_refund_on_bcq_is_bcq_refunded_and_goes_to_step_8():
    """Vận hành đồng ý 02/12 (đơn CI …5030, …0062: thu cọc + «Chi tiền hủy cọc» qua cổng thanh toán, AR trống)."""
    ok = [{"status": "succeeded"}] * 3
    page = {"items": [_row(), _row(doc="2_7", amount=300000, kind="Cổng thanh toán")]}
    f = _facts([page, {"items": []}, {"items": []}], ok)
    assert (f["paid"], f["bcq_refunded"], f["has_refund"]) == (1, 1, 0)
    assert f["pay_text"] == ("Báo cáo quỹ: Thu tiền đặt cọc 300000đ (Tiền mặt, 18/11), Chi tiền hủy cọc 300000đ "
                             "(Cổng thanh toán, 18/11); lịch sử đơn RSA: chưa có")
    rules = _steps()["s03a_detect"]["params"]["rules"]
    fired = [r["id"] for r in rules if all(f[c["column"]] == c["value"] for c in r["conditions"])]
    assert fired == ["bcq_refunded"]
    assert "Payment" not in _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["short_by_check"]["bcq_refunded"]


def test_the_evidence_image_has_a_fund_report_column_from_the_api():
    """Vận hành đồng ý 02/12: ảnh bằng chứng tạo từ API (không chụp màn hình) có cột Báo cáo quỹ."""
    st = _steps()
    cols = st["s02d_refund_evidence"]["params"]["columns"]
    assert cols == ["Mã đơn", "Trạng thái đơn", "Huỷ", "Thanh toán (lịch sử đơn RSA)", "Báo cáo quỹ", "Phiếu chi (AR)"]
    assert "Báo cáo quỹ" in st["s02d_refund_evidence"]["inputs"]["source_note"]
    ok = [{"status": "succeeded"}] * 3
    f = _facts([{"items": [_row()]}, {"items": []}, {"items": []}], ok)
    row = _derive("s02c_evidence_rows", f)
    assert row["bcq_info"] == "Thu tiền đặt cọc 300000đ (Tiền mặt, 18/11)" and row["pay_info"] == "chưa có"
