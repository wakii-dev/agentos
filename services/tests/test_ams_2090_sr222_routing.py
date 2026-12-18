"""#2090 — spec ams-sr-22-2-lc-promotion R-1: W1 routes a TADS promotion ticket to SR-22.2
(``wf_ams_sr_22_2``), FADS promotion tickets stay SR-23.2, and a TADS ticket that only says
«voucher» is not taken from INC-10.1 / INC-15.1.

Offline, no DB: the pack's own ``s07a_project_key`` runs through the real ``column_derive``
operation (``operations.derive_column`` + ``ExprEngine``), as the engine does (same harness as
``test_ams_2077_sr223_routing``).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACK = (
    Path(__file__).resolve().parents[1]
    / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
)
W1_01, SR222 = "wf_ams_w1_01", "wf_ams_sr_22_2"


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _route(key: str, text: str) -> str:
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    wf = next(w for w in _pack()["workflows"] if w["id"] == W1_01)
    step = next(s for s in effective_steps(wf["definition"]["steps"]) if s["id"] == "s07a_project_key")
    row = {
        "key": key,
        "text": text,
        "use_case_code": "",
        "target_user": "",
        "comments": None,
        "attachments": None,
        "kw_rules": _table("ams_use_case_keywords")["rows"],
    }
    out = asyncio.run(
        derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))
    )
    return out.iloc[0].to_dict()["use_case"]


@pytest.mark.parametrize(
    "text",
    [
        "[RSA] Nhờ kiểm tra thông tin khuyến mãi của đơn 99001000000000000000001",
        "Check thông tin CTKM trên đơn 99001000000000000000001, mã CTKM KM-1 không áp được",
        "Đơn 99001000000000000000001 bị gỡ CTKM, nhờ kiểm tra ai bỏ tick khuyến mãi",
    ],
)
def test_a_tads_promotion_ticket_routes_to_sr222(text):
    assert _route("TADS-1", text) == "SR-22.2"


def test_the_same_words_on_fads_stay_sr232():
    assert _route("FADS-1", "[RSA] Nhờ kiểm tra thông tin khuyến mãi của đơn 123456") == "SR-23.2"


@pytest.mark.parametrize(
    "text", ["Khách không nhận voucher ORCA của đơn", "Voucher đổi điểm của đơn huỷ chưa hoàn"]
)
def test_a_tads_voucher_ticket_is_not_taken(text):
    assert _route("TADS-1", text) != "SR-22.2"


@pytest.mark.parametrize(
    "text",
    [
        "Đơn 99001000000000000000001 dùng voucher khuyến mãi KM-1 nhưng không giảm giá",
        "Đơn 99001000000000000000001 áp voucher CTKM KM-1 không lên",
    ],
)
def test_a_tads_voucher_ticket_about_a_promotion_routes_to_sr222(text):
    # spec R-1: «Voucher» < 1 and only with KM / CTKM — beats INC-01.1's generic «voucher» 0.25
    assert _route("TADS-1", text) == "SR-22.2"


def test_a_voucher_ticket_of_another_use_case_keeps_its_route():
    assert _route("TADS-1", "Khách không nhận voucher ORCA của chương trình khuyến mãi") == "INC-10.1"
    # «voucher đổi điểm» ties INC-07.1 / INC-15.1 / INC-15.2 (AMS picks) — the KM word must not tip it
    assert _route("TADS-1", "Voucher đổi điểm của đơn khuyến mãi huỷ chưa hoàn") == ""


def test_the_route_field_and_dispatch_rows_exist():
    routes = _table("ams_use_case_routes")["rows"]
    assert any(r["use_case"] == "SR-22.2" and r["workflow_id"] == SR222 for r in routes)
    fields = [r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] == "SR-22.2"]
    assert fields == [
        {
            "project": "TADS",
            "use_case": "SR-22.2",
            "pl": "",
            "epic": "",
            "assignee": "",
            "monitor_only": True,
            "monitor_ams_required": True,  # Monitor do người chạy chọn (khuôn #2218)
            "ack_comment": "",  # #2841
            "required_in_use_case": True, "labels": [], "final_assign_manual": False,  # #2798: enabled for SR-22.2
        }
    ]
    wf = next(w for w in _pack()["workflows"] if w["id"] == W1_01)
    targets = [
        t
        for s in wf["definition"]["steps"]
        for t in (s.get("params", {}).get("allowed_targets") or [])
    ]
    assert SR222 in targets
    rules = [r for r in _table("ams_use_case_keywords")["rows"] if r["use_case"] == "SR-22.2"]
    assert rules and {r["project"] for r in rules} == {"TADS"}
