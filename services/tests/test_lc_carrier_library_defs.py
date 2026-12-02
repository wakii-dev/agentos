"""#2499 (AMS INC-06.1, luật AMS duyệt 23/11/2026) — the Long Châu carrier read served by aegis (``library-lc`` 1.10.0,
server ``lc-carrier-read``; aegis MR !388 merged 26/11/2026): the status the CARRIER holds for one delivery, read live
through shipment-integration-api ``POST /api/integration/v1/delivery/detail``.

Pinned (red when the property is broken):
  * one definition = one tool = one job on ``lc-carrier-read``: ``getCarrierDelivery`` (``provider_id`` →
    ``providerId``, ``delivery_id`` → ``deliveryId``); ``library_key`` ``mcp:<server>.<tool>``, read L0, credential
    required; appended last;
  * the three-way boundary contract: the outputs the skill declares == the keys of the fixture's ``output_schema``
    == the keys of the aegis ``response.select`` (restated below from aegis
    kong-routes/apis/lc-shipment-integration-api/tools.yaml at !388), same order; timeline keys too;
  * no origin / destination / courier / package / money field anywhere (cut at aegis);
  * the synthetic records the INC-06.1 golden is built on agree: order → deliveryId → carrier answer.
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
SERVER = "lc-carrier-read"
TOOL = "getCarrierDelivery"
SID = "mcp_lc_carrier_read_get_carrier_delivery"
ORDER = "99001000000000000000"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
SELECT = ["partner", "deliveryId", "merchantOrderId", "status", "subStatus", "service", "timeline"]
#: shipment-integration DeliveryTimeLine (``_return`` is serialised as ``return``).
TIMELINE = ["create", "allocate", "pickup", "dropoff", "completed", "cancel", "return", "fail"]
FORBIDDEN = {"origin", "destination", "courier", "packages", "amount", "cod", "extra", "trackingurl", "phone",
             "name", "address", "lat", "lng", "picture", "pictureurl", "licenseplate"}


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


def _names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _names(value)


def test_the_pack_appends_the_carrier_read_last_at_1_10_0():
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    # 1.11.0 (#2536) appends the order-history 1.1.0 after this one, 1.12.0 (#2536) the assignment tickets read
    assert pack["pack_version"] == "1.14.0" and keys[-5] == (SID, "1.0.0") and len(set(keys)) == len(keys)
    assert keys[-1] == ("mcp_lc_carrier_status_read_get_carrier_delivery_status", "1.0.0")  # 1.14.0 INC-06.1 (#2647)


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == ("published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == SID and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("provider_id", "string", True), ("delivery_id", "string", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", SERVER, TOOL)
    assert op["params"]["arguments"] == {"providerId": "${provider_id}", "deliveryId": "${delivery_id}"}
    assert t["input_schema"]["required"] == ["providerId", "deliveryId"]


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    outputs = [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]]
    assert [n for n, _ in outputs] == list(props) == SELECT
    assert dict(outputs)["timeline"] == "object" and list(props["timeline"]["properties"]) == TIMELINE


def test_every_field_is_optional_nullable_and_no_personal_field():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    t = _tool()
    canned = [*t["fixtures"].values(), *t["fixture_overrides"].values()]
    names = {n.casefold() for n in _names(schema["properties"])} - {"properties", "type", "description",
                                                                    "additionalproperties"}
    names |= {n.casefold() for a in canned for n in _names(a)}
    assert names & FORBIDDEN == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys() and mock.wire_config(SERVER)["mcp_path"] == f"/mcp/{SERVER}"
    schema = _tool()["output_schema"]
    for answer in [*_tool()["fixtures"].values(), *_tool()["fixture_overrides"].values()]:
        if "$tool_error" not in answer:
            jsonschema.validate(contract_view(hub_view(answer), schema), schema)


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "courier", "type": "object"})
    with pytest.raises(ContractTrialError, match="courier"):
        trial(mock, broken)


def test_the_golden_records_agree_order_to_delivery_to_carrier(mock):
    def order(sfx):
        return mock.resolve_output("lc-rsa-order-read", "getOrderHistory", {"orderCode": ORDER + sfx})

    def carrier(delivery):
        return mock.resolve_output(SERVER, TOOL, {"providerId": "x", "deliveryId": delivery})

    for sfx, code, status in (("608", 5, "delivered"), ("609", 4, "IN PROCESS"), ("611", 5, "exception"),
                              ("612", 4, "COMPLETED")):
        ship = order(sfx)["shipment"]
        assert (ship["carrierCode"], carrier(ship["deliveryId"])["status"]) == (code, status)
    assert "$tool_error" in _tool()["fixture_overrides"][order("610")["shipment"]["deliveryId"]]
