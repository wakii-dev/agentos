"""spec ams-inc-12-1-aegis T-4 (#2302) — the two reads INC-12.1 / INC-12.3 adds, offline:

* ``mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0`` (aegis ``ict-pis-read``, PIS
  app ``GET /api/v3/transaction/{orderCode}/status``): ONE GET read, the AD-4 allowlist field for
  field (no customer, contract, IMEI, card, SIM, software key, creator), 403 ``PISCoreAPI:00404``
  = "no transaction" as an aegis tool error (AD-5);
* ``mcp_ict_log_read_search_pis_partner_call_logs@1.0.0`` (aegis ``ict-log-read``,
  ``searchPisPartnerCallLogs``): the provider calls of one PIS transaction — the coordinator
  contract ``{id, ts, kind, partner_client?, path?, method?, status?, response_type?}``, never a
  body / header, soft read (``on_tool_error: degrade``);
* both pass the contract trial on the mock; no mock answer carries a run of 9+ digits.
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
PIS_DEF, PIS_TOOL = "mcp_ict_pis_read_get_transaction_status_by_order_code", \
    "getTransactionStatusByOrderCode"
LOG_DEF, LOG_TOOL = "mcp_ict_log_read_search_pis_partner_call_logs", "searchPisPartnerCallLogs"
#: AD-4 "Giữ" (detail.* flattened into each transaction by the aegis select).
PIS_TOP = ["internalReferenceSystem", "internalReferenceCode", "internalReferenceStatus",
           "internalReferenceStatusName", "shopCode", "transactions"]
PIS_TXN = ["type", "transactionClassification", "transactionCode", "transactionStatus",
           "transactionStatusName", "lastModificationTime", "sku", "skuName", "providerCode",
           "totalPaid", "quantity"]
#: AD-4 "Cắt": name fragments that must never cross the boundary.
CUT = ("customer", "contract", "imei", "card", "sim", "softwarekey", "creation", "lastmodificationby",
       "phone", "address", "shopname", "payment", "voucher", "bill", "providername")
LOG_HIT = ["id", "ts", "kind", "partner_client", "path", "method", "status", "response_type"]
KINDS = ["controller_request", "partner_request", "partner_response_type", "partner_http", "http",
         None]
NEVER_IN_LOG = ("body", "header", "url", "pin", "serial", "key", "phone")
LONG = re.compile(r"(?<![0-9])[0-9]{9,}(?![0-9])")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry(pack: str, skill_id: str) -> dict:
    return next(e for e in load_pack(pack)["skills"] if e["skill_id"] == skill_id)


def _tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == name)


def test_the_pis_read_is_one_aegis_get_with_the_platform_labels():
    doc = json.loads((FIXTURES / "ict-pis-read.json").read_text(encoding="utf-8"))
    assert doc["server_key"] == "ict-pis-read" and [t["name"] for t in doc["tools"]] == [PIS_TOOL]
    assert doc["wire"] == {"mcp_path": "/mcp/ict-pis-read", "annotations": False,
                           "output_schema": False, "structured_content": False}
    t = doc["tools"][0]
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["input_schema"]["required"] == ["orderCode"]
    assert list(t["input_schema"]["properties"]) == ["orderCode"]
    e = _entry("library-ict-sales", PIS_DEF)
    assert (e["version"], e["status"], e["mcp_server"], e["tools"], e["credential"],
            e["delegation_level"]) == ("1.0.0", "published", "ict-pis-read", [PIS_TOOL],
                                       "required", "L0")
    (op,) = e["spec"]["operations"]
    assert (op["kind"], op["params"]["tool"], op["params"]["arguments"]) == (
        "fetch", PIS_TOOL, {"orderCode": "${order_code}"})
    # AD-5: no degrade — the workflow reads the 403 text from its for_each item report (the
    # real "no transaction" answer, a 404, is read by the tool contract — AD-69)
    assert "on_tool_error" not in op["params"]
    assert [o["name"] for o in e["spec"]["outputs"]] == PIS_TOP


def test_the_pis_output_is_the_ad4_allowlist_and_nothing_personal():
    schema = _tool("ict-pis-read", PIS_TOOL)["output_schema"]
    # AD-69 (2.1.6): + the presence field of the 404 "no transaction" answer (absent-on)
    assert list(schema["properties"]) == [*PIS_TOP, "found"] and schema["required"] == []
    assert (schema["x-agentos-absent-on"], schema["x-agentos-presence"]) == ([404], "found")
    txn = schema["properties"]["transactions"]["items"]
    assert list(txn["properties"]) == PIS_TXN and txn["additionalProperties"] is False
    names = [n.casefold() for n in [*schema["properties"], *txn["properties"]]]
    assert [n for n in names if any(c in n for c in CUT) and n != "totalpaid"] == []


def test_the_pis_mock_answers_the_golden_orders_and_the_00404_refusal(mock):
    schema = _tool("ict-pis-read", PIS_TOOL)["output_schema"]
    ok = mock.resolve_output("ict-pis-read", PIS_TOOL, {"orderCode": "11201-MOCK-ORDER-1210001"})
    jsonschema.validate(ok, schema)
    assert [t["transactionStatus"] for t in ok["transactions"]] == [2]
    refused = mock.resolve_output("ict-pis-read", PIS_TOOL, {"orderCode": "11201-MOCK-ORDER-1210006"})
    assert "status: 403" in refused["$tool_error"] and "PISCoreAPI:00404" in refused["$tool_error"]
    # G8 pass 1 F-3: the lookup_error branch has a mock mode on every INC-12 business read
    for server, tool in (("ict-pis-read", PIS_TOOL), ("ict-order-read", "getOrderCheckSnapshot"),
                         ("ict-order-read", "getOrderByOrderCode")):
        timeout = _tool(server, tool)["fixtures"]["__timeout__"]
        assert "status: 504" in timeout["$tool_error"]
    text = (FIXTURES / "ict-pis-read.json").read_text(encoding="utf-8")
    assert LONG.findall(text) == []


@pytest.mark.parametrize(("pack", "skill_id"), [("library-ict-sales", PIS_DEF),
                                                ("library-log-center", LOG_DEF)])
def test_definition_contract_on_the_mock(mock, pack, skill_id):
    assert trial(mock, _entry(pack, skill_id))


def test_an_output_outside_the_pis_allowlist_fails_the_trial(mock):
    broken = copy.deepcopy(_entry("library-ict-sales", PIS_DEF))
    broken["spec"]["outputs"].append({"name": "customerPhone", "type": "string"})
    with pytest.raises(ContractTrialError, match="customerPhone"):
        trial(mock, broken)


def test_the_partner_call_log_read_is_soft_and_carries_no_body():
    e = _entry("library-log-center", LOG_DEF)
    (op,) = e["spec"]["operations"]
    assert (e["mcp_server"], e["tools"], op["params"]["on_tool_error"]) == (
        "ict-log-read", [LOG_TOOL], "degrade")
    assert op["params"]["arguments"] == {a: "${" + a + "}" for a in ("phrase", "from", "to", "size")}
    t = _tool("ict-log-read", LOG_TOOL)
    hit = t["output_schema"]["properties"]["hits"]["items"]
    assert list(hit["properties"]) == LOG_HIT and hit["additionalProperties"] is False
    assert hit["properties"]["kind"]["enum"] == KINDS
    assert [n for n in hit["properties"] if any(f in n.casefold() for f in NEVER_IN_LOG)] == []
    size = t["input_schema"]["properties"]["size"]
    assert (size["minimum"], size["maximum"]) == (1, 20)
    assert t["input_schema"]["properties"]["phrase"]["pattern"] == "^[A-Za-z0-9_-]{4,40}$"


def test_the_partner_call_mock_has_both_shapes(mock):
    schema = _tool("ict-log-read", LOG_TOOL)["output_schema"]
    window = {"from": "2026-11-12T00:00:00+07:00", "to": "2026-11-19T23:59:59+07:00"}

    def kinds(code):
        out = mock.resolve_output("ict-log-read", LOG_TOOL, {"phrase": code, **window})
        jsonschema.validate(out, schema)
        assert out["total"] == len(out["hits"])
        return [h["kind"] for h in out["hits"]]

    assert kinds("PIS-MOCK-1210001") == ["controller_request", "partner_request",
                                          "partner_response_type", "http"]  # CI shape
    assert kinds("PIS-MOCK-1210003") == ["partner_http", "http"]          # PROD shape
    assert kinds("PIS-MOCK-1219999") == []                                 # no hit
