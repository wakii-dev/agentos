"""Spec ams-sr-22-2-lc-promotion R-4, T-1 — the Long Châu promotion reads served by aegis
(``library-lc`` 1.6.0, server ``lc-promotion-read``; aegis MR !219).

Pinned (red when the property is broken):
  * one definition = one tool = one job on ``lc-promotion-read``: ``findPromotionByCode``
    (``promotion_code`` → ``promotionCode``) and ``getPromotionConditionById`` (``promotion_id`` →
    ``id``); ``mcp_<server>_<tool>`` in snake case, ``library_key`` ``mcp:<server>.<tool>``, read
    L0, credential required; both pass the contract trial on the mock; every earlier entry stays
    (the two are appended last);
  * the three-way boundary contract: the outputs each skill declares == the keys of the
    fixture's ``output_schema`` == the keys of the aegis ``response.select`` (restated below from
    connectors/aegis kong-routes/apis/lc-promotion-service/tools.yaml, 2026-11-16), same order;
    a found item carries every select key of aegis, nested shapes included;
  * no employee name anywhere (createdByName / updateByName cut at aegis), codes only;
  * the synthetic records the wf_ams_sr_22_2 golden is built on: active, expired, excluding
    another code, shop-restricted, edited after the order, not found, duplicate, 403 without
    Promotion.View — and no run of 9+ digits (the ids are GUID-shaped).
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
SERVER = "lc-promotion-read"
FIND_SID = "mcp_lc_promotion_read_find_promotion_by_code"
COND_SID = "mcp_lc_promotion_read_get_promotion_condition_by_id"
BUYER_SID = "mcp_lc_rsa_order_invoice_buyer_read_get_order_invoice_buyer"

#: aegis ``response.select`` keys, in order (the boundary contract, restated on purpose).
FIND_SELECT = ["totalCount", "items"]
ITEM_KEYS = [
    "id",
    "code",
    "name",
    "status",
    "fromDate",
    "toDate",
    "fromHour",
    "toHour",
    "promotionTypeCode",
    "promotionTypeName",
    "promotionClassName",
    "campaignName",
    "promotionExclude",
    "drugAttrExclusions",
    "customerGroup",
    "channelIds",
    "channelName",
    "applicableMethod",
    "typeApply",
    "timeApply",
    "quantityApply",
    "maxQuantityApply",
    "quotaQty",
    "quotaQtyCurrent",
    "quotaBill",
    "quotaBillCurrent",
    "activeAreas",
    "activeProvinces",
    "activeShops",
    "createdBy",
    "creationTime",
    "updateBy",
    "lastModificationTime",
]
SHOP_KEYS = ["shopCode", "activeDateFrom", "activeDateTo"]
COND_SELECT = ["productComboCode", "input", "output"]
SIDE_KEYS = ["include", "exclude", "drugAttrExclusions"]
VALUE_KEYS = [
    "qualifierCode",
    "qualifierName",
    "operatorCode",
    "operatorName",
    "value",
    "quantity",
    "unit",
    "groupCode",
    "whsType",
]
OUTPUT_VALUE_KEYS = [*VALUE_KEYS, "minValue", "maxValue", "discount"]
EXCLUDE_KEYS = ["qualifierCode", "qualifierName", "operatorCode", "operatorName", "value", "unit"]
#: skill_id → (tool, input name, aegis argument, outputs)
DEFS = {
    FIND_SID: (
        "findPromotionByCode",
        "promotion_code",
        "promotionCode",
        [("totalCount", "integer"), ("items", "array")],
    ),
    COND_SID: (
        "getPromotionConditionById",
        "promotion_id",
        "id",
        [("productComboCode", "string"), ("input", "object"), ("output", "object")],
    ),
}
NAMES = {"createdbyname", "updatebyname", "employeename", "fullname"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry(skill_id: str) -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == skill_id]
    return entry


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool(name: str) -> dict:
    (found,) = [t for t in _doc()["tools"] if t["name"] == name]
    return found


def _canned(tool: dict) -> list:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


def _is_error(answer) -> bool:
    return isinstance(answer, dict) and set(answer) == {"$tool_error"}


def _names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _names(value)


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def test_the_pack_appends_the_two_reads_and_keeps_every_earlier_entry():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.13.0"  # 1.12.0 = INC-24.1 assignment tickets read (#2536); 1.11.0 = INC-24.1 order-history ecom keys (#2536); 1.10.0 = INC-06.1 carrier read (#2499); 1.9.0 = SR-04.2 family reads + write (#2465); 1.8.0 = INC-06.1 (#2025); 1.7.0 = SR-24.01 appends after these (ams-sr-24-01)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    # #2219 appends lc-refund-read after the two promotion reads (test_lc_refund_library_defs); #2205 appends two more after it.
    at = keys.index((BUYER_SID, "1.0.0"))
    assert keys[at:at + 3] == [(BUYER_SID, "1.0.0"), (FIND_SID, "1.0.0"), (COND_SID, "1.0.0")]
    assert len(set(keys)) == len(keys)


@pytest.mark.parametrize("skill_id", list(DEFS))
def test_the_definition_is_one_aegis_read_with_the_platform_labels(skill_id):
    tool, name, arg, _outputs = DEFS[skill_id]
    e, t = _entry(skill_id), _tool(tool)
    assert (e["mcp_server"], e["tools"]) == (SERVER, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published",
        "1.0.0",
        "required",
        "L0",
    )
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{tool}"
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (name, "string", True)
    ]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [(name, True)]
    (op,) = spec["operations"]
    assert (
        op["kind"],
        op["params"]["source"],
        op["params"]["server"],
        op["params"]["tool"],
        op["params"]["idempotency"],
    ) == ("fetch", "mcp", SERVER, tool, "none")
    assert op["params"]["arguments"] == {arg: "${" + name + "}"}
    assert t["input_schema"]["required"] == [arg] and list(t["input_schema"]["properties"]) == [arg]
    assert t["verified_against"] is None  # no employee-token call yet (spec T-0)


@pytest.mark.parametrize("skill_id", list(DEFS))
def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select(skill_id):
    tool, _name, _arg, outputs = DEFS[skill_id]
    props = _tool(tool)["output_schema"]["properties"]
    assert [(o["name"], o["type"]) for o in _entry(skill_id)["spec"]["outputs"]] == outputs
    assert list(props) == [n for n, _ in outputs]
    assert list(props) == (FIND_SELECT if skill_id == FIND_SID else COND_SELECT)


def test_the_nested_shapes_restate_the_aegis_select():
    item = _tool("findPromotionByCode")["output_schema"]["properties"]["items"]["items"]
    assert list(item["properties"]) == ITEM_KEYS
    assert list(item["properties"]["activeShops"]["items"]["properties"]) == SHOP_KEYS
    cond = _tool("getPromotionConditionById")["output_schema"]["properties"]
    for side, values in (("input", VALUE_KEYS), ("output", OUTPUT_VALUE_KEYS)):
        props = cond[side]["properties"]
        assert list(props) == SIDE_KEYS
        assert list(props["include"]["items"]["properties"]) == ["key", "value"]
        assert (
            list(props["include"]["items"]["properties"]["value"]["items"]["properties"]) == values
        )
        assert list(props["exclude"]["items"]["properties"]) == EXCLUDE_KEYS


@pytest.mark.parametrize("tool", ["findPromotionByCode", "getPromotionConditionById"])
def test_every_field_is_optional_nullable_and_no_employee_name(tool):
    t = _tool(tool)
    schema = t["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    names = {n.casefold() for n in _names(schema)} | {
        n.casefold() for a in _canned(t) for n in _names(a)
    }
    assert names & NAMES == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys()
    assert SERVER not in mock.contract_server_keys()  # aegis wire: no annotations


@pytest.mark.parametrize("tool", ["findPromotionByCode", "getPromotionConditionById"])
def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field(tool):
    t = _tool(tool)
    schema = t["output_schema"]
    for answer in _canned(t):
        if not _is_error(answer):
            jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    assert list(default) == list(schema["properties"]) and all(
        v is not None for v in default.values()
    )
    if tool == "findPromotionByCode":
        (it,) = default["items"]
        assert list(it) == ITEM_KEYS and all(v not in (None, "", []) for v in it.values())


def test_the_fixture_is_synthetic():
    for name in ("findPromotionByCode", "getPromotionConditionById"):
        for answer in _canned(_tool(name)):
            if _is_error(answer):
                continue
            assert [s for s in _strings(answer) if re.search(r"\d{9,}", s)] == []


@pytest.mark.parametrize("skill_id", list(DEFS))
def test_definition_contract_on_the_mock(mock, skill_id):
    assert trial(mock, _entry(skill_id))


@pytest.mark.parametrize("skill_id", list(DEFS))
def test_an_output_outside_the_aegis_select_fails_the_trial(mock, skill_id):
    broken = copy.deepcopy(_entry(skill_id))
    broken["spec"]["outputs"].append({"name": "updateByName", "type": "string"})
    with pytest.raises(ContractTrialError, match="updateByName"):
        trial(mock, broken)


def _find(mock, code: str):
    out = mock.resolve_output(SERVER, "findPromotionByCode", {"promotionCode": code})
    if _is_error(out):
        return out
    schema = _tool("findPromotionByCode")["output_schema"]
    view = contract_view(hub_view(out), schema)
    jsonschema.validate(view, schema)
    return view


def _cond(mock, pid: str):
    out = mock.resolve_output(SERVER, "getPromotionConditionById", {"id": pid})
    schema = _tool("getPromotionConditionById")["output_schema"]
    view = contract_view(hub_view(out), schema)
    jsonschema.validate(view, schema)
    return view


def test_the_golden_promotions(mock):
    active = _find(mock, "KM-MOCK-2201")
    assert active["totalCount"] == 1 and active["items"][0]["status"] == 2
    skus = [
        v["value"]
        for g in _cond(mock, active["items"][0]["id"])["input"]["include"]
        for v in g["value"]
    ]
    assert skus == ["00099001"]
    assert _find(mock, "KM-MOCK-2202")["items"][0]["status"] == 3  # expired
    assert _find(mock, "KM-MOCK-2203")["items"][0]["promotionExclude"] == "KM-MOCK-2201"
    assert [s["shopCode"] for s in _find(mock, "KM-MOCK-2204")["items"][0]["activeShops"]] == [
        "99002"
    ]
    edited = _find(mock, "KM-MOCK-2205")["items"][0]
    assert edited["lastModificationTime"] > "2026-11-12" and edited["updateBy"].startswith(
        "NV-MOCK-"
    )
    excluded = _cond(mock, edited["id"])["input"]["exclude"]
    assert [e["value"] for e in excluded] == ["00099003"]
    assert _find(mock, "KM-MOCK-2206") == {"totalCount": 0, "items": []}
    dup = _find(mock, "KM-MOCK-2207")
    assert dup["totalCount"] == 2 and len({i["id"] for i in dup["items"]}) == 2
    denied = _find(mock, "KM-MOCK-2208")
    assert _is_error(denied)
    assert (
        upstream_status(
            {"isError": True, "content": [{"type": "text", "text": denied["$tool_error"]}]}
        )
        == 403
    )
