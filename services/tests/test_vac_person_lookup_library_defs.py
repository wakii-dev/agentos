"""Spec ams-sr-18-1 R-12 (#2652) — the RSA Vaccine person lookup served by aegis
(``library-vac-sales`` 1.3.0, server ``vac-person-lookup``, tool ``getVaccinePersonByLcvId``, aegis MRs !463 + !477,
sheet «Bước» 4.1: «Tìm kiếm theo sdt/ Mã LCV»; the ticket carries a mã LCV, no phone). The aegis select on main (!477, merge commit 510416c4, 2026-12-03) is
``{personId,lcvId,customerId,isHost,isActive,lastSyncTcqg,nationalVaccineCode}``; ``nationalVaccineCode`` is
the code Bước 4.1 compares with the ticket. Pinned (red when the property breaks):
  * one definition = one tool = one job, read L0, credential required, one required parameter ``lcv_id`` (aegis argument ``lcvId``) passed through
    unchanged, aegis wire (no annotations, no outputSchema);
  * the boundary contract: the outputs the skill declares == the keys of the fixture's ``output_schema`` == ``CONTRACT`` below
    (restated on purpose), every field optional;
  * no personal field (name, phone, birthday, ID card, address, guardian) anywhere;
  * the synthetic lcvIds the SR-18.1 golden is built on, each answering what the spec says.
"""
from __future__ import annotations
import copy
import json
from pathlib import Path
import jsonschema
import pytest
from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_aegis_result import absent_output, upstream_status
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-vac-sales"
SKILL_ID = "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"
SERVER, TOOL = "vac-person-lookup", "getVaccinePersonByLcvId"
#: the answer contract (name, type): the aegis select on main (!477)
CONTRACT = [("personId", "string"), ("lcvId", "string"), ("customerId", "string"), ("isHost", "boolean"),
            ("isActive", "boolean"), ("status", "integer"), ("lastSyncTcqg", "string"), ("nationalVaccineCode", "string")]
#: the keys of `response.select` of getVaccinePersonByLcvId on aegis main, kong-routes/apis/vac-rsa-be-v2-health/tools.yaml
#: (aegis MR !477 + status for V2 PersonFullOuputDTOV2). Restated on purpose: the mock must not drift from aegis.
AEGIS_SELECT_KEYS = {"personId", "lcvId", "customerId", "isHost", "isActive", "status", "lastSyncTcqg", "nationalVaccineCode"}
#: fields that must never cross the select (personal data of the customer and the guardian)
PERSONAL = {"name", "fullname", "hoten", "phone", "phonenumber", "sodienthoai", "dateofbirth",
            "birthday", "ngaysinh", "idcard", "idcardnumber", "cccd", "address", "guardian",
            "guardianname", "email", "gender", "personcontacts", "familyprofiledetails", "identitycard"}
@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg
    return pkg
def _entry(version: str = "1.1.0") -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SKILL_ID and e["version"] == version]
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
def _field_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)
def _ask(mock, lcv: str) -> dict:
    out = mock.resolve_output(SERVER, TOOL, {"lcvId": lcv})
    if "$tool_error" in out:
        return out
    t = _tool()
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view
def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert SKILL_ID == f"mcp_{SERVER.replace('-', '_')}_" + "".join(
        f"_{c.lower()}" if c.isupper() else c for c in TOOL)
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.1.0", "required", "L0")
    e10 = _entry("1.0.0")
    assert (e10["status"], e10["version"], e10["credential"], e10["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None  # not yet called with a real employee token (spec ams-sr-18-1 T-8)
    spec = e["spec"]
    assert spec["skill_id"] == SKILL_ID and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{SERVER}.{TOOL}"}
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [("lcv_id", "string", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [("lcv_id", True)]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", SERVER, TOOL, "none")
    assert op["params"]["arguments"] == {"lcvId": "${lcv_id}"}
    schema = t["input_schema"]
    assert (list(schema["properties"]), schema["required"]) == (["lcvId"], ["lcvId"])
    assert schema["additionalProperties"] is False
    assert t["fixture_by_argument"] == "lcvId"
def test_the_pack_version_moved_and_the_definition_is_present():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.9.0"  # #2724 (1.9.0): + vac-person-search; #2848 (1.8.0): + vac-order-read getVaccineOrderByCode; SR-03.1 VAC (1.7.0): + vac-reward-rule-read, vac-reward-transaction-read; #2746: + vac-person-lookup 1.1.0 (status V2); 1.5.0 = #2731; 1.4.0 = #2746 by-phone
    ids = [s["skill_id"] for s in pack["skills"]]
    assert SKILL_ID in ids
    i = ids.index(SKILL_ID)
    assert ids[i + 1:i + 3] == ["mcp_vac_injection_history_read_get_injection_schedules", "mcp_vac_injection_history_read_list_injection_history"]
    assert [s["version"] for s in pack["skills"] if s["skill_id"] == SKILL_ID] == ["1.0.0", "1.1.0"]
    assert "mcp_vac_person_lookup_by_phone_get_vaccine_person_by_phone" in ids
    assert not [s for s in pack["skills"] if "vac_customer_read" in s["skill_id"]]  # the first design (search by keyword) is gone


def test_the_by_phone_skill_and_fixture_match_the_aegis_contract(mock):
    from tools.mcp_mock.contract import validate_fixture
    pserver, ptool = "vac-person-lookup-by-phone", "getVaccinePersonByPhone"
    pskill = "mcp_vac_person_lookup_by_phone_get_vaccine_person_by_phone"
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == pskill]
    doc = json.loads((FIXTURES / f"{pserver}.json").read_text(encoding="utf-8"))
    validate_fixture(doc, expected_key=pserver)
    (t,) = [x for x in doc["tools"] if x["name"] == ptool]
    assert (entry["mcp_server"], entry["tools"], entry["status"], entry["version"], entry["delegation_level"]) == (
        pserver, [ptool], "published", "1.0.0", "L0")
    assert set(t["output_schema"]["properties"]) == {
        "personId", "lcvId", "customerId", "isHost", "nationalVaccineCode", "familyCount", "members"}
    names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]), *_field_names(_canned(t)))}
    assert names & PERSONAL == set()
    assert trial(mock, entry)
    assert mock.resolve_output(pserver, ptool, {"mobilePhone": "0100000202"})["lcvId"] == "LP900000000000000002"
    assert len(mock.resolve_output(pserver, ptool, {"mobilePhone": "0100000200"})["members"]) == 2
    nf = mock.resolve_output(pserver, ptool, {"mobilePhone": "0100000208"})
    status = upstream_status({"isError": True, "content": [{"type": "text", "text": nf["$tool_error"]}]})
    assert status == 404 and absent_output(t["output_schema"], status) == {}
def test_skill_outputs_equal_fixture_keys_equal_the_contract():
    props = _tool()["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in _entry()["spec"]["outputs"]] == CONTRACT
    assert [(k, _non_null(v)) for k, v in props.items()] == CONTRACT
def test_every_field_is_optional_and_nullable():
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
def test_no_personal_field_reaches_agentos():
    t = _tool()
    names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]), *_field_names(_canned(t)))}
    assert names & PERSONAL == set()
def test_the_fixture_passes_the_mock_contract_and_publishes_the_aegis_wire(mock):
    from tools.mcp_mock.contract import validate_fixture
    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys()
    assert SERVER not in mock.contract_server_keys()  # aegis wire: no annotations
    assert mock.wire_config(SERVER) == {**mock.wire_config(SERVER), "annotations": False}
    assert _doc()["wire"] == {"mcp_path": f"/mcp/{SERVER}", "annotations": False,
                              "output_schema": False, "structured_content": False}
def test_every_canned_answer_satisfies_the_contract():
    t = _tool()
    schema = t["output_schema"]
    for answer in _canned(t):
        if "$tool_error" in answer:
            continue
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    assert set(default) == set(schema["properties"])
def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())
def test_an_output_outside_the_contract_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "customerName", "type": "string"})
    with pytest.raises(ContractTrialError, match="customerName"):
        trial(mock, broken)
def test_the_synthetic_lcv_ids_the_golden_builds_on(mock):
    one = _ask(mock, "LP900000000000000002")  # the TCQG code on RSA equals the ticket's
    assert (one["personId"], one["lcvId"], one["nationalVaccineCode"]) == ("p-0002", "LP900000000000000002", "790000000000001")
    # RSA TCQG 790000000000099 differs from 790000000000003 (what the ticket writes) ⇒ mismatch
    assert _ask(mock, "LP900000000000000003")["nationalVaccineCode"] == "790000000000099"
    # a person without a TCQG code on RSA: nothing to compare
    no_code = _ask(mock, "LP900000000000000004")
    assert no_code["personId"] == "p-0004" and no_code["nationalVaccineCode"] is None
    # V2 CI response shapes (PersonFullOuputDTOV2): isActive omitted, status carries EmmPersonStatus (0/1 active, 2 inactive)
    v2_active = _ask(mock, "LP900000000000000012")
    assert v2_active["status"] == 0 and "isActive" not in v2_active
    v2_inactive = _ask(mock, "LP900000000000000013")
    assert v2_inactive["status"] == 2 and "isActive" not in v2_inactive
def test_an_upstream_failure_is_a_tool_error_and_a_not_found_lcv_id_is_an_empty_answer(mock):
    failed = _ask(mock, "LP900000000000000009")
    assert set(failed) == {"$tool_error"} and failed["$tool_error"].startswith("call failed, status: 500")
    # aegis: an empty or error answer means no person with this code; #2739: 08 is the real 404 error, 10 the empty one
    nf = _ask(mock, "LP900000000000000008")
    assert set(nf) == {"$tool_error"} and "status: 404" in nf["$tool_error"] and "VaccineFamilyManagement:00404" in nf["$tool_error"]
    assert _ask(mock, "LP900000000000000010") == {}
    # any other lcvId answers the complete default person (like vac-order-read), so a test never meets a hole by accident
    other = _ask(mock, "LP900000000000009999")
    assert other["personId"] == "p-0000" and other["nationalVaccineCode"] == "790000000000000"

def test_the_fixture_output_keys_equal_the_aegis_select_keys():
    # aegis !477 (510416c4): the select returns exactly these 7 keys; the mock answers, and declares, the same ones
    t = _tool()
    assert set(t["output_schema"]["properties"]) == AEGIS_SELECT_KEYS
    assert {k for k, _ in CONTRACT} == AEGIS_SELECT_KEYS
    for answer in _canned(t):
        assert set(answer) <= AEGIS_SELECT_KEYS | {"$tool_error"}
    for answer in [*t["fixtures"].values(), t["fixture_overrides"]["LP900000000000000002"]]:
        assert set(answer) == AEGIS_SELECT_KEYS


def test_the_real_aegis_404_reads_as_the_declared_absent_answer(mock):
    """#2739: the tool description says an error or empty result = no person with this code, and the endpoint
    is a lookup by key, so aegis 404 (VaccineFamilyManagement:00404) is the contract's absent answer ``{}``
    (x-agentos-absent-on, as Jira / Confluence), never a tool error. Remove the declaration => red."""
    schema = _tool()["output_schema"]
    assert schema["x-agentos-absent-on"] == [404]
    nf = _ask(mock, "LP900000000000000008")
    status = upstream_status({"isError": True, "content": [{"type": "text", "text": nf["$tool_error"]}]})
    assert status == 404 and absent_output(schema, status) == {}
    failed = _ask(mock, "LP900000000000000009")  # 500 stays an error: read_failed
    status = upstream_status({"isError": True, "content": [{"type": "text", "text": failed["$tool_error"]}]})
    assert status == 500 and absent_output(schema, status) is None
