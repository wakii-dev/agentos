"""Spec ams-sr-22-3-aegis bản sửa 2 R-10 / AD-12, T-8 — the buyer printed on the e-invoice of a
Long Châu order, served by aegis (``library-lc`` 1.5.0, server
``lc-rsa-order-invoice-buyer-read``, tool ``getOrderInvoiceBuyer``; aegis MR !223).

Pinned (red when the property is broken):
  * one definition = one tool = one job: ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, ``order_code`` → ``orderCode``; the
    definition passes the contract trial on the mock; every earlier entry stays (appended last);
  * the three-way boundary contract: the outputs the skill declares == the keys of the
    fixture's ``output_schema`` == the keys of the aegis ``response.select`` (restated below
    from connectors/aegis kong-routes tools.yaml, branch feat/lc-rsa-order-invoice-buyer-fields,
    2026-11-15), same order, all strings (openapi ``InvoiceIntegrationResponse200``);
  * PII high is said where the model reads it (mission: personal data, never in a ticket text,
    R-14), and the server carries no invoice field (the invoice stays lc-rsa-order-invoice-read);
  * the synthetic records the wf_ams_sr_22_3 1.2.0 golden is built on: a company buyer
    (custName ≠ custBuy, 24-digit ``orderCode``, AD-9), person buyers (custBuy == custName, OQ-8)
    with empty / null company fields, a sparse answer, an unknown order (upstream 403); the
    fixture holds no real-looking PII (masked phones, example.com mail, no run of 9+ digits).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_aegis_result import upstream_status
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"
SKILL_ID = "mcp_lc_rsa_order_invoice_buyer_read_get_order_invoice_buyer"
SERVER, TOOL = "lc-rsa-order-invoice-buyer-read", "getOrderInvoiceBuyer"
INVOICE_SKILL = "mcp_lc_rsa_order_invoice_read_get_order_invoice"
EXCHANGE_SKILL = "mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
SELECT = ["orderCode", "custCode", "taxCode", "custBuy", "custName", "phone", "email", "address",
          "poCode", "budgetUnitCode", "idNumber", "passportNumber"]
#: Invoice data cut at this server (lc-rsa-order-invoice-read only).
INVOICE_FIELDS = {"numbill", "symbill", "form", "typebill", "invoicedate", "searchcode",
                  "status", "statuscqt", "status_cqt", "invoiceformtype", "totalbill", "items",
                  "lines", "tax", "gppdata"}
#: Company-only fields: empty for a person buyer (2202 "", 2203 null).
COMPANY_ONLY = ("poCode", "budgetUnitCode", "passportNumber")

B0, B1, B2, B3, B4, B5, B9 = (f"99001{c:018d}" for c in (2200, 2201, 2202, 2203, 2204, 2205,
                                                         2209))


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SKILL_ID]
    return entry


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool() -> dict:
    (found,) = [t for t in _doc()["tools"] if t["name"] == TOOL]
    return found


def _canned(tool: dict) -> list:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


def _is_error(answer) -> bool:
    return isinstance(answer, dict) and set(answer) == {"$tool_error"}


def test_the_pack_appends_the_buyer_read_and_keeps_every_earlier_entry():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.12.0"  # 1.12.0 = INC-24.1 assignment tickets read (#2536); 1.11.0 = INC-24.1 order-history ecom keys (#2536); 1.10.0 = INC-06.1 carrier read (#2499); 1.9.0 = SR-04.2 family reads + write (#2465); 1.8.0 = INC-06.1 (#2025); 1.4.0 = INC-15.2's exchange read (#2055); 1.6.0 = SR-22.2; 1.7.0 = SR-24.01
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    at = keys.index((INVOICE_SKILL, "1.0.0"))
    assert keys[at:at + 3] == [(INVOICE_SKILL, "1.0.0"), (EXCHANGE_SKILL, "1.0.0"), (SKILL_ID, "1.0.0")]
    assert len(set(keys)) == len(keys)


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
    # PII high + R-14 in the wording the model reads (like the order-customer read)
    for phrase in ("chỉ đọc", "dữ liệu cá nhân mức cao", "không đưa vào nội dung ticket", "vắng"):
        assert phrase in spec["mission"], phrase
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("order_code", "string", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [("order_code", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", SERVER, TOOL, "none")
    assert op["params"]["arguments"] == {"orderCode": "${order_code}"}
    assert t["input_schema"]["required"] == ["orderCode"]
    assert list(t["input_schema"]["properties"]) == ["orderCode"]
    assert t["input_schema"]["additionalProperties"] is False


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]] == [
        (k, "string") for k in SELECT]
    assert [(k, v["type"]) for k, v in props.items()] == [(k, ["string", "null"]) for k in SELECT]


def test_every_field_is_optional_and_nullable_and_no_invoice_field():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert "x-agentos-absent-on" not in schema  # an unknown order is a tool error
    names = {n.casefold() for n in schema["properties"]}
    for answer in _canned(_tool()):
        names |= {n.casefold() for n in answer}
    assert names & INVOICE_FIELDS == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys()
    assert SERVER not in mock.contract_server_keys()  # aegis wire: no annotations


def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field():
    t = _tool()
    schema = t["output_schema"]
    for answer in _canned(t):
        if not _is_error(answer):
            jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    assert list(default) == SELECT and all(default.values())


def test_the_fixture_is_synthetic():
    """No real-looking PII: masked phones, example.com mail, sample names, no 9+ digit run
    outside the order codes of the non-existent shop 99001."""
    for answer in _canned(_tool()):
        if _is_error(answer):
            continue
        assert answer["orderCode"].startswith("99001")
        for key, value in answer.items():
            if key == "orderCode" or not value:
                continue
            assert not re.search(r"\d{9,}", value), (key, value)
        if answer.get("phone"):
            assert re.fullmatch(r"090\*{4}\d{3}", answer["phone"])
        if answer.get("email"):
            assert answer["email"].endswith("@example.com")
        assert answer["custBuy"].startswith("Khách Mẫu ")
        assert answer["custName"].startswith(("Khách Mẫu ", "Công ty Mẫu "))


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "numBill", "type": "string"})
    with pytest.raises(ContractTrialError, match="numBill"):
        trial(mock, broken)


def _buyer(mock, code: str):
    t = _tool()
    out = mock.resolve_output(SERVER, TOOL, {"orderCode": code})
    if _is_error(out):
        return out
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def test_the_golden_buyers(mock):
    company = _buyer(mock, B1)
    assert list(company) == SELECT and all(company.values())
    assert company["custName"].startswith("Công ty Mẫu ")  # OQ-8: custName = the unit
    assert company["custBuy"].startswith("Khách Mẫu ") and company["custBuy"] != company["custName"]
    # AD-9: the answer's orderCode is 24 digits — the path code + one digit
    assert len(company["orderCode"]) == 24 and company["orderCode"].startswith(B1)
    for code, empty in ((B2, ""), (B3, None)):
        person = _buyer(mock, code)
        assert person["orderCode"] == code and list(person) == SELECT
        assert person["custBuy"] == person["custName"]  # a person buyer
        assert [person[k] for k in COMPANY_ONLY] == [empty] * 3
        assert person["idNumber"] and person["phone"] and person["email"]
    sparse = _buyer(mock, B4)
    assert set(sparse) == {"orderCode", "custCode", "taxCode", "custBuy", "custName"}
    full = _buyer(mock, B5)
    assert list(full) == SELECT and all(full.values()) and full["custName"] != full["custBuy"]
    error = _buyer(mock, B9)
    assert _is_error(error)
    assert upstream_status({"isError": True, "content": [
        {"type": "text", "text": error["$tool_error"]}]}) == 403
    default = _buyer(mock, f"99001{2299:018d}")
    assert default["orderCode"] == B0 and all(default.values())
