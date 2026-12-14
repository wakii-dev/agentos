"""Spec ams-inc-08-1-aegis (draft 3) R-2 / T-1 / T-2 — the FPTShop (RSA ICT) order read
served by aegis.

Pinned (red when the property is broken):
  * ``library-ict-sales``: one definition = one tool = one job on the aegis server
    ``ict-order-read`` (ict-be-rsa-v2-service), ``mcp_<server>_<tool>`` in snake case,
    ``library_key`` ``mcp:<server>.<tool>``, read L0, credential required (the runner's own
    lc-sso token, tenant fsh), the snake-case input mapped to the aegis camelCase argument,
    every declared output a field of the contract; it passes the contract trial on the mock;
  * the fixture IS the aegis ``response.select`` of the spec §Design, field for field, every
    field optional (GJSON multipath omits a missing one) and nullable, and no customer / employee / bank / photo field exists (cut at aegis);
  * the synthetic records the INC-08.1 golden is built on: ICT-MOCK-0801 paid, 0802 not paid,
    0803 no order (``{}``), 0804 an order without ``payments`` (key absent), 0805 partly paid;
  * draft 4 (R-8 / R-9, AD-20, T-11): the contract extended to the AD-20 allowlist (amounts per
    code, online status, dates, partner transaction codes, the OMS side ``omsPayments``) as
    ``@1.1.0`` beside the byte-identical ``@1.0.0``; amounts consistent per record (paid =
    total - remainingAmount); 0806 OMS amount mismatch, 0807 a code only OMS has, 0808 an
    unpaid code whose remainingAmount is null (never read as paid);
  * GitLab #1810: every draft-4 field has the TYPE of the upstream DTO (``DTO_TYPES``) —
    ``omsPayments[].paymentType`` / ``paymentStatus`` are numeric codes; an order shaped as
    ICT really answers passes the hub's output gate (``mcp_client_hub._validate``).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-ict-sales"
SERVER, TOOL, INPUT, ARG = "ict-order-read", "getOrderByOrderCode", "order_code", "orderCode"
SKILL_ID = "mcp_ict_order_read_get_order_by_order_code"
VERSIONS = ["1.0.0", "1.1.0"]
#: aegis response.select of the spec §Design (draft 3) — what @1.0.0 declares, verbatim.
ORDER_FIELDS_V1 = ["orderCode", "orderStatus", "orderStatusName", "orderType", "totalBill",
                   "total", "totalCustomerDeposit", "totalDepositRemain", "isCOD", "amountCOD",
                   "payments"]
#: The AD-20 allowlist (draft 4) — the boundary contract of the fixture and of @1.1.0.
ORDER_FIELDS = ["orderCode", "orderStatus", "orderStatusName", "orderType", "totalBill", "total",
                "totalCustomerDeposit", "totalCustomerDepositedAndPaid", "totalDepositRemain",
                "isCOD", "amountCOD", "payments", "omsPayments"]
PAYMENT_FIELDS = {"paymentCode", "isPayment", "total", "remainingAmount", "totalCash",
                  "totalVoucher", "totalCod", "onlineStatus", "onlinePartner", "methods"}
METHOD_FIELDS = {"name", "paymentMethodId", "paymentRequestCode", "amount", "details"}
DETAIL_FIELDS = {"amount", "createdDate", "transactionVendor"}
OMS_FIELDS = {"paymentCode", "total", "paymentType", "paymentStatus", "paymentDate"}
#: #1810 — the draft-4 fields' JSON type as the upstream DTO declares it (spec
#: ams-inc-08-1-aegis AD-28). ict-nest-oms ``packages/oms/lib/dto/common.dto.ts``
#: ``OrderPaymentLib`` :342-360 (aegis renames paymentAmount → total, AD-19);
#: ict-be-rsa-v2-service ``src/modules/orders/dto/get-order-es.dto.ts`` ``OrderData`` :65,
#: ``PaymentDetail`` :99-114, ``MethodDeposit`` :116-131, ``PaymentData`` :160.
DTO_TYPES = {
    ("omsPayments", "paymentCode"): "string", ("omsPayments", "total"): "number",
    ("omsPayments", "paymentType"): "number", ("omsPayments", "paymentStatus"): "number",
    ("omsPayments", "paymentDate"): "string",
    ("order", "totalCustomerDepositedAndPaid"): "number",
    ("payments", "onlineStatus"): "string", ("payments", "onlinePartner"): "string",
    ("methods", "paymentRequestCode"): "string",
    ("details", "amount"): "number", ("details", "createdDate"): "string",
    ("details", "transactionVendor"): "string",
}
#: Name fragments of personal / employee / bank data that must never cross the aegis
#: boundary (``totalCustomerDeposit`` is an amount, so the bare word "customer" is not one).
PII_FRAGMENTS = ("customername", "customercode", "customerphone", "receiver", "employee",
                 "casher", "createby", "phone", "address", "email", "bank", "account",
                 "cardnumber", "idcard", "photo", "image")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entries() -> list[dict]:
    return load_pack(PACK_ID)["skills"]


def _entry(version: str = VERSIONS[-1]) -> dict:
    (entry,) = [e for e in _entries() if e["skill_id"] == SKILL_ID and e["version"] == version]
    return entry


def _tool() -> dict:
    doc = json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))
    # the server also serves the SR-02.1 reads (test_ict_sr021_library_defs.py)
    (tool,) = [t for t in doc["tools"] if t["name"] == TOOL]
    return tool


def test_the_pack_ships_exactly_the_one_read_shared_like_every_library():
    """The order read (both versions) first, byte-for-byte; 1.2.0 only APPENDS the SR-02.1
    definitions (spec ams-sr-02-1-aegis T-2, pinned in test_ict_sr021_library_defs.py)."""
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.14.0"  # 1.3.0 INC-21.1; 1.4.0 SR-02.1; 1.5.0 SR-23.2; 1.6.0 #2083; 1.7.0 #2129; 1.8.0 INC-12.1 ict-pis-read; 1.9.0 INC-12.2 ict-pis-portal-read; 1.10.0 INC-09.1 trace/warranty/return; 1.11.0 INC-09.1 warranty array input (R-20 rename); 1.12.0 #3064 soft warranty read; 1.13.0 #3151 warranty orderCode
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]][:2] == [
        (SKILL_ID, v) for v in VERSIONS]


def test_the_new_version_only_adds_outputs_to_the_published_one():
    """@1.0.0 stays the draft-3 select (the W2 pack pins it; a published definition never
    changes); @1.1.0 = the same definition + the AD-20 outputs, a compatible minor."""
    from services.runtime.skills.versioning import infer_bump

    old, new = _entry("1.0.0")["spec"], _entry("1.1.0")["spec"]
    assert [o["name"] for o in old["outputs"]] == ORDER_FIELDS_V1
    assert [o["name"] for o in new["outputs"]] == ORDER_FIELDS
    assert infer_bump(old, new) == "minor"
    strip = ("outputs", "mission", "operations")
    assert {k: v for k, v in old.items() if k not in strip} == {
        k: v for k, v in new.items() if k not in strip}
    assert old["operations"][0]["params"] == new["operations"][0]["params"]


@pytest.mark.parametrize("version", VERSIONS)
def test_the_definition_is_one_aegis_read_with_the_platform_labels(version):
    e, t = _entry(version), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", version, "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == SKILL_ID and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["required"]) for i in spec["inputs"]] == [(INPUT, True)]
    assert [p["name"] for p in e["parameters"]] == [INPUT]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", SERVER, TOOL, "none")
    assert op["params"]["arguments"] == {ARG: "${" + INPUT + "}"}
    assert t["input_schema"]["required"] == [ARG]
    props = t["output_schema"]["properties"]
    names = [o["name"] for o in spec["outputs"]]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items() if k in names]
    if version == VERSIONS[-1]:
        assert names == list(props)


@pytest.mark.parametrize("version", VERSIONS)
def test_definition_contract_on_the_mock(mock, version):
    assert trial(mock, _entry(version))


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    """A definition promising a field aegis cuts (the cashier's name) is refused."""
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "casher", "type": "string"})
    with pytest.raises(ContractTrialError, match="casher"):
        trial(mock, broken)


def test_the_fixture_is_the_aegis_select_field_for_field():
    schema = _tool()["output_schema"]
    assert list(schema["properties"]) == ORDER_FIELDS
    assert schema["required"] == []  # GJSON multipath omits a missing field: all optional
    payment = schema["properties"]["payments"]["items"]
    method = payment["properties"]["methods"]["items"]
    oms = schema["properties"]["omsPayments"]["items"]
    detail = method["properties"]["details"]["items"]
    assert set(detail["properties"]) == DETAIL_FIELDS
    assert set(payment["properties"]) == PAYMENT_FIELDS
    assert set(method["properties"]) == METHOD_FIELDS
    assert set(oms["properties"]) == OMS_FIELDS
    for obj in (schema, payment, method, oms, detail):
        assert obj["additionalProperties"] is False
        assert all("null" in p["type"] for p in obj["properties"].values())
    assert payment["properties"]["isPayment"]["type"] == ["boolean", "null"]
    assert method["properties"]["amount"]["items"]["type"] == ["number", "null"]
    # AD-21: one object per payment detail (parallel GJSON arrays would misalign)
    assert method["properties"]["details"]["type"] == ["array", "null"]
    # AD-19: the OMS amount is renamed at aegis so the reconcile compares `total` both sides
    assert oms["properties"]["total"]["type"] == payment["properties"]["total"]["type"]
    assert "x-agentos-absent-on" not in schema  # no not-found contract before an aegis probe


def test_no_personal_employee_or_bank_field_crosses_the_boundary():
    def names(schema: dict):
        for key, prop in (schema.get("properties") or {}).items():
            yield key
            yield from names(prop)
        if isinstance(schema.get("items"), dict):
            yield from names(schema["items"])

    bad = [n for n in names(_tool()["output_schema"])
           if any(f in n.casefold() for f in PII_FRAGMENTS)]
    assert bad == []


def _order(mock, code: str) -> dict:
    out = mock.resolve_output(SERVER, TOOL, {ARG: code})
    jsonschema.validate(out, _tool()["output_schema"])
    return out


def test_the_golden_records(mock):
    """The five INC-08.1 cases (stage 2 golden) and the default the contract trial reads."""
    def flags(code: str):
        return [(p["isPayment"], p["remainingAmount"] > 0) for p in _order(mock, code)["payments"]]

    assert flags("ICT-MOCK-0801") == [(True, False)]
    assert flags("ICT-MOCK-0802") == [(False, True)]
    o = _order(mock, "ICT-MOCK-0802")
    assert o["payments"][0]["remainingAmount"] == o["payments"][0]["total"]
    assert _order(mock, "ICT-MOCK-0803") == {}  # GJSON multipath omits every missing key
    o = _order(mock, "ICT-MOCK-0804")
    assert o["orderCode"] == "ICT-MOCK-0804" and "payments" not in o
    assert flags("ICT-MOCK-0805") == [(True, False), (False, True)]
    default = _order(mock, "X-MOCK-1")
    assert set(default) == set(ORDER_FIELDS) and all(v is not None for v in default.values())
    assert flags("X-MOCK-1") == [(True, False)]
    # the contract trial sees every nested field too
    (pay,) = default["payments"]
    assert set(pay) == PAYMENT_FIELDS and set(pay["methods"][0]) == METHOD_FIELDS
    assert set(pay["methods"][0]["details"][0]) == DETAIL_FIELDS
    assert set(default["omsPayments"][0]) == OMS_FIELDS


def _paid(order: dict) -> int:
    return sum(p["total"] - p["remainingAmount"] for p in order["payments"])


def _by_code(rows: list[dict]) -> dict:
    return {r["paymentCode"]: r["total"] for r in rows}


@pytest.mark.parametrize("code", ["X-MOCK-1", "ICT-MOCK-0801", "ICT-MOCK-0802",
                                  "ICT-MOCK-0805"])
def test_amounts_are_consistent_and_oms_matches_the_gateway(mock, code):
    """R-8: paid = total - remainingAmount per code; the order's deposited-and-paid total is
    their sum; the OMS side records the same codes and amounts (R-9 ``match``)."""
    o = _order(mock, code)
    assert o["totalCustomerDepositedAndPaid"] == _paid(o)
    assert _by_code(o["omsPayments"]) == _by_code(o["payments"])
    for p in o["payments"]:
        assert sum(sum(m["amount"]) for m in p["methods"]) == p["total"] - p["remainingAmount"]
        for m in p["methods"]:  # details align with amount[], one object per detail
            assert [x["amount"] for x in m["details"]] == m["amount"]


def test_two_methods_on_one_code_for_the_join(mock):
    (p,) = _order(mock, "ICT-MOCK-0801")["payments"]
    assert [m["name"] for m in p["methods"]] == ["Tiền mặt", "Chuyển khoản"]
    a, _b = _order(mock, "ICT-MOCK-0805")["payments"]
    assert [m["name"] for m in a["methods"]] == ["Tiền mặt", "Voucher"]
    assert (a["totalCash"], a["totalVoucher"]) == tuple(m["amount"][0] for m in a["methods"])
    # a detail without transactionVendor (cash) keeps its other fields: shown "chưa có"
    cash, transfer = p["methods"]
    assert "transactionVendor" not in cash["details"][0] and cash["details"][0]["createdDate"]
    assert transfer["details"][0]["transactionVendor"] == "TXN-MOCK-0801-2"


def test_the_reconcile_records(mock):
    """R-9: 0806 the same code, a different amount; 0807 a code only OMS has."""
    o = _order(mock, "ICT-MOCK-0806")
    assert flags_of(o) == [(True, 0)]
    gw, om = _by_code(o["payments"]), _by_code(o["omsPayments"])
    assert set(gw) == set(om) == {"PAY-MOCK-0806"} and gw != om
    o = _order(mock, "ICT-MOCK-0807")
    assert flags_of(o) == [(True, 0)]
    gw, om = _by_code(o["payments"]), _by_code(o["omsPayments"])
    assert set(om) - set(gw) == {"PAY-MOCK-0807X"} and set(gw) < set(om)
    assert all(gw[k] == om[k] for k in gw)


def test_an_unpaid_code_without_remaining_amount_is_not_read_as_paid(mock):
    """0808 (AD-18): remainingAmount null and isPayment false — total - remainingAmount has
    no value ("chưa có"), never the full amount."""
    o = _order(mock, "ICT-MOCK-0808")
    assert flags_of(o) == [(False, None)]
    assert o["totalCustomerDepositedAndPaid"] == 0


def flags_of(order: dict) -> list:
    return [(p["isPayment"], p["remainingAmount"]) for p in order["payments"]]


def _objects(schema: dict) -> dict[str, dict]:
    """The contract's object levels by name (``order`` = the top level)."""
    payment = schema["properties"]["payments"]["items"]
    method = payment["properties"]["methods"]["items"]
    return {"order": schema, "payments": payment, "methods": method,
            "details": method["properties"]["details"]["items"],
            "omsPayments": schema["properties"]["omsPayments"]["items"]}


def test_every_draft4_field_has_the_dto_type():
    """#1810: the draft-4 fields came from a field report without types; each one now
    carries the upstream DTO's type (+ null: GJSON may omit it, AD-14)."""
    levels = _objects(_tool()["output_schema"])
    assert {(lvl, f): levels[lvl]["properties"][f]["type"] for lvl, f in DTO_TYPES} == {
        k: [t, "null"] for k, t in DTO_TYPES.items()}


def test_an_order_as_ict_answers_it_passes_the_hub_output_gate(mock):
    """#1810, the CI failure verbatim: ICT answers ``paymentType: 1, paymentStatus: 4``
    (1 = payment, 4 = completed, as be-rsa-v2 reads them) — the hub's gate accepts it (it
    refused every real order with "paymentType: 1 is not of type 'string', 'null'"),
    and every mock record carries numeric codes too."""
    from services.runtime.tools.mcp_client_hub import _validate
    from services.runtime.tools.mcp_wire import contract_view

    schema = _tool()["output_schema"]
    order = {**_order(mock, "ICT-MOCK-0801"), "omsPayments": [
        {"paymentCode": "PAY-MOCK-0801", "total": 2390000, "paymentType": 1,
         "paymentStatus": 4, "paymentDate": "2026-10-21T09:12:00"}]}
    _validate(contract_view(order, schema), schema, what="Kết quả trả về")
    for code in ("X-MOCK-1", *(f"ICT-MOCK-08{n:02d}" for n in (1, 2, 5, 6, 7, 8))):
        for row in _order(mock, code)["omsPayments"]:
            assert all(isinstance(row[k], int) for k in ("paymentType", "paymentStatus"))


# ── INC-21.1 (spec ams-inc-21-1-aegis R-1 / R-8 / R-9, T-1 / T-2) ─────────────────────────
#: The aegis reads of "không in được boom": ict-boom-read (ict-be-rsa-v2-service, aegis !195)
#: and ict-pim-category-read (be-pim-product-v2, aegis !197). library-ict-sales 1.3.0 APPENDS
#: them @1.0.0 after the SR-02.1 reads; one tool = one job, snake-case input → aegis argument.
BOOM, PIM = "ict-boom-read", "ict-pim-category-read"
RSA_PRODUCT = (BOOM, "getProductBySku")  # #2129: step 4.2 through be-rsa-v2 (product-redis), flat
INC21_SKILLS = {
    (BOOM, "getBoomStatus"): ("mcp_ict_boom_read_get_boom_status",
                              [("shop_code", "shopCode"), ("item_code", "itemCode")]),
    (BOOM, "getShopStock"): ("mcp_ict_boom_read_get_shop_stock",
                             [("shop_code", "shopCode"), ("item_code", "itemCode")]),
    (PIM, "getProductCategories"): ("mcp_ict_pim_category_read_get_product_categories",
                                    [("sku", "sku")]),
}
#: library 1.7.0 APPENDS this one @1.0.0 (the PIM skill above stays published, immutable).
RSA_SKILLS = {RSA_PRODUCT: ("mcp_ict_boom_read_get_product_by_sku", [("sku", "sku")])}
ALL_SKILLS = {**INC21_SKILLS, **RSA_SKILLS}
#: aegis response.select (kong-routes/apis/ict-be-rsa-v2-service + ict-pim-product-v2-node
#: tools.yaml), in order, at every level.
INC21_FIELDS = {
    "boom": ["totalCount", "items"],
    "boom_item": ["itemCode", "itemName", "industryCode", "industryName", "productTypeCode",
                  "productTypeName", "price", "finalPrice", "finalPriceHotSale",
                  "hotSalePromotionCode", "priceChangeDate", "lastModificationTime", "isDemo",
                  "templates"],
    "template": ["groupCode", "code", "typePrintBoomCode"],
    "stock": ["inventories"],
    "stock_row": ["itemCode", "whsCode", "whsName", "onHand", "qtyAvailable", "onOrder",
                  "qtyOrder"],
    "pim": ["items"],
    "pim_item": ["skuCode", "skuName", "categories"],
    "category": ["level", "code", "name"],
    # #2129: be-rsa-v2 product-redis, ONE flat object (never rootIndustry / rootProductType)
    "product": ["skuCode", "skuName", "industryCode", "industryName", "productTypeCode",
                "productTypeName"],
}
#: JSON type per field from the source DTOs (aegis openapi.yaml: BoomData, BoomTemplate,
#: StockLib, GetRootCategoriesBySkusRes, CategoryBySkusDto — bài học #1810).
INC21_DTO_TYPES = {
    ("boom", "totalCount"): "number", ("boom_item", "price"): "number",
    ("boom_item", "finalPrice"): "number", ("boom_item", "finalPriceHotSale"): "number",
    ("boom_item", "isDemo"): "boolean", ("boom_item", "industryCode"): "string",
    ("boom_item", "lastModificationTime"): "string",
    ("boom_item", "hotSalePromotionCode"): "string",
    ("template", "groupCode"): "string", ("template", "typePrintBoomCode"): "string",
    ("stock_row", "whsCode"): "string", ("stock_row", "onHand"): "number",
    ("stock_row", "qtyAvailable"): "number", ("stock_row", "onOrder"): "number",
    ("stock_row", "qtyOrder"): "number", ("category", "level"): "number",
    ("category", "code"): "string", ("pim_item", "skuCode"): "string",
    ("product", "skuCode"): "string", ("product", "industryCode"): "string",
    ("product", "productTypeCode"): "string",
}
#: Cut at aegis (R-9): template attributes, installments, promotion texts, coupons, brand, model,
#: the online catalogue tree; and never a customer / employee field.
INC21_FORBIDDEN = ("attribute", "installment", "promotiontext", "coupon", "voucher", "brand",
                   "model", "rootcategor", "rootindustry", "rootproduct", "displayname", "screensize", "cust", "phone",
                   "employee", "email", "address")


def _fixture_tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == name)


def _inc21_levels() -> dict[str, dict]:
    boom = _fixture_tool(BOOM, "getBoomStatus")["output_schema"]
    stock = _fixture_tool(BOOM, "getShopStock")["output_schema"]
    pim = _fixture_tool(PIM, "getProductCategories")["output_schema"]
    product = _fixture_tool(*RSA_PRODUCT)["output_schema"]
    item = boom["properties"]["items"]["items"]
    pim_item = pim["properties"]["items"]["items"]
    return {"boom": boom, "boom_item": item, "template": item["properties"]["templates"]["items"],
            "stock": stock, "stock_row": stock["properties"]["inventories"]["items"],
            "pim": pim, "pim_item": pim_item,
            "category": pim_item["properties"]["categories"]["items"], "product": product}


def _inc21_entry(skill_id: str) -> dict:
    (entry,) = [e for e in _entries() if e["skill_id"] == skill_id]
    return entry


def test_inc21_reads_are_appended_and_the_published_ones_stay():
    pack = load_pack(PACK_ID)
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]][5:8] == [
        (sid, "1.0.0") for sid, _ in INC21_SKILLS.values()]


def test_the_rsa_product_read_is_appended_once_and_the_pim_one_stays_published():
    """#2129 (library 1.7.0): ONE new definition @1.0.0 after the #2083 one; the PIM definition the
    workflow no longer calls is still there, same version (a published version is immutable)."""
    ids = [(e["skill_id"], e["version"]) for e in load_pack(PACK_ID)["skills"]]
    new = (RSA_SKILLS[RSA_PRODUCT][0], "1.0.0")
    assert ids.count(new) == 1 and ids.index(new) > ids.index(
        ("mcp_ict_order_read_get_order_check_snapshot", "1.1.0"))
    assert (INC21_SKILLS[(PIM, "getProductCategories")][0], "1.0.0") in ids
    assert _inc21_entry(new[0])["mcp_server"] == BOOM  # home = the server already granted


@pytest.mark.parametrize("key", list(ALL_SKILLS), ids=lambda k: k[1])
def test_inc21_definition_is_one_aegis_read(key):
    server, name = key
    skill_id, inputs = ALL_SKILLS[key]
    e, t = _inc21_entry(skill_id), _fixture_tool(server, name)
    assert (e["mcp_server"], e["tools"]) == (server, [name])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None  # no call on the aegis CI gateway yet (T-7)
    spec = e["spec"]
    assert (spec["skill_id"], spec["skill_type"]) == (skill_id, "fetch")
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{name}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (n, "string", True) for n, _a in inputs]
    (op,) = spec["operations"]
    assert (op["params"]["server"], op["params"]["tool"], op["params"]["idempotency"]) == (
        server, name, "none")
    assert op["params"]["arguments"] == {a: "${" + n + "}" for n, a in inputs}
    schema = t["input_schema"]
    assert schema["additionalProperties"] is False
    assert list(schema["properties"]) == schema["required"] == [a for _n, a in inputs]
    props = t["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items()]


@pytest.mark.parametrize("key", list(ALL_SKILLS), ids=lambda k: k[1])
def test_inc21_definition_contract_on_the_mock(mock, key):
    assert trial(mock, _inc21_entry(ALL_SKILLS[key][0]))


def test_inc21_an_output_aegis_cuts_fails_the_trial(mock):
    broken = copy.deepcopy(_inc21_entry("mcp_ict_pim_category_read_get_product_categories"))
    broken["spec"]["outputs"].append({"name": "rootCategories", "type": "array"})
    with pytest.raises(ContractTrialError, match="rootCategories"):
        trial(mock, broken)


def test_inc21_the_rsa_product_output_aegis_cuts_fails_the_trial(mock):
    """#2129: rootIndustry is the other tree (a laptop: industry 05, rootIndustry 04) — a definition
    that declares it is refused by the contract trial."""
    broken = copy.deepcopy(_inc21_entry(RSA_SKILLS[RSA_PRODUCT][0]))
    broken["spec"]["outputs"].append({"name": "rootIndustry", "type": "object"})
    with pytest.raises(ContractTrialError, match="rootIndustry"):
        trial(mock, broken)


def test_inc21_fixtures_are_the_aegis_select_field_for_field():
    levels = _inc21_levels()
    for level, fields in INC21_FIELDS.items():
        obj = levels[level]
        assert list(obj["properties"]) == fields, level
        assert obj["additionalProperties"] is False, level
        assert all("null" in p["type"] for p in obj["properties"].values()), level
    for top in ("boom", "stock", "pim", "product"):
        assert levels[top]["required"] == []  # GJSON multipath omits a missing field


def test_inc21_every_field_has_the_dto_type():
    levels = _inc21_levels()
    assert {(lvl, f): levels[lvl]["properties"][f]["type"] for lvl, f in INC21_DTO_TYPES} == {
        k: [t, "null"] for k, t in INC21_DTO_TYPES.items()}


def test_inc21_no_cut_or_personal_field_crosses_the_boundary():
    def names(node: dict):
        for key, prop in (node.get("properties") or {}).items():
            yield key
            yield from names(prop)
        if isinstance(node.get("items"), dict):
            yield from names(node["items"])

    for server, name in ALL_SKILLS:
        schema = _fixture_tool(server, name)["output_schema"]
        assert [n for n in names(schema) if any(f in n.casefold() for f in INC21_FORBIDDEN)] == []


def _inc21_call(mock, server: str, name: str, args: dict):
    out = mock.resolve_output(server, name, args)
    if "$tool_error" not in out:
        jsonschema.validate(out, _fixture_tool(server, name)["output_schema"])
    return out


def test_inc21_golden_records(mock):
    """The synthetic records the INC-21.1 golden is built on (shop 99901, SKU 990001xx)."""
    def groups(sku):
        out = _inc21_call(mock, BOOM, "getBoomStatus", {"shopCode": "99901", "itemCode": sku})
        return out["totalCount"], sorted(t["groupCode"] for i in out["items"]
                                         for t in i.get("templates") or [])

    def stock(sku, shop="99901"):
        out = _inc21_call(mock, BOOM, "getShopStock", {"shopCode": shop, "itemCode": sku})
        return out.get("$tool_error") or {r["whsCode"]: r["onHand"] for r in out["inventories"]}

    def levels(sku):
        out = _inc21_call(mock, PIM, "getProductCategories", {"sku": sku})
        return [(c["level"], c["code"]) for i in out["items"] for c in i["categories"]]

    all3 = ["BoomCauHinh", "BoomGia", "BoomGia_Hotsale"]
    assert groups("99000101") == (1, all3) and stock("99000101") == {"99901010": 5}
    assert groups("99000102") == (0, []) and stock("99000102") == {"99901010": 3}
    assert groups("99000103") == (1, ["BoomCauHinh"])
    assert groups("99000104") == (1, ["BoomCauHinh", "BoomGia"])
    assert groups("99000105") == (1, ["BoomGia", "BoomGia_Hotsale"])
    assert groups("99000106") == (1, all3) and stock("99000106") == {"99901060": 1}
    assert groups("99000107") == (0, []) and stock("99000107") == {}
    assert stock("99000108") == {"99901010": 0, "99901051": 1}
    for sku, shop in (("99000109", "99901"), ("99000101", "99909")):
        assert "RSA_ADJUST_ORDER_SHOP_CODE_WRONG" in stock(sku, shop)
    boom = _inc21_call(mock, BOOM, "getBoomStatus", {"shopCode": "99901", "itemCode": "99000103"})
    assert boom["items"][0]["price"] == 0 and "hotSalePromotionCode" not in boom["items"][0]
    boom = _inc21_call(mock, BOOM, "getBoomStatus", {"shopCode": "99901", "itemCode": "99000104"})
    assert "hotSalePromotionCode" not in boom["items"][0]
    # PIM: level order is NOT by level (R-4); 04 = Máy cũ; an unknown SKU ⇒ items []
    assert levels("99000101") == [(2, "202"), (3, "20201"), (1, "02")]
    assert dict(levels("99000106"))[1] == "04"
    assert _inc21_call(mock, PIM, "getProductCategories", {"sku": "99000110"}) == {"items": []}
    # #2129 getProductBySku: ONE flat object, level 1 = industry, level 2 = product type; 04 = Máy cũ;
    # an unknown SKU ⇒ {}; and the SAME pair for every SKU the PIM fixture serves (one pair table)
    def product(sku):
        return _inc21_call(mock, *RSA_PRODUCT, {"sku": sku})

    assert product("99000101") == {
        "skuCode": "99000101", "skuName": "Điện thoại mẫu 101", "industryCode": "02",
        "industryName": "ĐTDĐ", "productTypeCode": "202", "productTypeName": "ĐTDĐ - Mẫu A"}
    assert product("99000106")["industryCode"] == "04" and product("99000110") == {}
    for n in range(1, 16):
        sku = f"990001{n:02d}"
        cats = {c["level"]: c["code"] for i in _inc21_call(
            mock, PIM, "getProductCategories", {"sku": sku})["items"] for c in i["categories"]}
        assert (product(sku).get("industryCode"), product(sku).get("productTypeCode")) == (
            cats.get(1), cats.get(2)), sku
    # the defaults the contract trial reads carry every field, at every level
    lv = _inc21_levels()
    assert set(product("1")) == set(lv["product"]["properties"])
    default = _inc21_call(mock, BOOM, "getBoomStatus", {"shopCode": "1", "itemCode": "1"})
    assert set(default["items"][0]) == set(lv["boom_item"]["properties"])
    row = _inc21_call(mock, BOOM, "getShopStock", {"shopCode": "1", "itemCode": "1"})
    assert set(row["inventories"][0]) == set(lv["stock_row"]["properties"])


@pytest.mark.parametrize("key", list(ALL_SKILLS), ids=lambda k: k[1])
def test_inc21_mock_serves_the_aegis_wire_and_refuses_a_wrong_argument(mock, key):
    server, name = key
    args = {a: "99901" for _n, a in ALL_SKILLS[key][1]}
    assert server not in mock.contract_server_keys()
    served = {t["name"]: t for t in mock.wire_tools(server)}[name]
    assert "annotations" not in served and "outputSchema" not in served
    assert served["inputSchema"]["required"] == list(args)
    mock.validate_arguments(server, name, args)
    first = next(iter(args))
    for bad in ({k: v for k, v in args.items() if k != first}, {**args, "employeeCode": "x"},
                {**args, first: 99901}):
        with pytest.raises(jsonschema.ValidationError):
            mock.validate_arguments(server, name, bad)
