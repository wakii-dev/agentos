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
    0803 no order (``{}``), 0804 an order without ``payments`` (key absent), 0805 partly paid.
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
#: aegis response.select of the spec §Design — the boundary contract, verbatim.
ORDER_FIELDS = ["orderCode", "orderStatus", "orderStatusName", "orderType", "totalBill", "total",
                "totalCustomerDeposit", "totalDepositRemain", "isCOD", "amountCOD", "payments"]
PAYMENT_FIELDS = {"paymentCode", "isPayment", "total", "remainingAmount", "totalCash",
                  "totalVoucher", "totalCod", "methods"}
METHOD_FIELDS = {"name", "paymentMethodId", "amount"}
#: Name fragments of personal / employee / bank data that must never cross the aegis
#: boundary (``totalCustomerDeposit`` is an amount, so the bare word "customer" is not one).
PII_FRAGMENTS = ("customername", "customercode", "customerphone", "receiver", "employee",
                 "casher", "createby", "phone", "address", "email", "bank", "account",
                 "cardnumber", "idcard", "photo", "image")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = load_pack(PACK_ID)["skills"]
    return entry


def _tool() -> dict:
    doc = json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))
    (tool,) = doc["tools"]
    assert tool["name"] == TOOL
    return tool


def test_the_pack_ships_exactly_the_one_read_shared_like_every_library():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.0.0"
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [e["skill_id"] for e in pack["skills"]] == [SKILL_ID]


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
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
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items()]


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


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
    assert set(payment["properties"]) == PAYMENT_FIELDS
    assert set(method["properties"]) == METHOD_FIELDS
    for obj in (schema, payment, method):
        assert obj["additionalProperties"] is False
        assert all("null" in p["type"] for p in obj["properties"].values())
    assert payment["properties"]["isPayment"]["type"] == ["boolean", "null"]
    assert method["properties"]["amount"]["items"]["type"] == ["number", "null"]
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
