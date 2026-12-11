"""INC-09.1 (#3064, spec ams-inc-09-1-aegis): the warranty contract read is soft, and the return record is read in
the FLAT shape aegis returns. Pack expressions run on the real engine (``_inc091_pipeline``); the record goes
through the hub's output gate with the fixture's ``output_schema``. Pure: ``pytest --noconftest``."""
from __future__ import annotations

import pytest

from services.tests import _inc091_oracle as O
from services.tests import _inc091_pipeline as P
from services.tests.test_s3_w4_inc091_rules import _schema, hub_gate

PKG = "00925035"
DEGRADED = {"tool_error": "tool_error", "degraded": True}


def aegis_record(status: int | None) -> dict:
    """One element as ``response.select`` of aegis ``ict-return-read`` builds it; None = no return ticket yet."""
    if status is None:
        return {"orderCode": O.A}
    return {"orderCode": O.A, "orderReturnId": "796f2e57-0000-0000-0000-000000000001", "orderReturnCode": "RT-1",
            "status": status, "orderReturnStatusName": "x", "createdDate": "2026-12-01T09:00:00", "shopName": "Shop",
            "details": [{"warrantyDetails": [{"itemCode": PKG, "itemCodeRoot": "SKU-X"}]}, {}]}


def decide(warranty, returns: list[dict] | None, **order) -> tuple[dict, dict, dict]:
    """(s03b row, s05b first package row, s06b pick) of order A. ``returns`` None = the return read failed."""
    pl = P.Pipeline()
    origin = pl.trace(O.order(O.A, **order), None, "none")
    contracts = pl.contracts(origin, warranty)
    if returns is None:
        answered = {"$error": 1}
    else:
        state, answered = hub_gate({"items": returns}, _schema("ict-return-read", "getReturnOrdersByOrderCode"))
        assert state == "ok", answered
    rows = pl.package_rows(contracts["gate"], contracts["pkgs"], O.A, answered, contracts["w_read"])
    return contracts, rows[0], pl.run_packages(rows)


def readable(hd: int) -> dict:
    return P.warranty_answer(O.A, [O.contract(st=hd)])


def test_the_flat_return_record_of_aegis_is_matched_to_the_package():
    _, row, pick = decide(readable(1), [aegis_record(4)])
    assert (row["pkg_found"], row["pkg_status"], row["incomplete"]) == (True, 4, False)
    assert pick["final"] == "returned_contract_active"


@pytest.mark.parametrize(("returns", "final", "route"), [
    ([aegis_record(4)], "return_done_contract_unread", "monitor"),
    ([aegis_record(1)], "redo_contract_unread", "q2"),
    ([aegis_record(13)], "redo_contract_unread", "q2"),
    ([aegis_record(None)], "redo_contract_unread", "q2"),
    ([], "redo_contract_unread", "q2"),
])
def test_an_unread_contract_is_judged_from_the_return_ticket(returns, final, route):
    contracts, row, pick = decide(DEGRADED, returns)
    assert (contracts["w_read"], contracts["gate"], [p["code"] for p in contracts["pkgs"]]) == ("unread", "", [PKG])
    assert row["unread"] == 1
    assert (pick["final"], pick["route"]) == (final, route)
    assert pick["handoff_pl"] == ("ICT1" if route == "q2" else "")
    assert "chưa đọc được hợp đồng bảo hành" in pick["source_note"]
    assert pick["evidence_rows"][0]["contract"] == "Chưa đọc được"


def two_packages() -> dict:
    """Order lines + ``warrantyDetails`` of order A with two warranty packages."""
    lines = [{"itemCode": c, "itemName": c, "quantity": 1} for c in (O.PHONE, PKG, O.P2)]
    return {"lines": lines, "wd": [{"itemCode": c, "itemName": c, "itemCodeRoot": O.PHONE} for c in (PKG, O.P2)]}


def ticket(status: int, code: str) -> dict:
    return aegis_record(status) | {"details": [{"warrantyDetails": [{"itemCode": code, "itemCodeRoot": "SKU-X"}]}]}


@pytest.mark.parametrize(("second", "final", "route"), [
    (4, "return_done_contract_unread", "monitor"),
    (1, "redo_contract_unread", "q2"),
])
def test_an_unread_order_of_two_packages_goes_to_monitor_when_one_return_is_done(second, final, route):
    contracts, _, pick = decide(DEGRADED, [ticket(1, PKG), ticket(second, O.P2)], **two_packages())
    assert [p["code"] for p in contracts["pkgs"]] == [PKG, O.P2]
    assert (pick["final"], pick["route"], len(pick["evidence_rows"])) == (final, route, 2)


def test_an_unread_contract_with_a_failed_return_read_is_incomplete_not_redo():
    contracts, row, pick = decide(DEGRADED, None)
    assert (contracts["w_read"], row["read_failed"]) == ("unread", 1)
    assert (pick["final"], pick["route"], pick["handoff_pl"]) == ("return_data_incomplete", "monitor", "")


@pytest.mark.parametrize("warranty", [DEGRADED, readable(1), readable(2)], ids=["unread", "active", "cancelled"])
@pytest.mark.parametrize("broken", [
    {"status": None}, {"orderReturnCode": None}, {"orderReturnCode": ""}, {"details": None},
    {"orderReturnId": None, "orderReturnCode": None, "status": None, "orderReturnStatusName": None,
     "createdDate": None, "shopName": None, "details": []},
])
def test_a_return_ticket_with_a_null_field_goes_to_monitor_as_incomplete(broken, warranty):
    """aegis keeps the key of a field the upstream sends as null: unknown state, never "redo the return" (R-60)."""
    _, row, pick = decide(warranty, [aegis_record(4) | broken])
    assert row["incomplete"] or row["details_missing"]
    assert (pick["final"], pick["route"], pick["handoff_pl"]) == ("return_data_incomplete", "monitor", "")


def test_a_blank_text_status_is_refused_at_the_hub():
    """``status`` is integer or null in the contract: "" never reaches the pack, the read fails soft instead."""
    state, _ = hub_gate({"items": [aegis_record(4) | {"status": ""}]},
                        _schema("ict-return-read", "getReturnOrdersByOrderCode"))
    assert state != "ok"


def test_no_text_of_an_unread_conclusion_states_the_contract_status():
    rows = {r["conclusion"]: r for r in P.table(P.load_pack(), "ams_w4_inc_09_1_guidance")}
    for name in ("return_done_contract_unread", "redo_contract_unread"):
        blob = " ".join(str(v) for v in rows[name].values()).lower()
        assert "chưa đọc được hợp đồng bảo hành" in blob, name
        assert not [w for w in ("còn hiệu lực", "đã hủy hợp đồng", "hợp đồng đã hủy") if w in blob], name


def test_an_unread_contract_keeps_the_order_data_gates():
    pl = P.Pipeline()
    for order, gate in ((O.order(O.A, wd=[]), "B9"), (O.order(O.A) | {"warrantyDetails": None}, "B8")):
        assert pl.contracts(pl.trace(order, None, "none"), DEGRADED)["gate"] == gate


def test_a_readable_contract_keeps_its_own_conclusions_and_note():
    _, row, pick = decide(readable(2), [aegis_record(13)])
    assert (row["unread"], pick["final"]) == (0, "contract_cancelled_no_return")
    assert "ICT-Warranty" in pick["source_note"] and "chưa đọc được" not in pick["source_note"]


def test_a_failed_warranty_read_degrades_and_never_holds_the_hand_over():
    from services.runtime import run_faults
    from services.runtime.tools import mcp_soft_read
    from services.tests._golden_fake_engine import compiled_definition

    steps = {s["id"]: s for s in compiled_definition(P.load_pack(), P.WF)["steps"]}
    inputs = steps["s03a_get_transactions_by_order_code"]["inputs"]
    assert mcp_soft_read.degrades(inputs)
    row = {"status": "failed", "degraded": mcp_soft_read.degrade_now(inputs, "tool_error"), "finished_at": 1,
           "step_id": "s03a_get_transactions_by_order_code", "server_key": "ict-warranty-read",
           "tool_name": "getWarrantyTransactionsByOrderCode", "error_reason": "tool_error"}
    assert row["degraded"] is True and run_faults._select_faults([row]) == []
