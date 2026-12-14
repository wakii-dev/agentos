"""Spec ams-sr-09-1 R-2 / R-6 (#2757, #3142) — the IAM reads served by aegis (``library-lc-iam`` 1.1.0, servers ``iam-catalog``
and ``iam-user-access``; contract: aegis main 560cb479, kong-routes/apis/lc-iam-service/tools.yaml). Pinned
(red when the property breaks):
  * one definition = one tool = one job, read L0, credential required, every input required, passed to the aegis
    camelCase argument unchanged, aegis wire (no annotations, no outputSchema);
  * the boundary contract: the outputs a skill declares == the keys of the fixture's ``output_schema`` == the keys
    of the aegis ``response.select`` restated below (the mock must not drift from aegis);
  * no email / account name reaches AgentOS (aegis drops them, so a user is matched by employee code, AD-8);
  * the synthetic searchText / applicationTenantId values the SR-09.1 golden is built on, each answering what the
    fixture comment says.
"""
from __future__ import annotations
import json
from pathlib import Path
import jsonschema
import pytest
from services.runtime.skills.contract_trial import trial
from services.runtime.tools.mcp_aegis_result import upstream_status
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc-iam"
#: skill_id -> (server, tool, [(skill input, aegis argument)], [(output name, type)])
DEFS = {
    "mcp_iam_catalog_list_iam_tenants": ("iam-catalog", "listIamTenants", [], [("items", "array")]),
    "mcp_iam_catalog_list_iam_applications": ("iam-catalog", "listIamApplications", [], [("items", "array")]),
    "mcp_iam_catalog_list_iam_roles": ("iam-catalog", "listIamRoles",
                                       [("application_tenant_id", "applicationTenantId")], [("items", "array")]),
    "mcp_iam_user_access_find_iam_user": (
        "iam-user-access", "findIamUser",
        [("tenant_id", "tenantId"), ("search_text", "searchText"), ("page_index", "pageIndex")],
        [("total", "integer"), ("users", "array")]),
    "mcp_iam_user_access_list_iam_user_applications": (
        "iam-user-access", "listIamUserApplications", [("user_id", "userId")], [("items", "array")]),
    "mcp_iam_user_access_list_iam_user_roles": (
        "iam-user-access", "listIamUserRoles",
        [("application_tenant_id", "applicationTenantId"), ("user_id", "userId")], [("items", "array")]),
}
#: the keys of ``response.select`` per tool on aegis origin/main 7973fe15, restated on purpose
AEGIS_SELECT_KEYS = {
    "listIamTenants": {"tenantId", "name", "description"},
    "listIamApplications": {"applicationTenantId", "applicationId", "application", "description", "deleted",
                            "tenantId", "tenant"},
    "listIamRoles": {"roleId", "name", "description", "isDefault"},
    "findIamUser": {"userId", "employeeCode", "titleCode", "title"},
    "listIamUserApplications": {"applicationTenantId", "applicationId", "application", "tenantId", "tenant"},
    "listIamUserRoles": {"roleId", "name", "description", "isGroup"},
}
#: dropped by aegis (``email`` and ``accountName`` of GetUsersByAppIdResDTO): never in an answer or a schema
DROPPED = {"email", "accountname"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg
    return pkg


def _entry(skill_id: str) -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == skill_id]
    return entry


def _doc(server: str) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


def _tool(server: str, tool: str) -> dict:
    (found,) = [t for t in _doc(server)["tools"] if t["name"] == tool]
    return found


def _names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _names(value)


def _item_keys(schema: dict) -> set[str]:
    props = schema["properties"]
    node = props["items"]["items"] if "items" in props else props["users"]["items"]
    return set(node["properties"])


def _ask(mock, server: str, tool: str, args: dict) -> dict:
    out = mock.resolve_output(server, tool, args)
    if "$tool_error" in out:
        return out
    schema = _tool(server, tool)["output_schema"]
    view = contract_view(hub_view(out), schema)
    jsonschema.validate(view, schema)
    return view


def _find(mock, text: str) -> dict:
    return _ask(mock, "iam-user-access", "findIamUser", {"tenantId": "ten-0001", "searchText": text, "pageIndex": 1})
def _roles(mock, user_id: str) -> dict:
    return _ask(mock, "iam-user-access", "listIamUserRoles", {"applicationTenantId": "att-0001", "userId": user_id})


@pytest.mark.parametrize("skill_id", sorted(DEFS))
def test_each_definition_is_one_aegis_read_with_the_platform_labels(skill_id):
    server, tool, params, outs = DEFS[skill_id]
    e, t = _entry(skill_id), _tool(server, tool)
    snake = "".join(f"_{c.lower()}" if c.isupper() else c for c in tool)
    assert skill_id == f"mcp_{server.replace('-', '_')}_{snake}"
    assert (e["mcp_server"], e["tools"]) == (server, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == ("published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None  # not yet called on CI (spec ams-sr-09-1 T-4)
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{server}.{tool}"}
    assert "Chỉ đọc" in spec["mission"]
    assert [(i["name"], i["required"]) for i in spec["inputs"]] == [(n, True) for n, _ in params]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [(n, True) for n, _ in params]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, tool, "none")
    assert op["params"]["arguments"] == {arg: "${%s}" % name for name, arg in params}
    # stage-1 shape: no soft read (the consumer handles a failed read with for_each on_item_error: continue, as SR-18.1)
    assert "on_tool_error" not in op["params"]
    schema = t["input_schema"]
    assert list(schema["properties"]) == [arg for _, arg in params]
    assert schema["required"] == [arg for _, arg in params] and schema["additionalProperties"] is False
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == outs


def test_the_pack_is_the_six_iam_definitions_and_old_iam_is_untouched():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.1.0"
    assert [s["skill_id"] for s in pack["skills"]] == list(DEFS)
    old = load_pack("library-iam")  # the mock server `iam` of wf_ams_sr_09_1 1.1.7 stays until stage 2
    assert not set(DEFS) & {s["skill_id"] for s in old["skills"]}


def test_the_page_index_is_an_integer_input_that_starts_at_one():
    e = _entry("mcp_iam_user_access_find_iam_user")
    (page,) = [i for i in e["spec"]["inputs"] if i["name"] == "page_index"]
    assert page["type"] == "integer" and "bắt đầu từ 1" in page["description"]  # verified on the IAM web (#3132)
    assert _tool("iam-user-access", "findIamUser")["input_schema"]["properties"]["pageIndex"]["type"] == "integer"
def test_the_retired_find_iam_user_access_is_gone():
    assert "findIamUserAccess" not in {t["name"] for t in _doc("iam-user-access")["tools"]}
    assert "mcp_iam_user_access_find_iam_user_access" not in {s["skill_id"] for s in load_pack(PACK_ID)["skills"]}
@pytest.mark.parametrize("skill_id", sorted(DEFS))
def test_outputs_equal_fixture_keys_equal_the_aegis_select(skill_id):
    server, tool, _, outs = DEFS[skill_id]
    schema = _tool(server, tool)["output_schema"]
    assert [(k, v["type"] if isinstance(v["type"], str) else next(x for x in v["type"] if x != "null"))
            for k, v in schema["properties"].items()] == outs
    assert _item_keys(schema) == AEGIS_SELECT_KEYS[tool]
    assert schema["additionalProperties"] is False


def test_the_user_access_answer_is_optional_and_the_list_answers_are_a_hub_items_view():
    assert _tool("iam-user-access", "findIamUser")["output_schema"]["required"] == []
    for server, tool in (("iam-catalog", "listIamTenants"), ("iam-catalog", "listIamApplications"),
                         ("iam-catalog", "listIamRoles"), ("iam-user-access", "listIamUserApplications"),
                         ("iam-user-access", "listIamUserRoles")):
        t = _tool(server, tool)
        assert t["output_schema"]["required"] == ["items"] and isinstance(t["fixtures"]["default"], list)


def test_no_email_or_account_name_reaches_agentos():
    for server in ("iam-catalog", "iam-user-access"):
        for t in _doc(server)["tools"]:
            names = {n.casefold() for n in (*_names(t["output_schema"]), *_names(t["fixtures"]),
                                            *_names(t.get("fixture_overrides") or {}))}
            assert names & DROPPED == set()


@pytest.mark.parametrize("server", ["iam-catalog", "iam-user-access"])
def test_the_fixture_passes_the_mock_contract_and_publishes_the_aegis_wire(mock, server):
    from tools.mcp_mock.contract import validate_fixture
    validate_fixture(_doc(server), expected_key=server)
    assert server in mock.server_keys()
    assert server not in mock.contract_server_keys()  # aegis wire: no annotations
    assert _doc(server)["wire"] == {"mcp_path": f"/mcp/{server}", "annotations": False,
                                    "output_schema": False, "structured_content": False}


@pytest.mark.parametrize("skill_id", sorted(DEFS))
def test_definition_contract_on_the_mock(mock, skill_id):
    assert trial(mock, _entry(skill_id))


def test_the_application_list_has_an_ambiguous_name_pair_and_a_deleted_row(mock):
    apps = _ask(mock, "iam-catalog", "listIamApplications", {})["items"]
    assert len(apps) >= 3
    names = [a["application"] for a in apps if not a["deleted"]]
    assert names.count("Mock Portal") == 2  # one system name, two applications (two tenants): ask the Monitor
    assert {a["tenantId"] for a in apps if a["application"] == "Mock Portal"} == {"ten-0001", "ten-0002"}
    assert [a["applicationTenantId"] for a in apps if a["deleted"]] == ["att-0004"]
    assert len({a["applicationTenantId"] for a in apps}) == len(apps)


def test_the_roles_are_keyed_by_application_tenant_id(mock):
    def names(att):
        return [r["name"] for r in _ask(mock, "iam-catalog", "listIamRoles",
                                        {"applicationTenantId": att})["items"]]
    assert names("att-0001") == ["Mock Viewer", "Mock Editor", "Mock Admin"]
    assert names("att-0002") == ["Mock Portal User"]
    assert names("att-0003") == ["Mock Portal User", "Mock Portal Manager"]
    assert names("att-9999") == names("att-0001")  # any other id answers the default


def test_the_tenants_answer(mock):
    assert [t["tenantId"] for t in _ask(mock, "iam-catalog", "listIamTenants", {})["items"]] == ["ten-0001", "ten-0002"]


def test_the_synthetic_search_texts_the_golden_builds_on(mock):
    assert _tool("iam-user-access", "findIamUser")["fixture_by_argument"] == "searchText"
    assert _tool("iam-user-access", "listIamUserRoles")["fixture_by_argument"] == "userId"
    has = _find(mock, "90001")
    assert has["total"] == 1 and has["users"][0]["employeeCode"] == "90001" and has["users"][0]["userId"] == "u-90001"
    assert [r["name"] for r in _roles(mock, "u-90001")["items"]] == ["Mock Editor"]  # found WITH the requested role
    assert [r["name"] for r in _roles(mock, "u-90002")["items"]] == ["Mock Viewer"]  # found WITHOUT it
    assert _find(mock, "90003") == {"total": 0, "users": []}
    many = _find(mock, "90004")
    assert many["total"] == 2 and [u["employeeCode"] for u in many["users"]] == ["90004", "90041"]
    assert _roles(mock, "u-90006")["items"] == []  # found, no role at all
    (group,) = _roles(mock, "u-90007")["items"]  # #3132: a role through a group is a role
    assert (group["name"], group["isGroup"]) == ("Mock Editor", True)
    assert "IAMAPI:00212" in _roles(mock, "u-90008")["$tool_error"]  # the 403 of #3132: cannot check, never "no role"
