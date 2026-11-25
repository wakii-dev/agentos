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
  * OQ-5 / T-0b (aegis MR !176): ``getPaymentHistory`` @1.1.0 = @1.0.0 (kept byte-identical)
    + four optional outputs ``qr`` / ``eWallets`` / ``eWalletsOnline`` / ``payoo`` — a compatible
    minor (``versioning.infer_bump``); the latest version's outputs == the fixture's keys ==
    the new select; the new fields carry no account / bank / card / customer / content field;
    every canned answer carries the four keys; ``PC-MOCK-0304`` is the QR-paid case;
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
HISTORY_SELECT_V1 = ["paymentCode", "paymentRequestCode", "isPayment", "isPaymentRequest", "status",
                     "type", "total", "totalRealAmount", "remainingAmount", "paymentDate",
                     "createdDate", "shopCode", "methods", "transfers"]
#: aegis MR !176 (spec OQ-5 / T-0b): four keys beside the 14, every one optional / nullable.
HISTORY_NEW_KEYS = ["qr", "eWallets", "eWalletsOnline", "payoo"]
HISTORY_SELECT = [*HISTORY_SELECT_V1, *HISTORY_NEW_KEYS]
TRANSFER_FIELDS = {"amount", "realAmount", "transferNum", "referenceBanking", "isConfirm",
                   "dateTranfer"}
METHOD_FIELDS = {"cash", "card", "transfer", "eWallet", "eWalletOnline", "voucher", "cod",
                 "installment", "debtSale", "qr"}
QR_FIELDS = {"txnCode", "referenceId", "realAmount", "orgAmount", "transactionTime", "isPayed",
             "status", "partnerName", "paymentMethod"}
#: #2175 (aegis#305): + transactionId / referenceId — the wallet's own codes; transactionVendor is
#: the wallet's NAME
EWALLET_FIELDS = {"transactionVendor", "transactionId", "referenceId", "amount", "realAmount",
                  "typeWalletId", "createdDate"}
PAYOO_FIELDS = {"isPayed", "orderAmount", "referenceId", "uniqueNo", "paymentMethodPayoo"}
#: Fields that must never cross the aegis boundary (spec R-2 + the customer name / phone).
FORBIDDEN = {"accountnum", "accountname", "bankname", "image", "imageorigin", "content",
             "custname", "phone"}
#: What the four new keys must never carry (spec OQ-5): account / bank / card / content, and
#: any ``customer*`` / ``cust*`` field.
FORBIDDEN_NEW = {"accountnum", "accountname", "bankname", "cardnumber", "content"}
FORBIDDEN_NEW_PREFIXES = ("customer", "cust")

#: skill_id → (server, tool, input name, aegis argument, select keys of the LATEST version)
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
HISTORY_ID = "mcp_lc_payment_read_get_payment_history"
#: skill_id → published versions of the pack, oldest first (a published one never changes).
VERSIONS = {
    "mcp_lc_order_read_get_order_by_order_code": ["1.0.0"],
    "mcp_lc_payment_read_get_payment_request": ["1.0.0"],
    HISTORY_ID: ["1.0.0", "1.1.0", "1.1.1"],  # 1.1.1: #2231 (flags boolean | 0/1)
}
ENTRY_KEYS = [(s, v) for s, vs in VERSIONS.items() for v in vs]
#: the outputs each published entry declares (the latest = the aegis select)
OUTPUTS_OF = {(s, v): (HISTORY_SELECT_V1 if (s, v) == (HISTORY_ID, "1.0.0") else DEFS[s][4])
              for s, v in ENTRY_KEYS}
#: ≥ 9 digits in a row would trip the PII-shape scan.
LONG_DIGITS = re.compile(r"\d{9,}")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entries() -> list[dict]:
    return load_pack(PACK_ID)["skills"]


def _entry(skill_id: str, version: str | None = None) -> dict:
    """The pack entry of ``skill_id`` at ``version`` (default: its latest published one)."""
    version = version or VERSIONS[skill_id][-1]
    (entry,) = [e for e in _entries() if (e["skill_id"], e["version"]) == (skill_id, version)]
    return entry


def _doc(server: str) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


def _tool(server: str, tool: str) -> dict:
    (found,) = [t for t in _doc(server)["tools"] if t["name"] == tool]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


def test_the_pack_ships_exactly_the_three_reads_shared_like_every_library():
    """The three reads, the history one at both versions (1.0.0 first, then 1.1.0), first;
    the 1.2.0 definitions after them (spec ams-inc-15-1-aegis — pinned in
    ``test_lc_order_voucher_points_library_defs.py``), then the 1.3.0 one (spec
    ams-sr-22-3-aegis — pinned in ``test_lc_order_invoice_library_defs.py``), then the 1.4.0
    one (spec ams-inc-15-2-aegis — pinned in ``test_lc_loyalty_exchange_library_defs.py``), then
    the 1.5.0 one (SR-22.3 bản sửa 2 — pinned in ``test_lc_order_invoice_buyer_library_defs.py``),
    then the 1.7.0 ones (spec ams-sr-24-01 — pinned in ``test_lc_inventory_booking_library_defs.py``)."""
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.8.0"  # 1.8.0 = INC-06.1 shipment booking read (#2025); 1.6.0 = SR-22.2 promotion reads; 1.7.0 = SR-24.01 stock + booking reads
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [(e["skill_id"], e["version"])
            for e in pack["skills"]][:len(ENTRY_KEYS)] == ENTRY_KEYS


@pytest.mark.parametrize(("skill_id", "version"), ENTRY_KEYS)
def test_the_definition_is_one_aegis_read_with_the_platform_labels(skill_id, version):
    server, tool, name, arg, _select = DEFS[skill_id]
    e, t = _entry(skill_id, version), _tool(server, tool)
    assert (e["mcp_server"], e["tools"]) == (server, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", version, "required", "L0")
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


@pytest.mark.parametrize(("skill_id", "version"), ENTRY_KEYS)
def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select(skill_id, version):
    """The boundary contract, read on all three sides at once, field by field. The LATEST
    version declares every key of the fixture (= the aegis select); an older published
    version declares its own, smaller select, the same keys in the same order and types."""
    server, tool, _name, _arg, select = DEFS[skill_id]
    props = _tool(server, tool)["output_schema"]["properties"]
    outputs = _entry(skill_id, version)["spec"]["outputs"]
    declared = OUTPUTS_OF[(skill_id, version)]
    assert [o["name"] for o in outputs] == declared
    assert [(o["name"], o["type"]) for o in outputs] == [
        (k, _non_null(props[k])) for k in declared]
    if version == VERSIONS[skill_id][-1]:
        assert list(props) == select == declared
    else:
        assert list(props)[:len(declared)] == declared


def test_the_new_version_only_adds_optional_outputs_to_the_published_one():
    """@1.0.0 stays the 14-key select (a published definition never changes); @1.1.0 = the
    same definition + qr / eWallets / eWalletsOnline / payoo — a compatible minor."""
    from services.runtime.skills.versioning import infer_bump

    old, new = _entry(HISTORY_ID, "1.0.0")["spec"], _entry(HISTORY_ID, "1.1.0")["spec"]
    assert [o["name"] for o in old["outputs"]] == HISTORY_SELECT_V1
    assert [o["name"] for o in new["outputs"]] == HISTORY_SELECT
    assert infer_bump(old, new) == "minor"
    assert [(o["name"], o["type"]) for o in new["outputs"][len(HISTORY_SELECT_V1):]] == [
        ("qr", "array"), ("eWallets", "array"), ("eWalletsOnline", "array"),
        ("payoo", "object")]
    strip = ("outputs", "mission", "operations")
    assert {k: v for k, v in old.items() if k not in strip} == {
        k: v for k, v in new.items() if k not in strip}
    assert old["operations"] == [
        {**new["operations"][0], "description": old["operations"][0]["description"]}]
    # the entry-level labels (server / tools / credential / parameters …) do not change
    entry_old, entry_new = _entry(HISTORY_ID, "1.0.0"), _entry(HISTORY_ID, "1.1.0")
    assert {k: v for k, v in entry_old.items() if k not in ("version", "spec")} == {
        k: v for k, v in entry_new.items() if k not in ("version", "spec")}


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
    # #2231 (TADS-67150): the real upstream answers 0/1 — boolean | integer | null
    assert item["properties"]["isConfirm"]["type"] == ["boolean", "integer", "null"]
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
    """The DATA answers; a canned tool error (``{"$tool_error": …}``, e.g. getPaymentHistory's
    since 2a07c32a #2231) is not a record — the mock's own contract check skips it alike."""
    from tools.mcp_mock.contract import tool_error_text

    return [a for a in (*tool["fixtures"].values(), *tool["fixture_overrides"].values())
            if tool_error_text(a) is None]


def _history_tool() -> dict:
    return _tool("lc-payment-read", "getPaymentHistory")


def test_the_new_history_keys_carry_exactly_the_aegis_fields():
    """aegis MR !176: qr[] (9 fields), eWallets[] / eWalletsOnline[] (7 since #2175 / aegis#305,
    the same shape), payoo (one object, 5 fields) — every field nullable, closed objects, the
    union types of the spec (unverified on the real upstream until the T-0a gate)."""
    props = _history_tool()["output_schema"]["properties"]
    for key in ("qr", "eWallets", "eWalletsOnline"):
        assert props[key]["type"] == ["array", "null"], key
        assert props[key]["items"]["additionalProperties"] is False, key
    qr = props["qr"]["items"]["properties"]
    assert set(qr) == QR_FIELDS and len(qr) == 9
    for key in ("eWallets", "eWalletsOnline"):
        assert set(props[key]["items"]["properties"]) == EWALLET_FIELDS, key
        # the same shape: types equal, only the free-text descriptions differ
        assert {f: p["type"] for f, p in props[key]["items"]["properties"].items()} == {
            f: p["type"] for f, p in props["eWallets"]["items"]["properties"].items()}
    payoo = props["payoo"]
    assert payoo["type"] == ["object", "null"] and payoo["additionalProperties"] is False
    assert set(payoo["properties"]) == PAYOO_FIELDS
    every = [*qr.values(), *props["eWallets"]["items"]["properties"].values(),
             *props["eWalletsOnline"]["items"]["properties"].values(),
             *payoo["properties"].values()]
    assert all("null" in p["type"] for p in every)
    assert {k: set(qr[k]["type"]) for k in ("isPayed", "status", "paymentMethod")} == {
        "isPayed": {"boolean", "integer", "null"},
        "status": {"integer", "string", "boolean", "null"},
        "paymentMethod": {"string", "integer", "null"}}
    assert {k: qr[k]["type"] for k in ("realAmount", "orgAmount")} == {
        "realAmount": ["number", "null"], "orgAmount": ["number", "null"]}
    ew = props["eWallets"]["items"]["properties"]
    assert ew["typeWalletId"]["type"] == ["integer", "null"]
    assert ew["amount"]["type"] == ew["realAmount"]["type"] == ["number", "null"]
    assert payoo["properties"]["isPayed"]["type"] == ["boolean", "integer", "null"]  # #2231
    assert payoo["properties"]["orderAmount"]["type"] == ["number", "null"]
    assert payoo["properties"]["paymentMethodPayoo"]["type"] == ["string", "integer", "null"]


def test_the_new_history_keys_carry_no_account_bank_card_customer_or_content_field():
    tool = _history_tool()
    schema = {k: v for k, v in tool["output_schema"]["properties"].items()
              if k in HISTORY_NEW_KEYS}
    answers = [{k: v for k, v in answer.items() if k in HISTORY_NEW_KEYS}
               for answer in _canned(tool)]
    names = [n.casefold() for n in (*_field_names(schema), *_field_names(answers))]
    assert [n for n in names if n in FORBIDDEN_NEW or n.startswith(FORBIDDEN_NEW_PREFIXES)] == []
    # the same guard on the skill: no output of @1.1.0 is such a field
    declared = [o["name"].casefold() for o in _entry(HISTORY_ID)["spec"]["outputs"]]
    assert [n for n in declared
            if n in FORBIDDEN_NEW or n.startswith(FORBIDDEN_NEW_PREFIXES)] == []


def test_every_canned_history_answer_carries_the_four_new_keys():
    """The hub refuses an answer outside the contract; a record without the keys would hide
    the field from the contract trial and from a consumer's golden."""
    tool = _history_tool()
    # 9524e858 (#2091): INC-11.1's "not on the gateway" case answers ``{}`` — no record at all
    assert [k for k, a in tool["fixture_overrides"].items() if a == {}] == ["PC-MOCK-1111"]
    records = [answer for answer in _canned(tool) if answer != {}]
    assert all(set(HISTORY_NEW_KEYS) <= set(answer) for answer in records)
    for answer in records:
        assert isinstance(answer["qr"], list)
        assert isinstance(answer["eWallets"], list) and isinstance(answer["eWalletsOnline"], list)
        assert answer["payoo"] is None or isinstance(answer["payoo"], dict)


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


@pytest.mark.parametrize(("skill_id", "version"), ENTRY_KEYS)
def test_definition_contract_on_the_mock(mock, skill_id, version):
    assert trial(mock, _entry(skill_id, version))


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
    # the four aegis MR !176 keys on the default: no QR / wallet transaction, no Payoo
    default = _history(mock, "X-MOCK-1")
    assert (default["qr"], default["eWallets"], default["eWalletsOnline"], default["payoo"]) == (
        [], [], [], None)


def test_the_qr_paid_but_not_recorded_case(mock):
    """PC-MOCK-0304 (spec OQ-5): the payment record is NOT paid (isPayment false, nothing
    received, remainingAmount = total) while the gateway holds one received QR transaction
    for the full amount (isPayed 1) — what the QR keys exist to show. A null referenceId
    stays null (the field is nullable); the QR counter of ``methods`` says 1."""
    out = _history(mock, "PC-MOCK-0304")
    assert out["isPayment"] is False and out["paymentDate"] is None
    assert out["totalRealAmount"] == 0 and out["remainingAmount"] == out["total"] == 198000
    assert out["transfers"] == [] and out["methods"]["qr"] == 1
    assert out["eWallets"] == [] and out["eWalletsOnline"] == [] and out["payoo"] is None
    (qr,) = out["qr"]
    assert set(qr) == QR_FIELDS
    assert qr["isPayed"] == 1 and qr["referenceId"] is None
    assert qr["realAmount"] == qr["orgAmount"] == out["total"]
    assert qr["transactionTime"] == "2026-11-01T12:06:49" and qr["txnCode"]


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
