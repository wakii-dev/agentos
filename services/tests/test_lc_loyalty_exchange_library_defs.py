"""Spec ams-inc-15-2-aegis R-10, T-3 — the Long Châu loyalty exchange read served by aegis
(``library-lc`` 1.4.0: ``lc-loyalty-exchange-read.getLoyaltyExchangesByOrderCode``).

Pinned (red when the property is broken):
  * one definition = one tool = one job: ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, ``order_code`` → ``orderCode``;
    the definition passes the contract trial on the mock;
  * the three-way boundary contract: skill outputs == fixture ``output_schema`` keys == the
    aegis ``response.select`` (restated below), same order, same non-null type; every field
    optional and nullable (GJSON multipath omits a missing field); no customer field;
  * the synthetic cases the wf_ams_inc_15_2 golden is built on (booked, returned, mixed, used,
    booked status 5, none, default) and the order / customer / ledger rows of the same codes.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"
SKILL_ID = "mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code"
SERVER, TOOL = "lc-loyalty-exchange-read", "getLoyaltyExchangesByOrderCode"

#: aegis ``response.select`` (the boundary contract, restated on purpose).
SELECT = ["items"]
ITEM = ["seriesCode", "status", "statusName", "voucherName", "itemVoucherCode", "orderCode",
        "paymentCode", "point", "price", "discountType", "creationTime", "fromDate", "toDate",
        "usedDate", "isDeleted"]
CUSTOMER_FIELDS = {"custcode", "custname", "phone", "phonenumber", "customerphone",
                   "customername", "mobilephone"}

# the golden codes (fixture _comment): 23-digit codes of the non-existent shop 99001
BOOKED, RETURNED, MIXED, USED, BOOKED5, NONE = (f"99001{c:018d}" for c in range(1561, 1567))
CASES = (BOOKED, RETURNED, MIXED, USED, BOOKED5, NONE)
#: stage 2 (#2055): …1567 cancelled + USED record, …1568 cancelled + booked, no phone
STAGE2 = tuple(f"99001{c:018d}" for c in (1567, 1568))


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SKILL_ID]
    return entry


def _tool(server: str = SERVER, tool: str = TOOL) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (found,) = [t for t in doc["tools"] if t["name"] == tool]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


def _field_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def _answer(mock, server: str, tool: str, args: dict) -> dict:
    t = _tool(server, tool)
    out = mock.resolve_output(server, tool, args)
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def _exchanges(mock, code: str) -> list:
    return _answer(mock, SERVER, TOOL, {"orderCode": code})["items"]


def _klass(record: dict) -> str:
    """Spec R-4, restated: booked ⇔ not deleted ∧ status ∈ {2, 5}; cancelled ⇔ deleted ∨ 3."""
    if record.get("isDeleted") or record.get("status") == 3:
        return "cancelled"
    if record.get("status") in (2, 5):
        return "booked"
    return "used" if record.get("status") == 1 else "other"


def test_the_pack_appends_the_exchange_read_last_at_1_3_0():
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    # appended by 1.4.0 right after the 1.3.0 invoice read; later packs append after it (the
    # pack version is pinned by the newest contract test — 1.5.0 SR-22.3 buyer read, #2108)
    assert keys[keys.index((SKILL_ID, "1.0.0")) - 1] == (
        "mcp_lc_rsa_order_invoice_read_get_order_invoice", "1.0.0")
    assert len({(e["skill_id"], e["version"]) for e in pack["skills"]}) == len(pack["skills"])


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert SKILL_ID == f"mcp_{SERVER.replace('-', '_')}_" + "".join(
        f"_{c.lower()}" if c.isupper() else c for c in TOOL)
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None
    spec = e["spec"]
    assert spec["skill_id"] == SKILL_ID and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{SERVER}.{TOOL}"}
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("order_code", "string", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [("order_code", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", SERVER, TOOL, "none")
    assert op["params"]["arguments"] == {"orderCode": "${order_code}"}
    schema = t["input_schema"]
    assert (schema["required"], list(schema["properties"]), schema["additionalProperties"]) == (
        ["orderCode"], ["orderCode"], False)
    assert schema["properties"]["orderCode"]["type"] == "string"


def test_the_wire_is_aegis_shaped():
    doc = json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))
    assert doc["server_key"] == SERVER
    assert doc["wire"] == {"mcp_path": f"/mcp/{SERVER}", "annotations": False,
                           "output_schema": False, "structured_content": False}


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    outputs = _entry()["spec"]["outputs"]
    assert [o["name"] for o in outputs] == list(props) == SELECT
    assert [(o["name"], o["type"]) for o in outputs] == [(k, _non_null(props[k])) for k in SELECT]
    item = props["items"]["items"]["properties"]
    assert list(item) == ITEM
    assert {k: _non_null(item[k]) for k in ("status", "isDeleted", "point", "price")} == {
        "status": "integer", "isDeleted": "boolean", "point": "number", "price": "number"}


def test_every_field_is_optional_and_nullable_and_no_customer_field():
    schema = _tool()["output_schema"]
    assert (schema["required"], schema["additionalProperties"]) == ([], False)
    assert "null" in schema["properties"]["items"]["type"]
    inner = schema["properties"]["items"]["items"]
    assert inner["additionalProperties"] is False and "required" not in inner
    assert all("null" in p["type"] for p in inner["properties"].values())
    t = _tool()
    names = {n.casefold() for n in _field_names(
        [schema, t["fixtures"], t["fixture_overrides"]])}
    assert not names & CUSTOMER_FIELDS


def test_every_canned_answer_satisfies_the_contract():
    t = _tool()
    schema = t["output_schema"]
    for answer in [*t["fixtures"].values(), *t["fixture_overrides"].values()]:
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    assert set(t["fixture_overrides"]) == {*CASES, *STAGE2}


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "customerPhone", "type": "string"})
    with pytest.raises(ContractTrialError, match="customerPhone"):
        trial(mock, broken)


def test_the_golden_exchange_cases(mock):
    (booked,) = _exchanges(mock, BOOKED)
    assert set(booked) == set(ITEM) - {"usedDate"}  # every selected key but the use time
    assert (booked["status"], booked["statusName"], booked["isDeleted"]) == (2, "Unused", False)
    assert (booked["point"], booked["price"], booked["orderCode"]) == (1000, 10000, BOOKED)
    assert (booked["voucherName"], booked["itemVoucherCode"]) == (
        "PHIẾU MUA HÀNG ĐỔI ĐIỂM THƯỞNG", "00041902")
    assert booked["seriesCode"].startswith("LCP_MOCK")
    # the upstream filters IsDeleted false: a returned exchange never comes back, so it reads
    # exactly like an order that never had one
    assert _exchanges(mock, RETURNED) == _exchanges(mock, NONE) == []
    mixed = _exchanges(mock, MIXED)
    assert [(_klass(r), r["isDeleted"]) for r in mixed] == [("booked", False)] * 2
    assert len({r["seriesCode"] for r in mixed}) == 2
    (used,) = _exchanges(mock, USED)
    assert (_klass(used), used["statusName"]) == ("used", "Used") and used["usedDate"]
    (held,) = _exchanges(mock, BOOKED5)
    assert (held["status"], held["statusName"], _klass(held)) == (5, "Booked", "booked")
    assert _exchanges(mock, f"99001{1599:018d}") == []  # default: no exchange record
    every = [r for code in CASES for r in _exchanges(mock, code)]
    assert all(r["isDeleted"] is False for r in every)  # never true in a real answer


def test_the_golden_orders_customers_and_ledgers(mock):
    """The real CI shape of an order paid with a loyalty-exchange voucher: totalVoucher 0 and
    voucherSerials [] — the exchange record is the only evidence; the ledger never decides."""
    for code in CASES:
        order = _answer(mock, "lc-rsa-order-read", "getOrderHistory", {"orderCode": code})
        assert (order["orderCode"], order["totalVoucher"], order["voucherSerials"]) == (
            code, 0, [])
        assert (order["orderStatus"] == 2) is (code != USED)
    assert "reasonCancel" not in _answer(mock, "lc-rsa-order-read", "getOrderHistory",
                                         {"orderCode": USED})
    phones = {code: _answer(mock, "lc-rsa-order-customer-read", "getOrderCustomer",
                            {"orderCode": code}).get("phone") for code in CASES}
    assert phones[NONE] is None
    assert [phones[c] for c in CASES[:-1]] == [f"090****{n}" for n in range(171, 176)]
    ledger = _tool("lc-loyalty-point-read", "getPointTransactionsByPhone")["fixture_overrides"]
    assert {phones[c] for c in CASES[:-1]} <= set(ledger)

    def lines(code):
        out = _answer(mock, "lc-loyalty-point-read", "getPointTransactionsByPhone",
                      {"customerPhone": phones[code], "maxResultCount": 1000})
        return [i for i in out.get("items") or [] if i.get("transactionCode") == code]

    assert lines(BOOKED) == [] and lines(BOOKED5) == []
    # the ledger is secondary: the mixed order is still booked by its exchange records, though
    # its ledger shows a refund line
    for code in (RETURNED, MIXED):
        (refund,) = lines(code)
        assert (refund["transactionType"], refund["transactionSubType"]) == (1, 6)
    assert [i["transactionSubType"] for i in lines(USED)] == [2]
