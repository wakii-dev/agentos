"""Spec ams-inc-15-1-aegis R-2 / R-3 / R-4 / R-6, T-5 — the Long Châu order, order-customer,
voucher and point-ledger reads served by aegis (``library-lc`` 1.2.0).

Pinned (red when the property is broken):
  * one definition = one tool = one job on each aegis server ``lc-rsa-order-read``
    (``getOrderHistory``), ``lc-rsa-order-customer-read`` (``getOrderCustomer``),
    ``lc-voucher-read`` (``getVoucherBySeriesCode``) and ``lc-loyalty-point-read``
    (``getPointTransactionsByPhone``): ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, each snake-case input mapped to its
    aegis camelCase argument (optional inputs stay optional); every definition passes the
    contract trial on the mock;
  * the three-way boundary contract: the outputs the skill declares == the keys of the
    fixture's ``output_schema`` == the keys of the aegis ``response.select`` (restated below
    from connectors/aegis kong-routes tools.yaml, 2026-11-12), same order, same non-null type;
  * the order read carries no customer field; only the order-customer server answers the
    phone / name; the voucher and point reads answer no phone;
  * an unknown serial (upstream 404) reads as ``{items: [], found: false}``, never an error;
  * the synthetic records the wf_ams_inc_15_1 golden is built on (cancelled + serial, cancelled
    + totalVoucher without serial, not cancelled, refund line present / absent, a ledger longer
    than the page read, an unknown order).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_aegis_result import absent_output, upstream_status
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
ORDER_SELECT_V1 = ["orderCode", "orderStatus", "orderStatusName", "orderType", "orderChanel",
                   "shopCode", "shopName", "createdDate", "modifiedDate", "commitTime",
                   "reasonCancel", "createdBy", "modifiedBy", "total", "totalDiscount",
                   "totalVoucher", "totalTax", "totalBill", "remain", "isCOD", "amountCOD",
                   "voucherSerials", "timeline", "lines", "promotions", "employees", "payment",
                   "shipment"]
#: library-lc 1.11.0 (#2536 INC-24.1, spec ams-inc-24-1-aegis T-0c): the aegis select adds five
#: ecom keys right after orderChanel; @1.1.0 declares them, @1.0.0 stays the 28-key select.
ORDER_ECOM_KEYS = [("ecomDisplay", "integer"), ("fulfilment", "integer"),
                   ("pushedShopAt", "string"), ("ecomSource", "string"),
                   ("pushSourceType", "string")]
ORDER_SELECT = [*ORDER_SELECT_V1[:5], *(k for k, _ in ORDER_ECOM_KEYS), *ORDER_SELECT_V1[5:]]
ORDER_ID = "mcp_lc_rsa_order_read_get_order_history"
#: skill_id → its latest published version (default 1.0.0)
LATEST = {ORDER_ID: "1.1.0"}
TIMELINE = ["status", "statusName", "displayName", "originTime", "enable"]
PAYMENT = ["paymentCode", "isPayment", "isPaymentCompleted", "total", "remainingAmount",
           "totalCash", "totalVoucher", "methods"]
CUSTOMER_SELECT = ["orderCode", "custCode", "custName", "phone"]
#: ``#.{…}`` answers a bare array ⇒ the hub reads ``{items}``; ``found`` = the presence field.
VOUCHER_SELECT = ["items", "found"]
VOUCHER_ITEM = ["name", "voucherType", "voucherTypeName", "channelCode", "channelCodeName",
                "code", "codeName", "codeDiscountPercent", "codePrice", "codeMaxDiscountAmount",
                "codeDiscountTypeName", "sourceSeriesCode", "series"]
SERIES = ["seriesCode", "status", "statusName", "history"]
HISTORY = ["typeFunction", "typeFunctionName", "usedDate", "creationTime", "orderCode",
           "shopCode", "shopName", "paymentCode", "note"]
POINT_SELECT = ["totalCount", "items"]
POINT_ITEM = ["transactionCode", "description", "fromSystem", "transactionType",
              "transactionCodeType", "transactionSubType", "transactionDate",
              "transactionAmount", "transactionPoint", "actualPoint", "actualExpiredDate",
              "shopCode", "details"]
DETAIL = ["code", "name", "unitName", "quantity", "price", "finalPrice", "point",
          "voucherAmount", "voucherPoint"]

#: skill_id → (server, tool, [(input, aegis argument, type, required)], select keys)
DEFS = {
    "mcp_lc_rsa_order_read_get_order_history": (
        "lc-rsa-order-read", "getOrderHistory",
        [("order_code", "orderCode", "string", True), ("shop_code", "shopCode", "string", False)],
        ORDER_SELECT),
    "mcp_lc_rsa_order_customer_read_get_order_customer": (
        "lc-rsa-order-customer-read", "getOrderCustomer",
        [("order_code", "orderCode", "string", True)], CUSTOMER_SELECT),
    "mcp_lc_voucher_read_get_voucher_by_series_code": (
        "lc-voucher-read", "getVoucherBySeriesCode",
        [("series_code", "seriesCode", "string", True)], VOUCHER_SELECT),
    "mcp_lc_loyalty_point_read_get_point_transactions_by_phone": (
        "lc-loyalty-point-read", "getPointTransactionsByPhone",
        [("customer_phone", "customerPhone", "string", True),
         ("skip_count", "skipCount", "integer", False),
         ("max_result_count", "maxResultCount", "integer", False)], POINT_SELECT),
}
SKILL_IDS = list(DEFS)
SERVERS = [(s, t) for s, t, *_ in DEFS.values()]
#: Customer data that only the order-customer server may answer.
CUSTOMER_FIELDS = {"custcode", "custname", "phone", "phonenumber", "custaddress", "mobilephone",
                   "receivername", "receiverphone", "receiveraddress", "driverinfo",
                   "employeename", "createdbyname", "prescriptioncode", "prescriptionimage",
                   "licenseimage"}

# the golden codes (fixture _comment): 23-digit codes of the non-existent shop 99001
O1, O2, O3, O4, O5, O9 = (f"99001{c:018d}" for c in (1501, 1502, 1503, 1504, 1505, 1509))
REFUND = "Hoàn điểm voucher hủy đơn chưa hoàn tất"


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry(skill_id: str, version: str | None = None) -> dict:
    """The pack entry of ``skill_id`` at ``version`` (default: its latest published one)."""
    version = version or LATEST.get(skill_id, "1.0.0")
    (entry,) = [e for e in load_pack(PACK_ID)["skills"]
                if (e["skill_id"], e["version"]) == (skill_id, version)]
    return entry


def _tool(server: str, tool: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (found,) = [t for t in doc["tools"] if t["name"] == tool]
    return found


def _non_null(prop: dict) -> str:
    kind = prop["type"]
    return kind if isinstance(kind, str) else next(x for x in kind if x != "null")


def _canned(tool: dict) -> list:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


def _is_error(answer) -> bool:
    return isinstance(answer, dict) and set(answer) == {"$tool_error"}


def _field_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def test_the_pack_appends_the_four_reads_and_keeps_every_published_entry():
    """1.2.0 = the 1.1.0 entries unchanged (R-20, pinned in test_lc_library_defs) + four new
    definitions, one per aegis server, at 1.0.0; the 1.3.0 definition follows them (spec
    ams-inc-15-2-aegis, pinned in test_lc_loyalty_exchange_library_defs)."""
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    start = keys.index((SKILL_IDS[0], "1.0.0"))  # later packs append after them (1.3.0 …)
    assert keys[start:start + 4] == [(s, "1.0.0") for s in SKILL_IDS]
    assert len({(e["skill_id"], e["version"]) for e in pack["skills"]}) == len(pack["skills"])


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_the_definition_is_one_aegis_read_with_the_platform_labels(skill_id):
    server, tool, inputs, _select = DEFS[skill_id]
    e, t = _entry(skill_id), _tool(server, tool)
    assert skill_id == f"mcp_{server.replace('-', '_')}_" + "".join(
        f"_{c.lower()}" if c.isupper() else c for c in tool)
    assert (e["mcp_server"], e["tools"]) == (server, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", LATEST.get(skill_id, "1.0.0"), "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{server}.{tool}"}
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (name, kind, req) for name, _arg, kind, req in inputs]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [
        (name, req) for name, _arg, _kind, req in inputs]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, tool, "none")
    assert op["params"]["arguments"] == {arg: "${" + name + "}" for name, arg, *_ in inputs}
    assert t["input_schema"]["required"] == [arg for _n, arg, _k, req in inputs if req]
    assert list(t["input_schema"]["properties"]) == [arg for _n, arg, *_ in inputs]
    assert t["input_schema"]["additionalProperties"] is False


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select(skill_id):
    server, tool, _inputs, select = DEFS[skill_id]
    props = _tool(server, tool)["output_schema"]["properties"]
    outputs = _entry(skill_id)["spec"]["outputs"]
    assert [o["name"] for o in outputs] == list(props) == select
    assert [(o["name"], o["type"]) for o in outputs] == [(k, _non_null(props[k])) for k in select]


def test_the_order_history_1_1_0_only_adds_the_five_ecom_outputs_to_1_0_0():
    """#2536: @1.0.0 stays byte-identical (seven workflows pin it); @1.1.0 = the same
    definition + five optional outputs after orderChanel — a compatible minor, appended last."""
    from services.runtime.skills.versioning import infer_bump

    old, new = _entry(ORDER_ID, "1.0.0"), _entry(ORDER_ID, "1.1.0")
    assert [o["name"] for o in old["spec"]["outputs"]] == ORDER_SELECT_V1
    assert [(o["name"], o["type"]) for o in new["spec"]["outputs"][5:10]] == ORDER_ECOM_KEYS
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    strip = ("outputs", "mission", "operations")
    assert {k: v for k, v in old["spec"].items() if k not in strip} == {
        k: v for k, v in new["spec"].items() if k not in strip}
    assert old["spec"]["operations"] == [
        {**new["spec"]["operations"][0], "description": old["spec"]["operations"][0]["description"]}]
    assert {k: v for k, v in old.items() if k not in ("version", "spec")} == {
        k: v for k, v in new.items() if k not in ("version", "spec")}
    keys = [(e["skill_id"], e["version"]) for e in load_pack(PACK_ID)["skills"]]
    assert keys[-5] == (ORDER_ID, "1.1.0")  # 1.12.0 (#2536) appends the assignment tickets read after it
    props = _tool("lc-rsa-order-read", "getOrderHistory")["output_schema"]["properties"]
    assert all("null" in props[k]["type"] for k, _ in ORDER_ECOM_KEYS)
    assert {k: props[k]["type"] for k in ("ecomDisplay", "fulfilment")} == {
        "ecomDisplay": ["integer", "null"], "fulfilment": ["integer", "null"]}


def test_nested_objects_carry_exactly_the_selected_fields():
    order = _tool("lc-rsa-order-read", "getOrderHistory")["output_schema"]["properties"]
    assert list(order["timeline"]["items"]["properties"]) == TIMELINE
    assert list(order["payment"]["properties"]) == PAYMENT
    assert order["voucherSerials"] == {**order["voucherSerials"],
                                       "type": ["array", "null"], "items": {"type": "string"}}
    voucher = _tool("lc-voucher-read", "getVoucherBySeriesCode")["output_schema"]["properties"]
    item = voucher["items"]["items"]["properties"]
    assert list(item) == VOUCHER_ITEM
    assert list(item["series"]["items"]["properties"]) == SERIES
    assert list(item["series"]["items"]["properties"]["history"]["items"]["properties"]) == HISTORY
    points = _tool("lc-loyalty-point-read",
                   "getPointTransactionsByPhone")["output_schema"]["properties"]
    assert list(points["items"]["items"]["properties"]) == POINT_ITEM
    assert list(points["items"]["items"]["properties"]["details"]["items"]["properties"]) == DETAIL


@pytest.mark.parametrize(("server", "tool"), SERVERS)
def test_every_field_is_optional_and_nullable(server, tool):
    """GJSON multipath omits a missing field. The voucher read is a bare array (``items`` is
    always there); its absent answer is declared, the rest is optional and nullable."""
    schema = _tool(server, tool)["output_schema"]
    assert schema["additionalProperties"] is False

    def walk(props: dict) -> None:
        for name, prop in props.items():
            assert "null" in prop["type"], (server, name)
            inner = prop.get("items", prop)
            if isinstance(inner, dict) and "properties" in inner:
                assert inner["additionalProperties"] is False, (server, name)
                walk(inner["properties"])

    if server == "lc-voucher-read":
        assert schema["required"] == ["items"]
        assert (schema["x-agentos-absent-on"], schema["x-agentos-presence"]) == ([404], "found")
        walk(schema["properties"]["items"]["items"]["properties"])
    else:
        assert schema["required"] == []
        walk(schema["properties"])


@pytest.mark.parametrize(("server", "tool"), SERVERS)
def test_only_the_order_customer_server_answers_customer_data(server, tool):
    t = _tool(server, tool)
    names = [n.casefold() for n in (*_field_names(t["output_schema"]["properties"]),
                                    *_field_names(_canned(t)))]
    found = {n for n in names if n in CUSTOMER_FIELDS}
    if server == "lc-rsa-order-customer-read":
        assert found == {"custcode", "custname", "phone"}
    else:
        assert found == set(), server


@pytest.mark.parametrize(("server", "tool"), SERVERS)
def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field(server, tool):
    t = _tool(server, tool)
    schema = t["output_schema"]
    for answer in _canned(t):
        if not _is_error(answer):
            jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    assert set(default) == set(schema["properties"])


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_definition_contract_on_the_mock(mock, skill_id):
    assert trial(mock, _entry(skill_id))


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_an_output_outside_the_aegis_select_fails_the_trial(mock, skill_id):
    broken = copy.deepcopy(_entry(skill_id))
    broken["spec"]["outputs"].append({"name": "custAddress", "type": "string"})
    with pytest.raises(ContractTrialError, match="custAddress"):
        trial(mock, broken)


def _answer(mock, server: str, tool: str, args: dict):
    t = _tool(server, tool)
    out = mock.resolve_output(server, tool, args)
    if _is_error(out):
        return out
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def _order(mock, code):
    return _answer(mock, "lc-rsa-order-read", "getOrderHistory", {"orderCode": code})


def _customer(mock, code):
    return _answer(mock, "lc-rsa-order-customer-read", "getOrderCustomer", {"orderCode": code})


def _voucher(mock, serial):
    return _answer(mock, "lc-voucher-read", "getVoucherBySeriesCode", {"seriesCode": serial})


def _points(mock, phone):
    return _answer(mock, "lc-loyalty-point-read", "getPointTransactionsByPhone",
                   {"customerPhone": phone, "maxResultCount": 1000})


def _refunded(ledger: dict, code: str) -> bool:
    """The spec OQ-2 rule, restated: a type-1 / sub-6 line of the order with points > 0."""
    return any(i.get("transactionCode") == code and i.get("transactionType") == 1
               and i.get("transactionSubType") == 6 and (i.get("transactionPoint") or 0) > 0
               for i in ledger.get("items") or [])


def test_the_golden_orders(mock):
    o1, o2, o3 = _order(mock, O1), _order(mock, O2), _order(mock, O3)
    assert (o1["orderStatus"], o1["voucherSerials"]) == (2, ["VCMOCK1501"])
    assert o1["totalVoucher"] > 0
    assert [s["status"] for s in o1["timeline"]] == [1, 2]  # the cancel step is there
    # cancelled, paid partly by voucher, but RSA kept no serial: the key is ABSENT
    assert o2["orderStatus"] == 2 and o2["totalVoucher"] > 0 and "voucherSerials" not in o2
    assert o3["orderStatus"] != 2 and not o3["totalVoucher"] and "reasonCancel" not in o3
    assert _order(mock, O4)["voucherSerials"] == ["VCMOCK1599"]
    for unknown in (_order(mock, O9), _customer(mock, O9)):
        assert _is_error(unknown)
        assert upstream_status({"isError": True, "content": [
            {"type": "text", "text": unknown["$tool_error"]}]}) == 403


def test_the_golden_vouchers(mock):
    (used,) = _voucher(mock, "VCMOCK1501")["items"]
    (serial,) = used["series"]
    assert (serial["seriesCode"], serial["statusName"]) == ("VCMOCK1501", "Used")
    (use,) = [h for h in serial["history"] if h["typeFunctionName"] == "Used"]
    assert use["orderCode"] == O1 and use["usedDate"]
    assert [h["typeFunctionName"] for h in serial["history"]] == ["Created", "Activated", "Used"]
    # an unknown serial: the upstream 404 tool error reads as the declared absent answer
    unknown = _voucher(mock, "VCMOCK1599")
    status = upstream_status({"isError": True, "content": [
        {"type": "text", "text": unknown["$tool_error"]}]})
    assert status == 404 and "VOUCHER.PORTAL:00404" in unknown["$tool_error"]
    schema = _tool("lc-voucher-read", "getVoucherBySeriesCode")["output_schema"]
    assert absent_output(schema, status) == {"items": [], "found": False}
    assert _voucher(mock, "VCMOCK1501")["found"] is True


def test_the_golden_ledgers_follow_the_order_customer_chain(mock):
    phone = {code: _customer(mock, code)["phone"] for code in (O1, O2, O3, O4, O5)}
    points = _tool("lc-loyalty-point-read", "getPointTransactionsByPhone")
    assert set(phone.values()) <= set(points["fixture_overrides"])  # every chain has a ledger
    assert _refunded(_points(mock, phone[O1]), O1)
    (line,) = [i for i in _points(mock, phone[O1])["items"] if i["transactionCode"] == O1]
    assert (line["description"], line["fromSystem"]) == (REFUND, "LoyaltyApp")
    o2 = _points(mock, phone[O2])
    assert not _refunded(o2, O2)
    # a gift refund is type 1 / sub 6 too, but carries another code
    assert [i["transactionSubType"] for i in o2["items"] if i["transactionCode"] != O2
            and i["transactionType"] == 1].count(6) == 1
    assert not _refunded(_points(mock, phone[O4]), O4)
    longer = _points(mock, phone[O5])
    assert longer["totalCount"] > len(longer["items"]) and not _refunded(longer, O5)
    assert not [i for i in longer["items"] if i["transactionCode"] == O5]
