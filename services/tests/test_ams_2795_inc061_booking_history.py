"""#2795 — chị Ngân 08/12 (TADS-68356): «lúc người báo lên là NVC A, mình check đưa thông tin NVC B mà không có thông
tin liên quan NVC A thì khó hiểu» ⇒ INC-06.1 2.9.0 nêu «Lịch sử book NVC» của đơn đã đặt lại (tối đa 5 lần gần nhất).

- s01b: aegis !503 ``plannings`` (mọi lần đặt vận đơn, cũ trước, đang dùng sau) ⇒ ``books`` của đơn đặt > 1 lần, 5 lần cuối;
  lần cũ ⇒ ``old_lookup`` (planningId) cho s02h (lc-shipment-read getShipmentBooking, chạy được trên CI).
- s02i: mỗi lần book một dòng (NVC, mã vận đơn, đặt lúc, trạng thái vận đơn phía shipment, cập nhật lúc, đang dùng / đã
  thay) + câu «Đơn X đã đặt lại NVC: A (huỷ …) → B (đang dùng).»
- s03c: comment có câu đặt lại + bảng; ảnh lịch sử đính kèm. Chưa có ``plannings`` ⇒ như 2.8.1.

Offline, no DB. Mã đơn / vận đơn là mã giả.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
ORDER = "99001000000000000002795"
XSM, LCD = "01XSMMOCK2795", "lcd-mock-2795"


def _pack() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def _steps() -> dict:
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_06_1")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(step: str, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[step]["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def _hist(plannings: list | None) -> dict:
    h = {"orderCode": ORDER, "orderStatusName": "Đã xác nhận",
         "shipment": {"carrierName": "Long Châu Delivery", "deliveryId": LCD, "statusCodeCurrent": "confirmed",
                      "planningId": "pl-lcd", "statusName": "Tạo vận đơn nhà vận chuyển thành công"}}
    if plannings is not None:
        h["plannings"] = plannings
    return h


PLANS = [{"id": 2, "carrierName": "Xanh SM", "deliveryId": XSM, "planningId": "pl-xsm", "status": 4},
         {"id": 1, "carrierName": "Long Châu Delivery", "deliveryId": LCD, "planningId": "pl-lcd", "status": 2}]


def _facts(plannings: list | None) -> dict:
    return _derive("s01b_order_facts", {"codes": [ORDER], "hist": [_hist(plannings)], "report": [{"status": "ok"}],
                                        "monitor_email": "monitor@mock.example"})


def test_a_rebooked_order_lists_its_bookings_and_reads_the_old_one():
    got = _facts(PLANS)
    assert [(b["carrier"], b["current"]) for b in got["books"]] == [("Xanh SM", 0), ("Long Châu Delivery", 1)]
    assert got["old_lookup"] == [{"planning_id": "pl-xsm", "monitor_email": "monitor@mock.example"}]
    assert (got["n_old"], got["old_keys"]) == (1, [ORDER + "|pl-xsm"])


def test_one_booking_or_no_plannings_is_as_before():
    for plans in (None, PLANS[1:]):
        got = _facts(plans)
        assert (got["books"], got["n_old"]) == ([], 0)


def test_only_the_last_five_bookings():
    plans = [{"carrierName": f"NVC{i}", "deliveryId": f"d{i}", "planningId": f"p{i}"} for i in range(7)] + PLANS[1:]
    got = _facts(plans)
    assert [b["carrier"] for b in got["books"]] == ["NVC3", "NVC4", "NVC5", "NVC6", "Long Châu Delivery"]


def _history() -> dict:
    facts = _facts(PLANS)
    old = {"statusCode": "canceled", "statusName": "Hủy giao hàng", "statusLasttime": "2026-12-07T14:07:55.55+07:00",
           "timeline": [{"statusCode": "created", "statusDate": "2026-12-07T13:52:55.33+07:00"},
                        {"statusCode": "canceled", "statusDate": "2026-12-07T14:07:55.57+07:00"}]}
    cur = {"statusCode": "confirmed", "statusName": "Tạo vận đơn nhà vận chuyển thành công",
           "statusLasttime": "2026-12-07T14:07:57.86+07:00",
           "timeline": [{"statusCode": "created", "statusDate": "2026-12-07T14:07:57.88+07:00"}]}
    return _derive("s02i_booking_history", {
        "books": facts["books"], "old_keys": facts["old_keys"], "plan_codes": [ORDER],
        "bk_items": [cur], "bk_report": [{"status": "ok"}], "old_items": [old], "old_report": [{"status": "ok"}]})


def test_fix_the_history_names_nvc_a_with_its_times():
    got = _history()
    assert got["n_rebooked"] == 1
    assert got["rebook_lines"] == [f"Đơn {ORDER} đã đặt lại NVC: Xanh SM (huỷ 07/12 14:07) → Long Châu Delivery (đang dùng)."]
    assert got["hist_lines"] == [
        f"|{ORDER}|1|Xanh SM|{XSM}|07/12 13:52|Hủy giao hàng|07/12 14:07|Đã thay|",
        f"|{ORDER}|2|Long Châu Delivery|{LCD}|07/12 14:07|Tạo vận đơn nhà vận chuyển thành công|07/12 14:07|Đang dùng|"]


def test_an_old_booking_not_read_still_shows():
    facts = _facts(PLANS)
    got = _derive("s02i_booking_history", {
        "books": facts["books"], "old_keys": facts["old_keys"], "plan_codes": [ORDER], "bk_items": [None],
        "bk_report": [{"status": "failed"}], "old_items": [None], "old_report": [{"status": "failed"}]})
    assert [r["status"] for r in got["hist"]] == ["Chưa đọc được", "Chưa đọc được"]
    assert got["rebook_lines"] == [f"Đơn {ORDER} đã đặt lại NVC: Xanh SM (Chưa đọc được) → Long Châu Delivery (đang dùng)."]


def test_the_comment_and_the_evidence_carry_the_history():
    steps = _steps()
    hist = _history()
    row = {k: None for k in steps["s03c_ticket_text"]["inputs"]["rows"][0]}
    note_expr = next(d for d in steps["s03c_ticket_text"]["params"]["derivations"] if d["as"] == "ticket_note")["expr"]
    assert "map_value('rebook_lines', col, [])" in note_expr and "*Lịch sử book NVC*" in note_expr
    ev = next(d for d in steps["s03c_ticket_text"]["params"]["derivations"] if d["as"] == "evidence_files")["expr"]
    assert "'ref': map_value('hist_ref', col)" in ev
    assert {"rebook_lines", "hist_lines", "hist_ref", "hist_filename"} <= set(row)
    assert steps["s02j_history_evidence"]["guard"].endswith("s02i_booking_history.rows_derived.0.n_rebooked > 0")
    assert steps["s02h_get_old_bookings"]["skill_ref"]["skill_id"] == "mcp_lc_shipment_read_get_shipment_booking"
    assert hist["img_rows"][0]["use"] == "Đã thay"


def test_versions():
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_06_1")
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_06_1.json").read_text("utf-8"))
    assert wf["version"] == frag["workflow"]["version"] == "2.11.0"
    assert _pack()["pack_version"] == "0.7.84"  # 0.7.78: #3163 INC-06.1 đọc mã trong bình luận; 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.53: SR-23.2 promo log (#2912)
