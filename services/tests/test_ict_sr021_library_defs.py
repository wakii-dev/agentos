"""Spec ams-sr-02-1-aegis R-10 / R-11, T-0 / T-1 / T-2 — the SR-02.1 (FADS) reads served by
aegis: ``ict-order-read.getOrderCheckSnapshot`` + ``getEInvoiceByOrderCode`` (same upstream
ict-be-rsa-v2-service) and the new server ``ict-payment-read.getPaymentByTransCode``
(ict-payment-gateway, another service ⇒ another aegis server).

Pinned (red when the property is broken):
  * ``library-ict-sales`` 1.2.0 APPENDS three definitions @1.0.0 (one tool = one job,
    ``mcp_<server>_<tool>``, ``library_key`` ``mcp:<server>.<tool>``, read L0, credential
    required, snake-case inputs mapped 1:1 to the aegis camelCase arguments, every output a
    field of the contract) and each passes the contract trial on the mock;
  * each fixture IS the aegis ``response.select`` of the spec §Design (T-0 allowlist): exact
    field lists at every level, every field optional + nullable, ``additionalProperties``
    false, no customer / employee-name / payment-secret field at any depth;
  * T-0 / AD-28: every field has the TYPE of the upstream DTO (``DTO_TYPES``) — orderType,
    isPromotion, isRatio and the invoice status are STRINGS; step, form, partnerId are numbers;
  * the synthetic golden records (ICT-MOCK-0201…0205, TXN-MOCK-0201…0203) and the aegis
    shapes: no order ⇒ ``{}``; no invoice ⇒ a tool error (upstream 400), never ``{}``;
    a transaction not found ⇒ ``{}``.
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-ict-sales"
ORDER, PAY = "ict-order-read", "ict-payment-read"
#: (server, tool) → (skill id, [(input, aegis argument, type)])
SKILLS = {
    (ORDER, "getOrderCheckSnapshot"): (
        "mcp_ict_order_read_get_order_check_snapshot", [("order_code", "orderCode", "string")]),
    (ORDER, "getEInvoiceByOrderCode"): (
        "mcp_ict_order_read_get_e_invoice_by_order_code",
        [("order_code", "orderCode", "string")]),
    (PAY, "getPaymentByTransCode"): (
        "mcp_ict_payment_read_get_payment_by_trans_code",
        [("payment_trans_code", "paymentTransCode", "string"),
         ("partner_id", "partnerId", "integer")]),
}
#: The T-0 allowlists (aegis response.select), in order.
SNAPSHOT = ["orderCode", "orderStatus", "orderStatusName", "orderType", "createdDate",
            "modifiedDate", "commitTime", "reasonCancel", "createdBy", "modifiedBy", "subTotal",
            "totalDiscount", "totalTax", "totalBill", "totalBillWithoutVoucher", "lines",
            "promotions", "employees"]
LINE = ["itemCode", "itemName", "quantity", "unitName", "price", "discount",
        "discountPromotion", "isPromotion", "priceAfterDiscount", "total", "totalBill",
        "lineNum", "comboSKU"]
PROMO = ["promotionCode", "promotionName", "discountCode", "discount", "isRatio", "programType",
         "itemCode", "quantity", "comboSKU", "createdDate"]
EMPLOYEE = ["employeeCode", "step", "createdDate", "orderCancelChannel"]
EINVOICE = ["version", "invoice"]
INVOICE = ["transactionCode", "numBill", "symBill", "form", "typeBill", "invoiceDate",
           "invoiceType", "invoiceTypeName", "status", "delaySign", "delaySignName",
           "taxNumber", "creationTime", "lastModificationTime"]
PAYMENT = ["partnerId", "partnerName", "orderCode", "shopCode", "amount", "status",
           "paymentCode", "paymentRequestCode", "paymentMethodId", "paymentTransCode",
           "requestTransCode", "resultTransCode", "installment", "createdDate", "modifiedDate"]
#: T-0 / AD-28 — JSON type per field from the source DTO (spec §Design "Kết quả T-0"):
#: ict-nest-oms create-order.dto.ts / common.dto.ts, ict-nest-invoice-v2
#: get-einvoice-info.dto.ts, ict-payment-gateway MerchantRequestDtos.cs.
DTO_TYPES = {
    ("snapshot", "orderType"): "string", ("snapshot", "reasonCancel"): "string",
    ("snapshot", "createdBy"): "string", ("snapshot", "orderStatus"): "integer",
    ("snapshot", "totalBill"): "number", ("snapshot", "subTotal"): "number",
    ("lines", "isPromotion"): "string", ("lines", "lineNum"): "number",
    ("lines", "quantity"): "number", ("promotions", "isRatio"): "string",
    ("promotions", "discount"): "number", ("employees", "step"): "integer",
    ("employees", "orderCancelChannel"): "number",
    ("invoice", "form"): "number", ("invoice", "invoiceType"): "number",
    ("invoice", "delaySign"): "number", ("invoice", "status"): "string",
    ("invoice", "numBill"): "string",
    ("payment", "partnerId"): "integer", ("payment", "status"): "integer",
    ("payment", "paymentMethodId"): "integer", ("payment", "amount"): "number",
    ("payment", "installment"): "boolean", ("payment", "createdDate"): "string",
}
#: Never across the aegis boundary (R-11): customer data, employee NAMES (codes are allowed),
#: the invoice link, the payment gateway's secrets / device / account fields.
FORBIDDEN = ("cust", "phone", "address", "email", "mail", "passport", "idnumber", "receiver",
             "employeename", "createdbyname", "modifiedbyname", "creationby",
             "lastmodificationby", "linkinvoice", "imei", "vendorcode", "securehash",
             "ipaddress", "paymenturl", "accountid", "extraproperties", "terminal",
             "installmentdata", "bank", "photo")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == name]
    return tool


def _entry(skill_id: str) -> dict:
    """The SR-02.1 definition @1.0.0 (the order snapshot also has @1.1.0, the soft read of
    #2083 — pinned in test_ams_log_trace_oms_steps)."""
    (entry,) = [e for e in load_pack(PACK_ID)["skills"]
                if e["skill_id"] == skill_id and e["version"] == "1.0.0"]
    return entry


def _levels() -> dict[str, dict]:
    snap = _tool(ORDER, "getOrderCheckSnapshot")["output_schema"]
    inv = _tool(ORDER, "getEInvoiceByOrderCode")["output_schema"]
    return {"snapshot": snap,
            **{k: snap["properties"][k]["items"] for k in ("lines", "promotions", "employees")},
            "einvoice": inv, "invoice": inv["properties"]["invoice"],
            "payment": _tool(PAY, "getPaymentByTransCode")["output_schema"]}


def test_the_pack_appends_the_three_reads_and_keeps_the_published_ones():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.13.0"  # 1.3.0 INC-21.1 … 1.8.0 #2302, 1.9.0 INC-12.2, 1.10.0 #2307, 1.11.0 INC-09.1; 1.12.0 #3064 soft warranty read; 1.13.0 #3151 warranty orderCode
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]][2:5] == [
        (sid, "1.0.0") for sid, _ in SKILLS.values()]


def test_the_payment_server_is_an_aegis_wire_server():
    doc = json.loads((FIXTURES / f"{PAY}.json").read_text(encoding="utf-8"))
    assert doc["server_key"] == PAY and [t["name"] for t in doc["tools"]] == [
        "getPaymentByTransCode"]
    assert doc["wire"] == {"mcp_path": f"/mcp/{PAY}", "annotations": False,
                           "output_schema": False, "structured_content": False}
    order = json.loads((FIXTURES / f"{ORDER}.json").read_text(encoding="utf-8"))
    assert [t["name"] for t in order["tools"]] == [
        "getOrderByOrderCode", "getOrderCheckSnapshot", "getEInvoiceByOrderCode",
        "getPosOrderStatus",  # #2307: INC-18.1 nháp 13 — POS read moved here from ict-pos-order-read
        "getOrderTraceByOrderCode"]  # INC-09.1: cùng server, đọc cứng theo vết đơn


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_the_definition_is_one_aegis_read_with_the_platform_labels(key):
    server, name = key
    skill_id, inputs = SKILLS[key]
    e, t = _entry(skill_id), _tool(server, name)
    assert (e["mcp_server"], e["tools"]) == (server, [name])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None  # no aegis probe yet (T-A / T-B)
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{name}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (n, ty, True) for n, _a, ty in inputs]
    assert [p["name"] for p in e["parameters"]] == [n for n, _a, _t in inputs]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, name, "none")
    assert op["params"]["arguments"] == {a: "${" + n + "}" for n, a, _t in inputs}
    schema = t["input_schema"]
    assert schema["additionalProperties"] is False
    assert list(schema["properties"]) == schema["required"] == [a for _n, a, _t in inputs]
    props = t["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items()]


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_definition_contract_on_the_mock(mock, key):
    assert trial(mock, _entry(SKILLS[key][0]))


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    """A definition promising a field aegis cuts (the employee's name) is refused."""
    broken = json.loads(json.dumps(_entry(SKILLS[(ORDER, "getOrderCheckSnapshot")][0])))
    broken["spec"]["outputs"].append({"name": "createdByName", "type": "string"})
    with pytest.raises(ContractTrialError, match="createdByName"):
        trial(mock, broken)


def test_each_fixture_is_the_aegis_select_field_for_field():
    lv = _levels()
    expected = {"snapshot": SNAPSHOT, "lines": LINE, "promotions": PROMO,
                "employees": EMPLOYEE, "einvoice": EINVOICE, "invoice": INVOICE,
                "payment": PAYMENT}
    for level, fields in expected.items():
        obj = lv[level]
        assert list(obj["properties"]) == fields, level
        assert obj["additionalProperties"] is False, level
        assert all("null" in p["type"] for p in obj["properties"].values()), level
    for top in ("snapshot", "einvoice", "payment"):
        assert lv[top]["required"] == []  # GJSON multipath omits a missing field


def test_every_field_has_the_dto_type():
    lv = _levels()
    assert {(lvl, f): lv[lvl]["properties"][f]["type"] for lvl, f in DTO_TYPES} == {
        k: [t, "null"] for k, t in DTO_TYPES.items()}


def test_no_personal_name_or_payment_secret_crosses_the_boundary():
    def names(node: dict):
        for key, prop in (node.get("properties") or {}).items():
            yield key
            yield from names(prop)
        if isinstance(node.get("items"), dict):
            yield from names(node["items"])

    for server, name in SKILLS:
        schema = _tool(server, name)["output_schema"]
        assert [n for n in names(schema) if any(f in n.casefold() for f in FORBIDDEN)] == []
        args = _tool(server, name)["input_schema"]["properties"]
        # a tool argument never carries an employee code or a tax number (spec §Design)
        assert not [a for a in args if "employee" in a.casefold() or "tax" in a.casefold()]


def _call(mock, server: str, name: str, args: dict):
    out = mock.resolve_output(server, name, args)
    if "$tool_error" not in out:
        jsonschema.validate(out, _tool(server, name)["output_schema"])
    return out


def test_the_snapshot_golden_records(mock):
    snap = lambda code: _call(mock, ORDER, "getOrderCheckSnapshot", {"orderCode": code})  # noqa: E731
    default = snap("X-MOCK-1")
    assert set(default) == set(SNAPSHOT)
    assert all(set(r) == set(LINE) for r in default["lines"][:1])
    assert set(default["promotions"][0]) == set(PROMO)
    assert set(default["employees"][0]) == set(EMPLOYEE)
    o = snap("ICT-MOCK-0201")
    assert o["orderStatus"] == 4 and [x["itemCode"] for x in o["lines"]] == [
        "MOCK-SKU-001", "MOCK-SKU-002"]
    assert [p["promotionCode"] for p in o["promotions"]] == ["KM-MOCK-01"]
    assert [e["step"] for e in o["employees"]] == [1, 2, 6]
    assert o["totalBill"] == sum(x["totalBill"] for x in o["lines"])
    o = snap("ICT-MOCK-0202")
    assert o["orderStatus"] == 1 and "promotions" not in o
    assert snap("ICT-MOCK-0203") == {}
    o = snap("ICT-MOCK-0204")
    assert o["orderStatus"] == 2 and o["reasonCancel"]
    assert [(e["step"], e["orderCancelChannel"]) for e in o["employees"]] == [(1, 0), (4, 2)]
    assert snap("ICT-MOCK-0205")["createdDate"].startswith("2026-10-01")
    # rsa-v2 recomputes totalBill net of vouchers (T-0): the default carries a voucher
    assert default["totalBill"] < default["totalBillWithoutVoucher"]


def test_the_einvoice_golden_records(mock):
    inv = lambda code: _call(mock, ORDER, "getEInvoiceByOrderCode", {"orderCode": code})  # noqa: E731
    default = inv("X-MOCK-1")
    assert set(default) == set(EINVOICE) and set(default["invoice"]) == set(INVOICE)
    o = inv("ICT-MOCK-0201")
    assert o["version"] == "invoice" and o["invoice"]["numBill"]
    assert "taxNumber" not in o["invoice"]  # a personal invoice
    o = inv("ICT-MOCK-0202")
    assert o["version"] == "preview" and "numBill" not in o["invoice"]  # not issued yet
    assert inv("ICT-MOCK-0205")["invoice"]["taxNumber"]  # a company invoice: MST shown
    for code in ("ICT-MOCK-0203", "ICT-MOCK-0204"):  # no invoice, no preview ⇒ upstream 400
        assert "RSA_EINVOICE_PREVIEW_NOT_FOUND" in inv(code)["$tool_error"]


def test_the_payment_golden_records(mock):
    pay = lambda code: _call(  # noqa: E731
        mock, PAY, "getPaymentByTransCode", {"paymentTransCode": code, "partnerId": 3})
    assert set(pay("X-MOCK-1")) == set(PAYMENT)
    assert pay("TXN-MOCK-0201")["orderCode"] == "ICT-MOCK-0201"
    assert pay("TXN-MOCK-0202")["orderCode"] == "ICT-MOCK-0299"  # another order
    assert pay("TXN-MOCK-0203") == {}


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_the_mock_serves_the_aegis_wire_and_refuses_a_wrong_argument(mock, key):
    """Like getOrderByOrderCode (test_mcp_catalog_aegis): no annotations / outputSchema on the
    wire (Higress), outside the agentos-mcps contract; exactly the declared arguments, all
    required — a missing, misspelt, extra or mistyped one fails on the mock."""
    server, name = key
    args = {a: ("TXN-MOCK-0201" if ty == "string" else 8) for _n, a, ty in SKILLS[key][1]}
    assert server not in mock.contract_server_keys()
    served = {t["name"]: t for t in mock.wire_tools(server)}[name]
    assert "annotations" not in served and "outputSchema" not in served
    assert served["inputSchema"]["required"] == list(args)
    mock.validate_arguments(server, name, args)
    first = next(iter(args))
    for bad in ({k: v for k, v in args.items() if k != first},
                {**{k: v for k, v in args.items() if k != first}, first.lower(): args[first]},
                {**args, "employeeCode": "NV-MOCK-001"},
                {**args, first: 1 if isinstance(args[first], str) else "x"}):
        with pytest.raises(jsonschema.ValidationError):
            mock.validate_arguments(server, name, bad)
