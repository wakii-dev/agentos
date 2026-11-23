"""#2409 — INC-15.2: customer phone is OPTIONAL (spec ams-inc-15-2-aegis R-1 / golden case h).

Root: #2333 copied the INC-15.1 row ``customer_phone`` into the one table ``ams_required_fields``
for INC-15.2, so W1-01 asked «thiếu SĐT khách hàng» and held a 15.2 ticket that had only the order
code (TADS-67433 / TADS-67434 on CI, 2026-11-22). Fix at the generic tier = the table row, not an
``if`` in a use case.

Offline, no DB: the REAL skill ``ams_ticket_required_check`` against the REAL rows of the W1 pack.
Red when the INC-15.2 ``customer_phone`` row is put back.
"""
from __future__ import annotations

import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
ORDER = "80006195781794457204044"


def _rows() -> list[dict]:
    pack = json.loads(W1.read_text("utf-8"))
    return next(t for t in pack["tables"] if t["name"] == "ams_required_fields")["rows"]


def _missing(description: str, use_case: str = "INC-15.2") -> list[str]:
    from services.tests._ams_required_check import required_check

    col = {"use_case": use_case, "required": _rows(), "summary": "", "description": description,
           "comments": [], "attachments": [], "provided": {"order_code": ORDER},
           "agent_comment_times": []}
    return required_check([col])[0]["missing_list"]


def test_inc_15_2_has_only_the_order_code_row():
    fields = [r["field"] for r in _rows() if r["use_case"] == "INC-15.2"]
    assert fields == ["order_code"]


def test_inc_15_2_ticket_without_phone_is_not_asked_for_it():
    assert _missing(f"Đơn huỷ {ORDER} chưa hoàn điểm cho khách") == []


def test_inc_15_1_still_asks_for_the_phone():
    # the sibling row stays: INC-15.1 needs the phone (template Bước 2.1)
    assert any("SĐT" in m for m in _missing(f"Đơn {ORDER} chưa hoàn điểm", "INC-15.1"))
