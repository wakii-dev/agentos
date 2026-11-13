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
    assert pack["pack_version"] == "1.2.0"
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
