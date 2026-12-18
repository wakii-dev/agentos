"""Spec ams-dsms-aegis R-1 / R-2 / R-5, T-1 / T-2 / T-3 — the DSMS tools served by aegis (MR !106):
``dsms-master-data`` (lc-master-data-api, read), ``dsms-shop-read`` and ``dsms-shop-write``
(lc-master-data-be, read / write on separate servers).

Pinned (red when the property is broken):
  * ``library-dsms`` 1.1.0 APPENDS seven definitions @1.0.0 and keeps the four published ones;
    one tool = one job, ``mcp_<server>_<tool>``, ``library_key`` ``mcp:<server>.<tool>``, read L0
    on ``fetch``, write L3 on ``tool_call`` with ``run_step`` idempotency, snake-case inputs mapped
    1:1 to the aegis arguments; each passes the contract trial on the mock;
  * each read fixture IS the aegis ``response.select`` allowlist: exact field lists in order,
    nothing that carries a password / account / contact (R-5);
  * R-2: every answer is an object (a bare array is the hub's ``{items}``); no scalar result;
  * the synthetic golden records (shops 89901 / 89902, partial match 89904, two matches 89905);
  * the write inputs reject an incomplete shop value at the boundary (fail loud before the call).
Optional cross-check against the real aegis ``tools.yaml`` when ``AEGIS_KONG_ROUTES`` points at a
checkout (skipped otherwise).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_wire import hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-dsms"
MD, SR, SW = "dsms-master-data", "dsms-shop-read", "dsms-shop-write"
#: (server, tool) → (skill id, level, [(input, aegis argument, type)])
SKILLS = {
    (MD, "getDsmsMasterData"): ("mcp_dsms_master_data_get_dsms_master_data", "L0",
                                [("tenant_name", "TenantName", "string"),
                                 ("template_code", "TemplateCode", "string")]),
    (SR, "findDsmsShop"): ("mcp_dsms_shop_read_find_dsms_shop", "L0", [("search_text", "SearchText", "string")]),
    (SR, "findDsmsWarehouse"): ("mcp_dsms_shop_read_find_dsms_warehouse", "L0",
                                [("search_text", "SearchText", "string")]),
    (SR, "getDsmsShop"): ("mcp_dsms_shop_read_get_dsms_shop", "L0", [("shop_id", "shopId", "string")]),
}
#: #2597 (spec ams-sr-05-1-go-live R-14, aegis #470 / MR !452): one argument per template field,
#: named exactly its propertyName (aegis writes it at value.<field GUID>) — (name, type, required)
SHOP_FIELDS = [(k, "boolean" if k == "status" else "array" if k == "shopType" else "string", True)
               for k in ("code name status shopType nameOnBill shopScope legalEntity address province district "
                         "ward regulatedProvince regulatedWard regulatedAddress region area provinceInside "
                         "regionInsurance wareHouseHO wareHouseHOMRP").split()] + [
    ("shortName", "string", False), ("shortAddress", "string", False),
    ("regulatedShortAddress", "string", False), ("regionInside", "string", False), ("isGDP", "boolean", False),
    ("isSameHubAddress", "boolean", False), ("openingDate", "string", False),
    ("grandOpeningDate", "string", False), ("closingDate", "string", False),
    ("wareHouseHOVaccine", "string", False),  # #2672 (aegis#488): Kho tổng Vaccine, vaccine shops only
    # #2672 (aegis#492, #489): đặc điểm kinh doanh, tài khoản tiền mặt
    ("shopFeatures", "array", False), ("cashAccount", "string", False), ("cashAccountName", "string", False)]
#: R-20: a changed input contract is a NEW skill_id (AD-24) — the 1.0.0 ``value`` ones left the pack
SKILLS.update({
    (SW, "createDsmsShop"): ("mcp_dsms_shop_write_create_dsms_shop_by_field", "L3",
                             [(n, n, t, r) for n, t, r in SHOP_FIELDS]),
    (SW, "updateDsmsShop"): ("mcp_dsms_shop_write_update_dsms_shop_by_field", "L3",
                             [("shop_id", "id", "string", True),
                              ("modify_description", "modifyDescription", "string", True)]
                             + [(n, n, t, r) for n, t, r in SHOP_FIELDS]),
    (SW, "createDsmsWarehouse"): ("mcp_dsms_shop_write_create_dsms_warehouse_by_field", "L3",
                                  [("code", "code", "string", True), ("name", "name", "string", True)]),
})
#: #2834 (SR-05.1 1.9.6, library-dsms 1.4.0): the two filtered master-data reads the evidence image uses to
#: print the ward / district / province names — APPENDED after the 1.1.0 definitions
SKILLS.update({
    (MD, "findDsmsMasterDataByDistrict"): ("mcp_dsms_master_data_find_dsms_master_data_by_district", "L0",
                                           [("tenant_name", "TenantName", "string"),
                                            ("template_code", "TemplateCode", "string"),
                                            ("district", "district", "string")]),
    (MD, "findDsmsMasterDataByRegulatedProvince"): (
        "mcp_dsms_master_data_find_dsms_master_data_by_regulated_province", "L0",
        [("tenant_name", "TenantName", "string"), ("template_code", "TemplateCode", "string"),
         ("regulated_province", "regulatedProvince", "string")]),
})
SKILLS = {k: (sid, lvl, [i if len(i) == 4 else (*i, True) for i in ins]) for k, (sid, lvl, ins) in SKILLS.items()}
OLD_FOUR = ["mcp_dsms_get_shop", "mcp_dsms_get_region", "mcp_dsms_create_warehouses", "mcp_dsms_upsert_shop"]
#: #2672 (aegis#488, #489, #492): wareHouseHOVaccine, shopFeatures, cashAccount, cashAccountName added
#: (optional inputs / nullable outputs = minor, R-20) ⇒
#: library-dsms 1.3.0 APPENDS 1.1.0 of these three; their 1.0.0 stay published (installed workflows pin them)
V110 = ("mcp_dsms_shop_read_get_dsms_shop", "mcp_dsms_shop_write_create_dsms_shop_by_field",
        "mcp_dsms_shop_write_update_dsms_shop_by_field")
#: The aegis response.select allowlists, in order (tools.yaml).
MASTER = ["code", "name", "status", "isSLMS", "region", "province", "regulatedProvince", "provinceInside",
          "warehouseType"]
LISTED = ["id", "code", "name", "status"]
SHOP = ("code name status shopType legalEntity region area province district ward address shortAddress nameOnBill "
        "shortName shopScope wareHouseHO wareHouseHOMRP wareHouseHOVaccine regionInsurance provinceInside regionInside "
        "regulatedProvince regulatedWard regulatedAddress regulatedShortAddress openingDate grandOpeningDate "
        "closingDate shopFeatures isGDP isSameHubAddress cashAccount cashAccountName").split()
WRITTEN = ["id", "code", "name", "templateCode"]
SHOP_REQUIRED = ["code", "name", "status", "shopType", "nameOnBill", "shopScope", "legalEntity", "address",
                 "province", "district", "ward", "region", "area", "regionInsurance", "provinceInside",
                 "regulatedProvince", "regulatedWard", "regulatedAddress", "wareHouseHO", "wareHouseHOMRP"]
#: Never in a DSMS answer (R-5): the national pharmacy portal password / account, contact fields,
#: free text. The shop cash account is named since aegis#489 (1111001 + shop code, derived, #2672).
FORBIDDEN = ("pwdqg", "accdqg", "codedqg", "phone", "ipphone", "fax", "police", "remark",
             "password", "secret", "token")
WH_VALUE = {"code": "89902", "name": "L9902", "status": True,
            "warehouseSubtype": ["010", "020", "030", "040", "050", "060", "073", "077", "090"]}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == name]
    return tool


def _entry(skill_id: str, version: str | None = None) -> dict:
    """The newest definition of ``skill_id`` (or the given version)."""
    want = version or ("1.1.0" if skill_id in V110 else "1.0.0")
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == skill_id and e["version"] == want]
    return entry


def _call(mock, server: str, name: str, args: dict):
    out = mock.resolve_output(server, name, args)
    out = hub_view(out) if isinstance(out, list) else out  # a bare array is the hub's {items}
    jsonschema.validate(out, _tool(server, name)["output_schema"])
    return out


def test_the_pack_appends_the_seven_definitions_and_keeps_the_published_ones():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.4.0"  # #2597: *_by_field; #2672: 1.1.0; #2834: two filtered reads appended
    ids = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    first_seven = [sid for sid, _l, _i in list(SKILLS.values())[:7]]
    assert ids[:4] == [(i, "1.0.0") for i in OLD_FOUR]
    assert ids[4:11] == [(sid, "1.0.0") for sid in first_seven]
    assert ids[11:14] == [(sid, "1.1.0") for sid in V110]
    assert ids[14:] == [(sid, "1.0.0") for sid, _l, _i in list(SKILLS.values())[7:]]


@pytest.mark.parametrize("skill_id", V110)
def test_the_1_1_0_definitions_only_add_the_optional_fields(skill_id):
    """#2672: 1.1.0 = 1.0.0 + the optional fields of aegis#488 / #489 / #492, nothing else changes."""
    old, new = _entry(skill_id, "1.0.0"), _entry(skill_id)
    names = [x["name"] for x in (old["spec"].get("inputs") or []) + (old["spec"].get("outputs") or [])]
    want = {"wareHouseHOVaccine", "shopFeatures", "cashAccount", "cashAccountName"} - set(names)
    n = json.loads(json.dumps(new))
    for d in (n, n["spec"]):
        for key in ("parameters", "inputs", "outputs"):
            if key in d:
                d[key] = [x for x in d[key] if x.get("name") not in want]
    for op in n["spec"]["operations"]:
        args = op["params"].get("arguments")
        if isinstance(args, dict):
            op["params"]["arguments"] = {k: v for k, v in args.items() if k not in want}
    assert {**n, "version": "1.0.0"} == old
    added = [x for x in (new["spec"].get("inputs") or []) + (new["spec"].get("outputs") or [])
             if x["name"] in want]
    assert {x["name"] for x in added} == want and all(x.get("required", False) is False for x in added)


@pytest.mark.parametrize("server,tools", [(MD, ["getDsmsMasterData", "findDsmsMasterDataByProvince", "findDsmsMasterDataByDistrict", "findDsmsMasterDataByRegulatedProvince", "findDsmsMasterDataByRegulatedWard",
                                                "findDsmsMasterDataByArea", "findDsmsMasterDataByRegion", "findDsmsMasterDataByCode"]),  # #3036 aegis#554
                                          (SR, ["findDsmsShop", "findDsmsWarehouse", "getDsmsShop"]),
                                          (SW, ["createDsmsShop", "updateDsmsShop", "createDsmsWarehouse"])])
def test_the_servers_are_aegis_wire_servers_split_by_read_and_write(mock, server, tools):
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    assert doc["server_key"] == server and [t["name"] for t in doc["tools"]] == tools
    assert doc["wire"] == {"mcp_path": f"/mcp/{server}", "annotations": False,
                           "output_schema": False, "structured_content": False}
    assert server not in mock.contract_server_keys()
    effects = {t["effects"] for t in doc["tools"]}
    assert effects == ({"write"} if server == SW else {"read"})  # a server never mixes read and write


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_the_definition_is_one_aegis_tool_with_the_platform_labels(key):
    server, name = key
    skill_id, level, inputs = SKILLS[key]
    write = level == "L3"
    e, t = _entry(skill_id), _tool(server, name)
    assert (e["mcp_server"], e["tools"]) == (server, [name])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.1.0" if skill_id in V110 else "1.0.0", "required", level)
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == (
        ("write", "L3", "run_step") if write else ("read", "L0", "none"))
    assert t["verified_against"] is None  # no aegis probe yet (MR !106 not delivered)
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == ("action" if write else "fetch")
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{name}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (n, ty, req) for n, _a, ty, req in inputs]
    assert [p["name"] for p in e["parameters"]] == [n for n, _a, _t, _r in inputs]
    (op,) = spec["operations"]
    assert op["kind"] == ("tool_call" if write else "fetch")
    assert (op["params"]["server"], op["params"]["tool"]) == (server, name)
    assert op["params"]["idempotency"] == ("run_step" if write else "none")
    assert (op["params"].get("source") == "mcp") is (not write)
    assert op["params"]["arguments"] == {a: "${" + n + "}" for n, a, _t, _r in inputs}
    schema = t["input_schema"]
    assert schema["additionalProperties"] is False
    assert list(schema["properties"]) == [a for _n, a, _t, _r in inputs]
    assert schema["required"] == [a for _n, a, _t, req in inputs if req]
    props = t["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null") if isinstance(p["type"], list) else p["type"])
        for k, p in props.items()]


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_definition_contract_on_the_mock(mock, key):
    assert trial(mock, _entry(SKILLS[key][0]))
    if SKILLS[key][0] in V110:  # the published 1.0.0 still installs against the same tool (#2672)
        assert trial(mock, _entry(SKILLS[key][0], "1.0.0"))


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    """A definition promising a field aegis cuts (the national pharmacy portal account) is refused."""
    broken = json.loads(json.dumps(_entry(SKILLS[(SR, "getDsmsShop")][0])))
    broken["spec"]["outputs"].append({"name": "accDQG", "type": "string"})
    with pytest.raises(ContractTrialError, match="accDQG"):
        trial(mock, broken)


def test_each_read_fixture_is_the_aegis_select_field_for_field():
    master = _tool(MD, "getDsmsMasterData")["output_schema"]
    assert list(master["properties"]) == ["items"] and master["required"] == ["items"]
    assert list(master["properties"]["items"]["items"]["properties"]) == MASTER
    for name in ("findDsmsShop", "findDsmsWarehouse"):
        out = _tool(SR, name)["output_schema"]
        assert list(out["properties"]) == ["total", "items"] and out["required"] == ["total", "items"]
        assert list(out["properties"]["items"]["items"]["properties"]) == LISTED
    shop = _tool(SR, "getDsmsShop")["output_schema"]
    assert list(shop["properties"]) == SHOP and shop["required"] == []
    assert all("null" in p["type"] for p in shop["properties"].values())
    for server, name in SKILLS:
        schema = _tool(server, name)["output_schema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False  # R-2


def test_no_password_account_or_contact_field_crosses_the_boundary():
    def names(node: dict):
        for key, prop in (node.get("properties") or {}).items():
            yield key
            yield from names(prop)
        if isinstance(node.get("items"), dict):
            yield from names(node["items"])

    for server, name in SKILLS:
        t = _tool(server, name)
        assert [n for n in names(t["output_schema"]) if any(f in n.casefold() for f in FORBIDDEN)] == []
        assert [n for n in names(t["input_schema"]) if any(f in n.casefold() for f in FORBIDDEN)] == []
    assert list(_tool(SW, "createDsmsShop")["output_schema"]["properties"]) == WRITTEN


def test_the_master_data_golden_records(mock):
    get = lambda code: _call(mock, MD, "getDsmsMasterData", {"TenantName": "flc", "TemplateCode": code})  # noqa: E731
    regions = get("Region")["items"]
    assert [r["name"] for r in regions] == ["Miền Mock A", "Miền Mock B", "Miền Mock C"]
    assert [p["code"] for p in regions[0]["province"]] == ["901", "902"]
    assert [p["code"] for p in regions[1]["province"]] == ["903"]
    assert [i["code"] for i in get("WarehouseSubType")["items"]] == [
        "010", "020", "030", "040", "050", "060", "073", "077", "090"]
    assert {"Area", "WarehouseType", "ShopType", "CountryRegion"} == {
        k for k in ("Area", "WarehouseType", "ShopType", "CountryRegion") if get(k)["items"]}


def test_the_shop_lookup_golden_records(mock):
    find = lambda text: _call(mock, SR, "findDsmsShop", {"SearchText": text})  # noqa: E731
    assert [i["code"] for i in find("89901")["items"]] == ["89901"]
    assert find("89903") == {"total": 0, "items": []}  # no shop ⇒ empty, never an error
    partial = find("89904")  # a PARTIAL match: the caller must compare the code (AD-2)
    assert partial["total"] == 1 and partial["items"][0]["code"] == "189904"
    two = find("89905")
    assert two["total"] == 2 and [i["code"] for i in two["items"]] == ["89905", "89905B"]
    wh = lambda text: _call(mock, SR, "findDsmsWarehouse", {"SearchText": text})  # noqa: E731
    assert [(i["code"], i["name"]) for i in wh("89901")["items"]] == [("89901", "L9901")]
    assert wh("89902")["items"] == []  # shop 89902 has no warehouse yet


def test_the_shop_detail_golden_records(mock):
    sid = _call(mock, SR, "findDsmsShop", {"SearchText": "89901"})["items"][0]["id"]
    shop = _call(mock, SR, "getDsmsShop", {"shopId": sid})
    assert list(shop) == SHOP and shop["code"] == "89901" and shop["province"] == "901"
    other = _call(mock, SR, "getDsmsShop", {"shopId": _call(
        mock, SR, "findDsmsShop", {"SearchText": "89902"})["items"][0]["id"]})
    assert other["province"] == "903" and other["region"] == "00902"
    assert _call(mock, SR, "getDsmsShop", {"shopId": "NO-SUCH-SHOP"}) == {}


def _shop_args() -> dict:
    """All 29 arguments of createDsmsShop (the optional ones too), typed as aegis !452 publishes them."""
    required = {k: "x" for k in SHOP_REQUIRED if k not in ("status", "shopType")}
    optional = {k: (True if t == "boolean" else ["VAC2"] if t == "array" else "x") for k, t, r in SHOP_FIELDS if not r}
    return {**required, "status": True, "shopType": ["LC"], **optional}


def test_the_write_tools_refuse_an_incomplete_call_before_the_call(mock):
    """#2597 (R-14): one argument per template field; a missing required one, an unknown one (the old
    ``value`` object included) and a wrong type fail at the boundary, before the call."""
    mock.validate_arguments(SW, "createDsmsShop", _shop_args())
    mock.validate_arguments(SW, "createDsmsShop", {k: v for k, v in _shop_args().items()
                                                   if k in SHOP_REQUIRED})  # the optional ones may be absent
    mock.validate_arguments(SW, "updateDsmsShop", {"id": "i", "modifyDescription": "TADS-1", **_shop_args()})
    mock.validate_arguments(SW, "createDsmsWarehouse", {"code": "89902", "name": "L9902"})
    for key in SHOP_REQUIRED:  # every required Shop argument is enforced
        with pytest.raises(jsonschema.ValidationError):
            mock.validate_arguments(SW, "createDsmsShop", {k: v for k, v in _shop_args().items() if k != key})
    for bad in ({**_shop_args(), "value": {"code": "x"}},          # the old shape is gone
                {**_shop_args(), "shopType": []},                  # at least one shop type
                {**_shop_args(), "shopType": "F"},                 # an array, not a text
                {**_shop_args(), "status": "true"},                # a boolean, not a text
                {**_shop_args(), "shortName": None},               # no argument admits null (AD-22 drops it first)
                {**_shop_args(), "pwDQG": "x"}):                   # a field the tool does not name
        with pytest.raises(jsonschema.ValidationError):
            mock.validate_arguments(SW, "createDsmsShop", bad)
    for bad in ({"code": "89902"}, {"name": "L9902"},
                {"code": "89902", "name": "L9902", "status": True},
                {"code": "89902", "name": "L9902", "warehouseSubtype": ["010"]}):
        with pytest.raises(jsonschema.ValidationError):  # status / sub-warehouses are fixed by aegis
            mock.validate_arguments(SW, "createDsmsWarehouse", bad)
    with pytest.raises(jsonschema.ValidationError):  # update needs the id and the reason
        mock.validate_arguments(SW, "updateDsmsShop", _shop_args())


@pytest.mark.parametrize("key", list(SKILLS), ids=lambda k: k[1])
def test_the_mock_serves_the_aegis_wire_and_refuses_a_wrong_argument(mock, key):
    server, name = key
    _sid, _lvl, inputs = SKILLS[key]
    served = {t["name"]: t for t in mock.wire_tools(server)}[name]
    assert "annotations" not in served and "outputSchema" not in served
    assert served["inputSchema"]["required"] == [a for _n, a, _t, req in inputs if req]
    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments(server, name, {})
    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments(server, name, {inputs[0][1]: "x", "employeeCode": "NV-MOCK-001"})


AEGIS = os.environ.get("AEGIS_KONG_ROUTES", "")


@pytest.mark.skipif(not AEGIS or not Path(AEGIS, "apis", "lc-master-data-be", "tools.yaml").is_file(),
                    reason="AEGIS_KONG_ROUTES (aegis kong-routes checkout) not set")
def test_the_contract_matches_the_aegis_tools_yaml():
    """Both sides at once: tool names, argument names (path / query / body) and the fixed / select keys."""
    import yaml

    aegis = {}
    for api in ("lc-master-data-api", "lc-master-data-be"):
        doc = yaml.safe_load(Path(AEGIS, "apis", api, "tools.yaml").read_text(encoding="utf-8"))
        servers = [doc["server"]["name"]] if "server" in doc else None
        for t in doc["tools"]:
            aegis[t["name"]] = (t.get("server") or servers[0], [a["name"] for a in t.get("args", [])], t)
    assert set(aegis) == {n for _s, n in SKILLS}
    for (server, name), (_sid, _lvl, inputs) in SKILLS.items():
        a_server, a_args, tool = aegis[name]
        assert a_server == server, name
        assert a_args == [arg for _n, arg, _t, _r in inputs], name
        select = (tool.get("response") or {}).get("select", "")
        if name == "getDsmsShop":  # allowlist, key by key
            assert [p.split(":")[0] for p in select.strip("{}").split(",")] == SHOP
        elif name in ("findDsmsShop", "findDsmsWarehouse"):
            assert "items.#.{id:id,code:code,name:name,status:status}" in select
