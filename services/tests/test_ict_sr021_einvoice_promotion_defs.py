"""Spec ams-sr-02-1-aegis R-15 / R-16 / R-11, T-11 — the two read-only aegis servers SR-02.1
1.3.0 reads: ``ict-einvoice-read`` (ict-einvoice-integration-api: official + temporary
e-invoice by order code) and ``ict-promotion-read`` (ict-promotion-service: the CURRENT
configuration of a promotion by code). Contract = aegis commit 3597206.

Pinned (red when the property is broken):
  * ``library-ict-sales`` 1.4.0 APPENDS three definitions @1.0.0 after the published ones
    (one tool = one job, ``mcp_<server>_<tool>``, read L0, credential required, snake-case
    input → aegis camelCase argument, outputs = the fixture's allowlist, in order) and each
    passes the contract trial on the mock;
  * each fixture IS the aegis ``response.select``: exact field lists, every field optional +
    nullable, ``additionalProperties`` false; ``itemInputExcludes`` a FLAT list of codes;
  * R-11: no customer name / phone / mail / address / ID / receiver / items / link at any
    depth — only buyerTaxNumber + buyerCompany (company invoices); no creator / PIN / cost
    field of a promotion;
  * the golden records: issued personal (no buyer tax number), issued to a company, official
    error ⇒ temporary only, both error; the promotion records and the "unknown code" shape
    (code null, status 0, empty lists).
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-ict-sales"
EINV, PROMO = "ict-einvoice-read", "ict-promotion-read"
SKILLS = {
    (EINV, "getEInvoiceByTransCode"): (
        "mcp_ict_einvoice_read_get_e_invoice_by_trans_code", "order_code", "orderCode"),
    (EINV, "getTempEInvoiceByTransCode"): (
        "mcp_ict_einvoice_read_get_temp_e_invoice_by_trans_code", "order_code", "orderCode"),
    (PROMO, "getPromotionByCode"): (
        "mcp_ict_promotion_read_get_promotion_by_code", "promotion_code", "promotionCode"),
}
INVOICE = ["transactionCode", "form", "symBill", "numBill", "typeBill", "invoiceType",
           "delaySign", "invoiceDate", "status", "statusCQT", "sellerTaxNumber", "shopCode",
           "total", "buyerTaxNumber", "buyerCompany"]
PROMOTION = ["code", "name", "status", "fromDate", "toDate", "fromHour", "toHour", "channels",
             "orderTypes", "amountCondition", "shopConditions", "itemInputs",
             "itemInputExcludes", "paymentConditions", "installmentConditions",
             "regionConditions", "quota"]  # + aegis db8ab44 / 2c0af52
NESTED = {"amountCondition": ["type", "minAmount", "maxAmount"],
          "shopConditions": ["shopCode", "fromDate", "toDate"],
          "itemInputs": ["itemCode", "categoryCode", "brandCode", "quantity"],
          "paymentConditions": ["paymentType", "paymentForms"],
          "installmentConditions": ["tenures"],
          "regionConditions": ["regionCode", "provinceCode"],
          "quota": ["quantity", "limitQuantityShop"]}
#: Never across the aegis boundary (R-11).
FORBIDDEN = ("customername", "name_", "phone", "mobile", "address", "email", "mail", "passport",
             "idcard", "identity", "receiver", "items", "description", "link", "createdby",
             "updateby", "pincode", "cost", "image")


def _tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == name]
    return tool


def _entry(skill_id: str) -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == skill_id]
    return entry


def _names(node: dict):
    for key, prop in (node.get("properties") or {}).items():
        yield key
        yield from _names(prop)
    if isinstance(node.get("items"), dict):
        yield from _names(node["items"])


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def test_the_pack_appends_the_three_reads_and_keeps_the_published_ones():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.16.0"  # 1.5.0 SR-23.2, 1.6.0 #2083: reads after these, 1.7.0 #2129, 1.8.0 #2302, 1.9.0 INC-12.2, 1.10.0 INC-09.1, 1.11.0 INC-09.1 warranty array input (R-20); 1.12.0 #3064 soft warranty read; 1.13.0 #3151 warranty orderCode
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]][8:11] == [
        (sid, "1.0.0") for sid, _p, _a in SKILLS.values()]


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_the_definition_is_one_aegis_read(key, mock):
    server, name = key
    skill_id, param, arg = SKILLS[key]
    e, t = _entry(skill_id), _tool(server, name)
    assert (e["mcp_server"], e["tools"], e["status"], e["version"], e["credential"],
            e["delegation_level"]) == (server, [name], "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["verified_against"]) == ("read", "L0", None)
    spec = e["spec"]
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{name}"
    assert [p["name"] for p in e["parameters"]] == [param]
    (op,) = spec["operations"]
    assert (op["params"]["server"], op["params"]["tool"], op["params"]["arguments"]) == (
        server, name, {arg: "${" + param + "}"})
    assert list(t["input_schema"]["properties"]) == t["input_schema"]["required"] == [arg]
    props = t["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items()]
    assert trial(mock, e)


def test_each_fixture_is_the_aegis_select_field_for_field():
    for name in ("getEInvoiceByTransCode", "getTempEInvoiceByTransCode"):
        schema = _tool(EINV, name)["output_schema"]
        assert list(schema["properties"]) == INVOICE and schema["required"] == []
        assert all("null" in p["type"] for p in schema["properties"].values())
    schema = _tool(PROMO, "getPromotionByCode")["output_schema"]
    assert list(schema["properties"]) == PROMOTION and schema["required"] == []
    for key, fields in NESTED.items():
        prop = schema["properties"][key]
        node = prop["items"] if "items" in prop else prop
        assert list(node["properties"]) == fields and node["additionalProperties"] is False, key
    # aegis 3597206: itemInputExcludes is a flat list of item codes (a null item tolerated)
    assert schema["properties"]["itemInputExcludes"]["items"] == {"type": ["string", "null"]}
    # review P1-3 (#1810 precedent): the hub validates every answer — the DTO's types, permissive
    # where unverified: amountCondition.type is a STRING upstream, amounts may arrive as text
    amount = schema["properties"]["amountCondition"]["properties"]
    assert "string" in amount["type"]["type"] and {"number", "string"} <= set(
        amount["minAmount"]["type"]) and "null" in amount["maxAmount"]["type"]


def test_no_customer_or_internal_field_crosses_the_boundary():
    for server, name in SKILLS:
        found = [n for n in _names(_tool(server, name)["output_schema"])
                 if any(f in n.casefold() for f in FORBIDDEN)]
        assert found == [], (name, found)
    buyer = [n for n in INVOICE if n.startswith("buyer")]
    assert buyer == ["buyerTaxNumber", "buyerCompany"]  # B 05/11: company invoices only


def _call(mock, server: str, name: str, args: dict):
    out = mock.resolve_output(server, name, args)
    if "$tool_error" not in out:
        jsonschema.validate(out, _tool(server, name)["output_schema"])
    return out


def test_the_einvoice_golden_records(mock):
    off = lambda c: _call(mock, EINV, "getEInvoiceByTransCode", {"orderCode": c})  # noqa: E731
    tmp = lambda c: _call(mock, EINV, "getTempEInvoiceByTransCode", {"orderCode": c})  # noqa: E731
    assert set(off("X-MOCK-1")) == set(INVOICE)  # the default carries every field
    o = off("ICT-MOCK-0201")
    assert o["numBill"] and not {"buyerTaxNumber", "buyerCompany"} & set(o)  # personal
    o = off("ICT-MOCK-0205")
    assert o["buyerTaxNumber"] and o["buyerCompany"] and o["delaySign"] == 2
    for code in ("ICT-MOCK-0202", "ICT-MOCK-0204"):  # no official invoice ⇒ upstream 403
        assert off(code)["$tool_error"].startswith("call failed, status: 403")
    assert "numBill" not in tmp("ICT-MOCK-0202")  # a temporary invoice has no number
    assert tmp("ICT-MOCK-0204")["$tool_error"].startswith("call failed, status: 403")
    # golden modes: an official answer without a number; the temporary read failing
    assert "numBill" not in mock.resolve_output(EINV, "getEInvoiceByTransCode", {"orderCode": "x"},
                                                mode="__no_number__")
    assert "$tool_error" in mock.resolve_output(EINV, "getTempEInvoiceByTransCode",
                                                {"orderCode": "x"}, mode="__error__")


def test_the_promotion_golden_records(mock):
    km = lambda c: _call(mock, PROMO, "getPromotionByCode", {"promotionCode": c})  # noqa: E731
    assert set(km("X-MOCK-1")) == set(PROMOTION)
    assert km("KM-MOCK-01")["itemInputs"] == [{"itemCode": "MOCK-SKU-001", "quantity": 1}]
    assert km("KM-MOCK-02")["toDate"] < "2026-11-04"  # ended before ICT-MOCK-0201 was created
    assert [s["shopCode"] for s in km("KM-MOCK-03")["shopConditions"]] == ["SHOP-MOCK-09"]
    assert km("KM-MOCK-04")["itemInputExcludes"] == ["MOCK-SKU-001"]
    assert km("KM-MOCK-05")["amountCondition"]["minAmount"] == 10000000
    unknown = km("KM-MOCK-99")
    assert (unknown["code"], unknown["status"], unknown["itemInputs"]) == (None, 0, [])
    assert unknown["amountCondition"] is None  # aegis: a nullable object
    assert km("KM-MOCK-01")["toDate"].endswith("Z")  # Z dates read via the ISO-8601 column
    assert km("KM-MOCK-06")["fromHour"] == "8:00"  # normalised to 08:00 by the workflow
    k11 = km("KM-MOCK-11")
    assert k11["regionConditions"] and k11["quota"]["quantity"] == 100
    assert [i for i in k11["itemInputs"] if "itemCode" not in i] == [
        {"categoryCode": "CAT-MOCK-1", "brandCode": "BRAND-MOCK-1", "quantity": 1}]
    assert "$tool_error" in mock.resolve_output(PROMO, "getPromotionByCode",
                                                {"promotionCode": "KM-MOCK-98"})
