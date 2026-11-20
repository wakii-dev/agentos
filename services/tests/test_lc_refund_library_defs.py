"""#2219 (AMS INC-19.1 «Đơn hàng huỷ cọc không chi tiền») — the Long Châu refund-slip read served by aegis
(``library-lc``, server ``lc-refund-read``; aegis MR !315, merged 17/11/2026, conditions aegis #314).

Pinned (red when the property is broken):
  * one definition = one tool = one job on ``lc-refund-read``: ``getRefundByOrderCode`` (``order_code`` →
    ``orderCode``); ``mcp_<server>_<tool>`` snake case, ``library_key`` ``mcp:<server>.<tool>``, read L0,
    credential required; appended last, every earlier entry kept;
  * the three-way boundary contract: the outputs the skill declares == the keys of the fixture's
    ``output_schema`` == the keys of the aegis ``response.select`` (restated below from aegis
    kong-routes/apis/lc-debit-service/tools.yaml at !315), same order;
  * no customer field (name / phone / id) and no employee name anywhere — employee CODES only;
  * the synthetic slips INC-19.1's golden is built on: approved, waiting, rejected (with a reason), and no slip.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"
SERVER = "lc-refund-read"
TOOL = "getRefundByOrderCode"
SID = "mcp_lc_refund_read_get_refund_by_order_code"
PREFIX = "99001000000000000001"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
SELECT = ["refundCode", "status", "refundType", "refundTypeName", "orderCode", "shopCode",
          "transactionCodeReference", "refundAmount", "depositAmount", "paymentMethodId", "paymentMethodName",
          "paymentCode", "depositPaymentMethodId", "depositPaymentMethodName", "depositPaymentCode", "partnerId",
          "partnerName", "reasonReject", "createdDate", "createdBy", "modifiedDate", "approvalOrRejectDate",
          "approvalOrRejectBy"]
INTS = {"status", "refundType", "paymentMethodId", "depositPaymentMethodId", "partnerId"}
NUMS = {"refundAmount", "depositAmount"}
FORBIDDEN = {"customername", "customerphone", "customerid", "createdbyname", "approvalorrejectname", "modifiedby"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SID]
    return entry


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool() -> dict:
    (found,) = _doc()["tools"]
    return found


def _canned() -> list:
    t = _tool()
    return [*t["fixtures"].values(), *t["fixture_overrides"].values()]


def _names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _names(value)


def test_the_pack_appends_the_refund_read_and_keeps_every_earlier_entry():
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    assert (SID, "1.0.0") in keys and keys.count((SID, "1.0.0")) == 1
    # #2205 (SR-24.01) appends its two reads after this one
    assert all(k[0].startswith("mcp_lc_") for k in keys[keys.index((SID, "1.0.0")) + 1:])
    assert len(set(keys)) == len(keys)


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == ("published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == SID and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [("order_code", "string", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", SERVER, TOOL)
    assert op["params"]["arguments"] == {"orderCode": "${order_code}"}
    assert t["input_schema"]["required"] == ["orderCode"] and list(t["input_schema"]["properties"]) == ["orderCode"]
    assert "verified_against" not in t or t["verified_against"] is None  # no employee-token call yet


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    outputs = [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]]
    assert [n for n, _ in outputs] == list(props) == SELECT
    assert {n for n, t in outputs if t == "integer"} == INTS and {n for n, t in outputs if t == "number"} == NUMS


def test_every_field_is_optional_nullable_and_no_customer_or_employee_name():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    names = {n.casefold() for n in _names(schema)} | {n.casefold() for a in _canned() for n in _names(a)}
    assert names & FORBIDDEN == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys()


def test_every_canned_answer_satisfies_the_contract():
    schema = _tool()["output_schema"]
    for answer in _canned():
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "customerPhone", "type": "string"})
    with pytest.raises(ContractTrialError, match="customerPhone"):
        trial(mock, broken)


def test_the_golden_slips(mock):
    def slip(code):
        return mock.resolve_output(SERVER, TOOL, {"orderCode": code})

    assert (slip(PREFIX + "901")["status"], slip(PREFIX + "902")["status"], slip(PREFIX + "903")["status"]) == (1, 0, 2)
    assert slip(PREFIX + "903")["reasonReject"] and slip(PREFIX + "901")["reasonReject"] is None
    assert slip(PREFIX + "902")["approvalOrRejectDate"] is None
    for none in ("904", "905", "906"):
        assert slip(PREFIX + none) == {}
