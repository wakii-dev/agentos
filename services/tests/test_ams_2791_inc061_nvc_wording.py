"""#2791 — góp ý vận hành chị Ngân 08/12 (INC-06.1).

1. TADS-68356: «*Kết luận:* … ⇒ chuyển PL1.1, nhờ team Shipment …» nhìn máy móc ⇒ câu kết luận chỉ còn «…, nhờ team …».
2. «hãng» nghe đa cấp ⇒ mọi chữ người dùng thấy (comment, bảng, ảnh, nhãn kết quả) gọi là «NVC».
3. TADS-68435: đơn Xanh SM bị huỷ ra «Chưa đọc được trạng thái ở hãng» dù cột NVC ghi CANCELLED — API đọc chi tiết vận đơn
   (shipment-integration, XanhSMMapperProfile) trả mã gốc ``CANCELLED`` còn ``ams_delivery_status_phase`` chỉ có mã webhook
   CCANCELLED / DCANCELLED / ACANCELLED / PCANCELLED ⇒ không ra giai đoạn ⇒ carrier_unreadable.

Offline, no DB.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _pack() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_inc_06_1")


def test_fix_xanh_sm_cancelled_from_the_detail_read_is_a_known_phase():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_delivery_status_phase")
    assert table["version"] == "1.2.0"
    car = {(r["source"], r["status"], r["sub_status"]): r["phase"] for r in table["rows"]}
    assert car[("xanhsm", "CANCELLED", "")] == "canceled"
    # the webhook codes stay (shipment-webhook-api XanhSMStatusEnum)
    assert {car[("xanhsm", s, "")] for s in ("CCANCELLED", "DCANCELLED", "ACANCELLED", "PCANCELLED")} == {"canceled"}


def test_fix_users_read_nvc_never_hang():
    text = json.dumps(_wf(), ensure_ascii=False)
    assert not re.search(r"(?<![\wÀ-ỹ])[Hh]ãng(?![\wÀ-ỹ])", text)
    steps = {s["id"]: s for s in _wf()["definition"]["steps"]}
    assert "Trạng thái ở NVC" in steps["s02f_delivery_evidence"]["params"]["columns"]
    note = next(d for d in steps["s03c_ticket_text"]["params"]["derivations"] if d["as"] == "ticket_note")["expr"]
    assert "||Trạng thái ở NVC||" in note


def test_fix_the_conclusion_names_no_pl_move():
    steps = {s["id"]: s for s in _wf()["definition"]["steps"]}
    sentence = next(d for d in steps["s03c_ticket_text"]["params"]["derivations"] if d["as"] == "conclusion_sentence")
    assert "⇒ chuyển" not in sentence["expr"]
    assert "Dear anh {assignee}, nhờ team hỗ trợ kiểm tra giúp em nhé." in sentence["expr"]  # #2807: câu chào Assignee thay câu kết luận


def test_versions():
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_06_1.json").read_text("utf-8"))
    assert _wf()["version"] == frag["workflow"]["version"] == "2.11.0"
    assert _pack()["pack_version"] == "0.7.85"  # 0.7.78: #3163 INC-06.1 đọc mã trong bình luận; 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.53: SR-23.2 promo log (#2912)
