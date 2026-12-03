"""#2025 (AMS INC-06.1 «Lệch trạng thái giao hàng ĐH ↔ NVC») — the Long Châu shipment-booking read served by aegis
(``library-lc`` 1.8.0, server ``lc-shipment-read``; aegis MR !347 merged 19/11/2026, conditions aegis #350), and the
shipment fields aegis !347 added to ``lc-rsa-order-read.getOrderHistory`` (condition D7).

Pinned (red when the property is broken):
  * one definition = one tool = one job on ``lc-shipment-read``: ``getShipmentBooking`` (``planning_id`` →
    ``planningId``); ``library_key`` ``mcp:<server>.<tool>``, read L0, credential required; appended last;
  * the three-way boundary contract: the outputs the skill declares == the keys of the fixture's ``output_schema``
    == the keys of the aegis ``response.select`` (restated below from aegis kong-routes/apis/lc-rsa-ecom-api/tools.yaml
    at !347), same order; ``getOrderHistory.shipment`` declares the aegis select keys of ``shipment`` in order;
  * no sender / receiver / driver / package / fee field anywhere (cut at aegis);
  * the synthetic records the INC-06.1 golden is built on agree: order → planningId → booking.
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
SERVER = "lc-shipment-read"
TOOL = "getShipmentBooking"
SID = "mcp_lc_shipment_read_get_shipment_booking"
ORDER = "99001000000000000000"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
SELECT = ["count", "planningId", "orderCode", "deliveryId", "deliveryOrderCode", "carrierName", "carrierCode",
          "statusCode", "statusName", "enumStatus", "statusLasttime", "timeline"]
RSA_SHIPMENT_SELECT = ["carrierName", "carrierCode", "statusCodeCurrent", "deliveryId", "planningId",
                       "deliveryOrderCode", "statusName", "statusLastTime", "deliveryTargetAt"]
INTS = {"count", "carrierCode", "enumStatus"}
FORBIDDEN = {"sender", "sendername", "senderphone", "senderaddress", "receiver", "receivername", "receiverphone",
             "receiveraddress", "driverinfo", "packages", "fee", "ordercod", "lat", "long"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SID]
    return entry


def _doc(server: str = SERVER) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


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


def test_the_pack_appends_the_booking_read_last_at_1_8_0():
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    # 1.9.0 (#2465) appends the four SR-04.2 family definitions after this one; 1.10.0 (#2499) the carrier read; 1.11.0 (#2536) the order-history 1.1.0;
    # 1.12.0 (#2536) the assignment tickets read
    assert pack["pack_version"] == "1.15.0" and keys[-11] == (SID, "1.0.0") and len(set(keys)) == len(keys)


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == ("published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == SID and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [("planning_id", "string", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", SERVER, TOOL)
    assert op["params"]["arguments"] == {"planningId": "${planning_id}"}
    assert t["input_schema"]["required"] == ["planningId"]


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    outputs = [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]]
    assert [n for n, _ in outputs] == list(props) == SELECT
    assert {n for n, t in outputs if t == "integer"} == INTS


def test_get_order_history_declares_the_shipment_keys_aegis_selects():
    (t,) = _doc("lc-rsa-order-read")["tools"]
    ship = t["output_schema"]["properties"]["shipment"]
    assert list(ship["properties"]) == RSA_SHIPMENT_SELECT and ship["additionalProperties"] is False


def test_every_field_is_optional_nullable_and_no_personal_field():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    t = _tool()
    canned = [*t["fixtures"].values(), *t["fixture_overrides"].values()]
    names = {n.casefold() for n in _names(schema)} | {n.casefold() for a in canned for n in _names(a)}
    assert names & FORBIDDEN == set()


def test_the_fixtures_pass_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    validate_fixture(_doc("lc-rsa-order-read"), expected_key="lc-rsa-order-read")
    assert SERVER in mock.server_keys()
    schema = _tool()["output_schema"]
    for answer in [*_tool()["fixtures"].values(), *_tool()["fixture_overrides"].values()]:
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "receiverPhone", "type": "string"})
    with pytest.raises(ContractTrialError, match="receiverPhone"):
        trial(mock, broken)


def test_the_golden_records_agree_order_to_planning_to_booking(mock):
    def order(sfx):
        return mock.resolve_output("lc-rsa-order-read", "getOrderHistory", {"orderCode": ORDER + sfx})

    def booking(plan):
        return mock.resolve_output(SERVER, TOOL, {"planningId": plan})

    for sfx, rsa_code, ship_code in (("601", "delivered", "delivered"), ("602", "inDelivered", "delivered"),
                                     ("603", "delivered", "inDelivered")):
        o = order(sfx)
        b = booking(o["shipment"]["planningId"])
        assert (o["shipment"]["statusCodeCurrent"], b["statusCode"], b["orderCode"]) == (rsa_code, ship_code, o["orderCode"])
    assert order("604")["shipment"] is None  # no shipment on the order
    assert booking(order("605")["shipment"]["planningId"]) == {"count": 0}  # shipment holds no booking
