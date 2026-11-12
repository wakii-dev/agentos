"""Spec ams-inc-03-1-aegis R-1 / R-2 / T-1 — the Long Châu (RSA Thuốc) order / payment reads
served by aegis.

Pinned (red when the property is broken):
  * ``library-lc``: one definition = one tool = one job on the aegis servers ``lc-order-read``
    (``getOrderByOrderCode``) and ``lc-payment-read`` (``getPaymentRequest``,
    ``getPaymentHistory``), ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required (the runner's own lc-sso token),
    the snake-case input mapped to the aegis camelCase argument; every definition passes the
    contract trial on the mock;
  * the three-way equality that is the boundary contract: the keys the skill declares as
    outputs == the keys of the fixture's ``output_schema`` == the keys of the aegis
    ``response.select`` (``SELECT`` below, from the spec), same order, same non-null type,
    every field optional (GJSON multipath omits a missing one) and nullable;
  * ``getPaymentHistory.transfers[]`` carries exactly the six fields of R-2, ``methods`` the
    ten method counters; no account number / holder / bank name / image / transfer content /
    customer field exists anywhere in a schema or a canned answer (cut at aegis);
  * the synthetic records the INC-03.1 golden is built on: LC-MOCK-0301 paid by two bank
    transfers, 0302 not paid, 0303 no order (``{"count": 0}``), and the code chain
    order → payment request → payment history agrees per case.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"

#: The aegis ``response.select`` of the spec §Design "Trường lấy từ aegis" — the boundary
#: contract, restated here on purpose (not read from the fixture it pins).
ORDER_SELECT = ["count", "orderCode", "orderStatus", "orderStatusName", "payment", "fulfilment",
                "shipment", "orderType", "orderChanel", "shopCode", "shopName", "totalBill",
                "total", "totalDiscount", "createdDate", "modifiedDate", "commitTime",
                "paymentRequestCode"]
REQUEST_SELECT = ["orderCode", "paymentCode", "paymentRequestCode", "totalPayment", "typePayment",
                  "status", "paymentRequestStatus", "isRepayment", "createdDate", "modifiedDate"]
HISTORY_SELECT = ["paymentCode", "paymentRequestCode", "isPayment", "isPaymentRequest", "status",
                  "type", "total", "totalRealAmount", "remainingAmount", "paymentDate",
                  "createdDate", "shopCode", "methods", "transfers"]
TRANSFER_FIELDS = {"amount", "realAmount", "transferNum", "referenceBanking", "isConfirm",
                   "dateTranfer"}
METHOD_FIELDS = {"cash", "card", "transfer", "eWallet", "eWalletOnline", "voucher", "cod",
                 "installment", "debtSale", "qr"}
#: Fields that must never cross the aegis boundary (spec R-2 + the customer name / phone).
FORBIDDEN = {"accountnum", "accountname", "bankname", "image", "imageorigin", "content",
             "custname", "phone"}

#: skill_id → (server, tool, input name, aegis argument, select keys)
DEFS = {
    "mcp_lc_order_read_get_order_by_order_code": (
        "lc-order-read", "getOrderByOrderCode", "order_code", "orderCode", ORDER_SELECT),
    "mcp_lc_payment_read_get_payment_request": (
        "lc-payment-read", "getPaymentRequest", "payment_request_code", "paymentRequestCode",
        REQUEST_SELECT),
    "mcp_lc_payment_read_get_payment_history": (
        "lc-payment-read", "getPaymentHistory", "payment_code", "paymentCode", HISTORY_SELECT),
}
SKILL_IDS = list(DEFS)
#: ≥ 9 digits in a row would trip the PII-shape scan.
LONG_DIGITS = re.compile(r"\d{9,}")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entries() -> list[dict]:
    return load_pack(PACK_ID)["skills"]


def _entry(skill_id: str) -> dict:
    (entry,) = [e for e in _entries() if e["skill_id"] == skill_id]
    return entry


def _doc(server: str) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


def _tool(server: str, tool: str) -> dict:
    (found,) = [t for t in _doc(server)["tools"] if t["name"] == tool]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


def test_the_pack_ships_exactly_the_three_reads_shared_like_every_library():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.0.0"
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [e["skill_id"] for e in pack["skills"]] == SKILL_IDS


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_the_definition_is_one_aegis_read_with_the_platform_labels(skill_id):
    server, tool, name, arg, _select = DEFS[skill_id]
    e, t = _entry(skill_id), _tool(server, tool)
    assert (e["mcp_server"], e["tools"]) == (server, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{tool}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (name, "string", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [(name, True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, tool, "none")
    assert op["params"]["arguments"] == {arg: "${" + name + "}"}
    assert t["input_schema"]["required"] == [arg]
    assert list(t["input_schema"]["properties"]) == [arg]
    assert t["verified_against"] is None  # no probe on real data before the T-0a gate


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select(skill_id):
    """The boundary contract, read on all three sides at once, field by field."""
    server, tool, _name, _arg, select = DEFS[skill_id]
    props = _tool(server, tool)["output_schema"]["properties"]
    outputs = _entry(skill_id)["spec"]["outputs"]
    assert [o["name"] for o in outputs] == select
    assert list(props) == select
    assert [(o["name"], o["type"]) for o in outputs] == [
        (k, _non_null(props[k])) for k in select]


@pytest.mark.parametrize(("server", "tool"), [(s, t) for s, t, *_ in DEFS.values()])
def test_every_field_is_optional_and_nullable(server, tool):
    schema = _tool(server, tool)["output_schema"]
    assert schema["required"] == []  # GJSON multipath omits a missing field: all optional
    assert schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())


def test_transfers_carry_exactly_the_six_fields_of_r2():
    schema = _tool("lc-payment-read", "getPaymentHistory")["output_schema"]
    transfers = schema["properties"]["transfers"]
    assert transfers["type"] == ["array", "null"]
    item = transfers["items"]
    assert set(item["properties"]) == TRANSFER_FIELDS and len(item["properties"]) == 6
    assert item["additionalProperties"] is False
    assert all("null" in p["type"] for p in item["properties"].values())
    assert item["properties"]["isConfirm"]["type"] == ["boolean", "null"]
    assert item["properties"]["amount"]["type"] == ["number", "null"]
    methods = schema["properties"]["methods"]
    assert methods["type"] == ["object", "null"] and methods["additionalProperties"] is False
    assert set(methods["properties"]) == METHOD_FIELDS


def _field_names(node):
    """Every property name at every depth of a schema or of a canned answer."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def _canned(tool: dict) -> list[dict]:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


@pytest.mark.parametrize(("server", "tool"), [(s, t) for s, t, *_ in DEFS.values()])
def test_no_account_bank_image_or_customer_field_crosses_the_boundary(server, tool):
    t = _tool(server, tool)
    declared = list(_field_names(t["output_schema"]["properties"]))
    answered = [k for answer in _canned(t) for k in _field_names(answer)]
    assert [n for n in declared + answered if n.casefold() in FORBIDDEN] == []


@pytest.mark.parametrize("server", ["lc-order-read", "lc-payment-read"])
def test_the_fixture_is_synthetic_no_long_digit_runs(server):
    def strings(node):
        if isinstance(node, str):
            yield node
        elif isinstance(node, dict):
            for value in node.values():
                yield from strings(value)
        elif isinstance(node, list):
            for value in node:
                yield from strings(value)

    assert [s for tool in _doc(server)["tools"] for s in strings(_canned(tool))
            if LONG_DIGITS.search(s)] == []


@pytest.mark.parametrize(("server", "tool"), [(s, t) for s, t, *_ in DEFS.values()])
def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field(server, tool):
    t = _tool(server, tool)
    for answer in _canned(t):
        jsonschema.validate(answer, t["output_schema"])
    assert set(t["fixtures"]["default"]) == set(t["output_schema"]["properties"])


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_definition_contract_on_the_mock(mock, skill_id):
    assert trial(mock, _entry(skill_id))


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_an_output_outside_the_aegis_select_fails_the_trial(mock, skill_id):
    """A definition promising a field aegis cuts (the account number) is refused."""
    broken = copy.deepcopy(_entry(skill_id))
    broken["spec"]["outputs"].append({"name": "accountNum", "type": "string"})
    with pytest.raises(ContractTrialError, match="accountNum"):
        trial(mock, broken)


def _answer(mock, server: str, tool: str, arg: str, code: str) -> dict:
    t = _tool(server, tool)
    out = mock.resolve_output(server, tool, {arg: code})
    jsonschema.validate(out, t["output_schema"])
    return out


def _order(mock, code: str) -> dict:
    return _answer(mock, "lc-order-read", "getOrderByOrderCode", "orderCode", code)


def _request(mock, code: str) -> dict:
    return _answer(mock, "lc-payment-read", "getPaymentRequest", "paymentRequestCode", code)


def _history(mock, code: str) -> dict:
    return _answer(mock, "lc-payment-read", "getPaymentHistory", "paymentCode", code)


def test_the_golden_records(mock):
    """The INC-03.1 cases and the default the contract trial reads."""
    assert _order(mock, "LC-MOCK-0303") == {"count": 0}  # no order: every other key absent
    unpaid = _history(mock, "PC-MOCK-0302")
    assert unpaid["isPayment"] is False and unpaid["remainingAmount"] == unpaid["total"]
    assert unpaid["totalRealAmount"] == 0 and unpaid["transfers"] == []
    assert unpaid["methods"]["transfer"] == 0
    paid = _history(mock, "PC-MOCK-0301")
    assert paid["isPayment"] is True and paid["remainingAmount"] == 0
    assert len(paid["transfers"]) == 2 and paid["methods"]["transfer"] == 2
    assert all(set(t) == TRANSFER_FIELDS for t in paid["transfers"])
    assert sum(t["amount"] for t in paid["transfers"]) == paid["total"]
    assert sum(t["realAmount"] for t in paid["transfers"]) == paid["totalRealAmount"]
    assert len({t["transferNum"] for t in paid["transfers"]}) == 2
    for call, select in ((_order, ORDER_SELECT), (_request, REQUEST_SELECT),
                         (_history, HISTORY_SELECT)):
        default = call(mock, "X-MOCK-1")  # any other code answers the default
        assert set(default) == set(select)


@pytest.mark.parametrize("n", ["0300", "0301", "0302"])
def test_the_code_chain_order_request_history_agrees(mock, n):
    """One value traced across the three tools: order.paymentRequestCode → request.paymentCode
    → history.paymentRequestCode, and the order / amounts the three agree on."""
    order = _order(mock, f"LC-MOCK-{n}")
    request = _request(mock, order["paymentRequestCode"])
    history = _history(mock, request["paymentCode"])
    assert request["orderCode"] == order["orderCode"] == f"LC-MOCK-{n}"
    assert request["paymentRequestCode"] == history["paymentRequestCode"] == f"PR-MOCK-{n}"
    assert history["paymentCode"] == f"PC-MOCK-{n}"
    assert request["totalPayment"] == history["total"] == order["total"]
    assert history["isPayment"] is (order["payment"] == 1)
