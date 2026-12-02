"""#2536 (AMS INC-24.1, spec ams-inc-24-1-aegis R-12 / T-0d) — the Long Châu ecom assignment read served by aegis
(``library-lc`` 1.12.0, server ``lc-rsa-ecom-assignment-read``; aegis MR !438 merged 27/11/2026, arg ``page`` aegis#468):
the tickets of the RSA Ecom "Phân công" screen for one order code, ``GET es/tickets?perPage=10&queryKey=<orderCode>``.

Pinned (red when the property is broken):
  * one definition = one tool = one job on ``lc-rsa-ecom-assignment-read``: ``getOrderTickets`` (``order_code`` →
    ``orderCode``, optional ``page`` → ``page``); ``library_key`` ``mcp:<server>.<tool>``, read L0, credential
    required; appended last;
  * the three-way boundary contract: the outputs the skill declares == the keys of the fixture's ``output_schema``
    == the keys of the aegis ``response.select`` (restated below from aegis
    kong-routes/apis/lc-rsa-ecom-processing/tools.yaml at !438), same order; ticket and history keys too;
  * no customer phone / name, no employee name, no free text anywhere (cut at aegis);
  * paging: the mock answers by ``orderCode|page`` — page left out and page 1 are the same page, page 2 is another.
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
SERVER = "lc-rsa-ecom-assignment-read"
TOOL = "getOrderTickets"
SID = "mcp_lc_rsa_ecom_assignment_read_get_order_tickets"
ORDER = "990010000000000000024"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
SELECT = ["total", "tickets"]
TICKET = ["refCode", "type", "subType", "status", "employeeCode", "assignedByCode", "assignedAt", "assignedTargetAt",
          "processedByCode", "processedAt", "finishedByCode", "finishedAt", "calledOutAt", "createdByCode",
          "createdAt", "updatedAt", "refCreatedAt", "isLateAssigned", "isLateProcessing", "isLateCallOut",
          "eventName", "leaderCode", "histories"]
HISTORY = ["status", "employeeCode", "createdByCode", "createdAt"]
FORBIDDEN = {"customerphone", "customername", "employeename", "createdbyname", "assignedbyname", "processedbyname",
             "calledoutbyname", "finishedbyname", "leadername", "content", "note", "detail", "reflink", "id", "phone"}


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


def test_the_pack_appends_the_assignment_read_last_at_1_12_0():
    pack = load_pack(PACK_ID)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    assert pack["pack_version"] == "1.12.0" and keys[-1] == (SID, "1.0.0") and len(set(keys)) == len(keys)


def test_the_definition_is_one_aegis_read_with_an_optional_page():
    e, t = _entry(), _tool()
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == ("published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == SID and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        ("order_code", "string", True), ("page", "integer", False)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [("order_code", True), ("page", False)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", SERVER, TOOL)
    assert op["params"]["arguments"] == {"orderCode": "${order_code}", "page": "${page}"}
    assert t["input_schema"]["required"] == ["orderCode"]
    assert t["input_schema"]["properties"]["page"]["type"] == "integer"
    assert "1 đến 5" in t["input_schema"]["properties"]["page"]["description"]


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select():
    props = _tool()["output_schema"]["properties"]
    outputs = [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]]
    assert [n for n, _ in outputs] == list(props) == SELECT
    assert dict(outputs) == {"total": "integer", "tickets": "array"}
    ticket = props["tickets"]["items"]["properties"]
    assert list(ticket) == TICKET and list(ticket["histories"]["items"]["properties"]) == HISTORY


def test_every_field_is_optional_nullable_and_no_personal_field():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    assert all("null" in p["type"] for p in schema["properties"]["tickets"]["items"]["properties"].values())
    t = _tool()
    canned = [*t["fixtures"].values(), *t["fixture_overrides"].values()]
    names = {n.casefold() for n in _names(schema["properties"])} - {"properties", "type", "description",
                                                                    "additionalproperties", "items"}
    names |= {n.casefold() for a in canned for n in _names(a)}
    assert names & FORBIDDEN == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import tool_error_text, validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys() and mock.wire_config(SERVER)["mcp_path"] == f"/mcp/{SERVER}"
    schema = _tool()["output_schema"]
    for answer in [*_tool()["fixtures"].values(), *_tool()["fixture_overrides"].values()]:
        # A canned tool-error answer is checked by validate_fixture, not by the data schema / Câu trả lời lỗi tool đã được validate_fixture kiểm, không validate theo schema dữ liệu
        if tool_error_text(answer) is not None:
            continue
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)
        assert len(answer["tickets"]) <= 10  # perPage is fixed at 10 by aegis


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "customerPhone", "type": "string"})
    with pytest.raises(ContractTrialError, match="customerPhone"):
        trial(mock, broken)


def test_paging_is_picked_by_order_code_and_page(mock):
    def page(sfx, n=None):
        args = {"orderCode": ORDER + sfx} if n is None else {"orderCode": ORDER + sfx, "page": n}
        return mock.resolve_output(SERVER, TOOL, args)

    def mine(answer, sfx):
        return [t for t in answer["tickets"] if t["refCode"] == ORDER + sfx]

    assert page("02") == page("02", 1) and page("02")["total"] == 12 and mine(page("02"), "02") == []
    second = mine(page("02", 2), "02")
    assert [t["assignedAt"] for t in second] == [None, "2026-11-20T03:30:00.000Z"]
    assert page("02", 3)["tickets"] == []
    assert page("01")["total"] == 1 and len(mine(page("01"), "01")) == 1
    assert page("99") == {"total": 0, "tickets": []}  # any other order: no ticket
