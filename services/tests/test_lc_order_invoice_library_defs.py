"""Spec ams-sr-22-3-aegis R-4, T-1 — the e-invoice of a Long Châu order served by aegis
(``library-lc`` 1.3.0, server ``lc-rsa-order-invoice-read``, tool ``getOrderInvoice``).

Pinned (red when the property is broken):
  * one definition = one tool = one job: ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, ``order_code`` → ``orderCode``; the
    definition passes the contract trial on the mock; every earlier entry stays (appended last);
  * the three-way boundary contract: the outputs the skill declares == the keys of the
    fixture's ``output_schema`` == the keys of the aegis ``response.select`` (restated below
    from connectors/aegis kong-routes tools.yaml origin/main, 2026-11-14), same order, same
    non-null type (the openapi snapshot ``InvoiceIntegrationResponse200``);
  * no buyer field anywhere (the buyer is its own PII-high server, spec AD-12 — pinned in
    ``test_lc_order_invoice_buyer_library_defs.py``);
  * the synthetic records the wf_ams_sr_22_3 golden is built on: official invoice with a
    24-digit ``orderCode`` (AD-9), the reduced answer without ``numBill`` (AD-3), a preview, a
    cancelled replacement, an unknown status code, an unknown order (upstream 403).
"""
from __future__ import annotations

import copy
import json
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
SKILL_ID = "mcp_lc_rsa_order_invoice_read_get_order_invoice"
SERVER, TOOL = "lc-rsa-order-invoice-read", "getOrderInvoice"

#: aegis ``response.select`` keys, in order, with the openapi type (the boundary contract,
#: restated on purpose; ``statusCQT`` = ``datas.status_CQT``).
SELECT = [("orderCode", "string"), ("searchCode", "string"), ("shopCode", "string"),
          ("typeBill", "string"), ("form", "string"), ("symBill", "string"),
          ("numBill", "string"), ("invoiceDate", "string"), ("invoiceType", "integer"),
          ("nature", "integer"), ("invoiceFormType", "integer"), ("transType", "string"),
          ("status", "integer"), ("statusCQT", "integer"), ("paymentMethod", "string"),
          ("currency", "string"), ("totalBeforVAT", "number"), ("vatAmount", "number"),
          ("totalBill", "number"), ("lines", "array"), ("tax", "array")]
LINE = ["lineNum", "itemCode", "itemName", "quantity", "unit", "price", "vat", "vatAmount",
        "total"]
TAX = ["vat", "totalBeforVAT", "vatAmount", "total"]
#: Buyer data cut at aegis (lc-rsa-order-invoice-buyer-read only).
BUYER_FIELDS = {"custname", "custbuy", "custcode", "bname", "taxcode", "phone", "email",
                "address", "idnumber", "passportnumber"}

# the golden codes (fixture _comment): 23-digit codes of the non-existent shop 99001
I1, I2, I3, I4, I5, I9 = (f"99001{c:018d}" for c in (2201, 2202, 2203, 2204, 2205, 2209))


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry(version: str = "1.0.0") -> dict:
    # One entry per version; 1.0.0 is the hard read every earlier workflow pins
    # Mỗi phiên bản một mục; 1.0.0 là bản đọc cứng các workflow cũ ghim
    (entry,) = [e for e in load_pack(PACK_ID)["skills"]
                if e["skill_id"] == SKILL_ID and e["version"] == version]
    return entry


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool() -> dict:
    (found,) = [t for t in _doc()["tools"] if t["name"] == TOOL]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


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


def test_the_pack_appends_the_invoice_read_and_keeps_every_earlier_entry():
    """Appended by 1.3.0 right after the four 1.2.0 reads; later packs append after it (the
    pack version is pinned by the newest contract test)."""
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    assert keys[keys.index((SKILL_ID, "1.0.0")) - 1] == (
        "mcp_lc_loyalty_point_read_get_point_transactions_by_phone", "1.0.0")
    assert len({(e["skill_id"], e["version"]) for e in pack["skills"]}) == len(pack["skills"])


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
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    # AD-3 in the wording the model reads: no numBill is never "not issued"
    assert "không kết luận chưa cấp" in spec["mission"]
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
    outputs = _entry()["spec"]["outputs"]
    assert [(o["name"], o["type"]) for o in outputs] == SELECT
    assert [(k, _non_null(v)) for k, v in props.items()] == SELECT
    assert list(props["lines"]["items"]["properties"]) == LINE
    assert list(props["tax"]["items"]["properties"]) == TAX


def test_every_field_is_optional_and_nullable():
    """GJSON multipath omits a missing field (the reduced answer drops most of them)."""
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert "x-agentos-absent-on" not in schema  # an unknown order is a tool error

    def walk(props: dict) -> None:
        for name, prop in props.items():
            assert "null" in prop["type"], name
            inner = prop.get("items", prop)
            if isinstance(inner, dict) and "properties" in inner:
                assert inner["additionalProperties"] is False, name
                walk(inner["properties"])

    walk(schema["properties"])


def test_no_buyer_field_reaches_agentos():
    t = _tool()
    names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]),
                                    *_field_names(_canned(t)))}
    assert names & BUYER_FIELDS == set()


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
    assert set(default) == set(schema["properties"])


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "taxCode", "type": "string"})
    with pytest.raises(ContractTrialError, match="taxCode"):
        trial(mock, broken)


def _invoice(mock, code: str):
    t = _tool()
    out = mock.resolve_output(SERVER, TOOL, {"orderCode": code})
    if _is_error(out):
        return out
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def test_the_golden_invoices(mock):
    official = _invoice(mock, I1)
    assert (official["invoiceFormType"], official["status"], official["nature"]) == (2, 3, 1)
    assert (official["statusCQT"], official["invoiceType"], official["typeBill"]) == (
        0, 1, "01GTKT")
    assert official["numBill"] == "0000123" and official["invoiceDate"] == "2026-11-02"
    assert len(official["lines"]) == 2 and official["tax"]
    # AD-9: the answer's orderCode is 24 digits — the path code + one digit
    assert len(official["orderCode"]) == 24 and official["orderCode"].startswith(I1)
    # AD-3: the reduced answer — no numBill, most keys absent (not null)
    reduced = _invoice(mock, I2)
    assert reduced["orderCode"] == I2 and "numBill" not in reduced
    assert not {"symBill", "invoiceDate", "invoiceFormType", "status"} & set(reduced)
    preview = _invoice(mock, I3)
    assert preview["invoiceFormType"] == 1 and "numBill" not in preview
    cancelled = _invoice(mock, I4)
    assert (cancelled["invoiceFormType"], cancelled["status"], cancelled["nature"]) == (2, 4, 2)
    assert cancelled["numBill"]
    unknown_code = _invoice(mock, I5)
    assert unknown_code["status"] == 9 and unknown_code["numBill"]
    error = _invoice(mock, I9)
    assert _is_error(error)
    assert upstream_status({"isError": True, "content": [
        {"type": "text", "text": error["$tool_error"]}]}) == 403
    default = _invoice(mock, f"99001{2299:018d}")
    assert default["orderCode"] == f"99001{2200:018d}" and default["numBill"]



def test_1_1_0_is_1_0_0_plus_the_soft_read_and_1_0_0_is_unchanged(mock):
    """#2088 (SR-02.3 VAC): 1.1.0 is APPENDED last = 1.0.0 + op params on_tool_error degrade and one
    mission sentence; same server, tool, I/O, credential and level, so SR-22.3 (pinned to 1.0.0) and
    the mock contract are untouched. Red when the declaration is dropped or 1.0.0 is edited.
    1.1.0 = 1.0.0 + đọc mềm; 1.0.0 giữ nguyên nên SR-22.3 không đổi hành vi."""
    from services.runtime.tools.mcp_soft_read import DEGRADE, ON_ERROR_KEY

    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    assert keys[-1] == (SKILL_ID, "1.1.0") and pack["pack_version"] == "1.16.0"
    old, new = _entry("1.0.0"), _entry("1.1.0")
    (old_op,), (new_op,) = old["spec"]["operations"], new["spec"]["operations"]
    assert ON_ERROR_KEY not in old_op["params"]  # the hard read stays hard / bản cứng vẫn cứng
    assert new_op["params"] == {**old_op["params"], ON_ERROR_KEY: DEGRADE}
    assert new["spec"]["mission"].startswith(old["spec"]["mission"]) and "Đọc mềm" in new["spec"]["mission"]
    assert new_op["description"].startswith(old_op["description"])

    def strip(e):
        e = copy.deepcopy(e)
        e["version"] = "-"
        e["spec"]["mission"] = "-"
        e["spec"]["operations"][0]["description"] = "-"
        e["spec"]["operations"][0]["params"].pop(ON_ERROR_KEY, None)
        return e

    assert strip(new) == strip(old)
    assert trial(mock, new)
