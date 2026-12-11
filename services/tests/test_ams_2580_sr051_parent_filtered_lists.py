"""#2580 — SR-05.1 1.5.5: Quận / Phường / Phường (sau sáp nhập) are listed from their parent.

aegis#465 (!447) added three filter tools to dsms-master-data (DSMS filters
``GET /api/Data/{TenantName}/{TemplateCode}?<parent>=<code>``; read on CI 2026-11-30:
MapWard?district=718 → 14 rows, MapDistrict?province=23 → 22, MapRegulatedWard?
regulatedProvince=25 → 148), so the card no longer loads the 10,711-row ward list the
gateway cannot carry. Each child list reads its PARENT card input (#1831): an empty parent
⇒ the card asks for it first instead of calling with an invented value.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY, bound_arguments
from services.tests.test_ams_2534_sr051_card_lists import _board, _workflow

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "tools/mcp_mock/fixtures/dsms-master-data.json"
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
#: card input → (tool, filter argument, parent run input, DSMS template); #2792: standard catalogs
#: (CI 08/12/2026: District?province=26 → 30, Ward?district=277 → 14, RegulatedWard?regulatedProvince=01 → 126)
CHILDREN = {
    "district": ("findDsmsMasterDataByProvince", "province", "province", "District"),
    "ward": ("findDsmsMasterDataByDistrict", "district", "district", "Ward"),
    "regulated_ward": ("findDsmsMasterDataByRegulatedProvince", "regulatedProvince",
                       "regulated_province", "RegulatedWard"),
}


def _card_sources() -> dict[str, dict]:
    card = next(s for s in _workflow()["definition"]["steps"] if s["id"] == "s02_approval")
    # shop 1 of the repeat (bản 7, #2610): the `{s}` placeholder is empty there
    return {e["name"]: json.loads(json.dumps(e[OPTIONS_FROM_KEY]).replace("{s}", ""))
            for e in card["editable_inputs"] if OPTIONS_FROM_KEY in e}


@pytest.mark.parametrize("name", sorted(CHILDREN))
def test_a_child_list_asks_for_its_parent_first_then_filters_by_it(name):
    tool, arg, parent, template = CHILDREN[name]
    source = _card_sources()[name]
    assert (source["server"], source["tool"]) == ("dsms-master-data", tool)
    board = _board(_workflow())
    # parent still empty on the card ⇒ nothing is called, the card names the parent to fill
    bound, missing = bound_arguments(source, board)
    assert missing == [parent] and arg not in bound
    bound, missing = bound_arguments(source, {**board, parent: "718"})
    assert missing == [] and bound == {"TenantName": "flc", "TemplateCode": template, arg: "718"}


def test_the_parent_lists_themselves_stay_unfiltered():
    sources = _card_sources()
    # #3036: area, province, regulated_province (← region) and province_inside (← area) are now
    # child lists too (test_ams_3036_sr051_region_area_lists); region and legal entity have no parent
    for name in ("legal_entity", "region"):
        assert sources[name]["tool"] == "getDsmsMasterData", name


def test_the_contract_declares_each_filter_tool_as_a_read_with_its_parent_required():
    tools = {t["name"]: t for t in json.loads(CONTRACT.read_text(encoding="utf-8"))["tools"]}
    for tool, arg, _parent, _template in CHILDREN.values():
        t = tools[tool]
        assert (t["effects"], t["delegation_level"]) == ("read", "L0"), tool
        assert set(t["input_schema"]["required"]) == {"TenantName", "TemplateCode", arg}, tool
        item = t["output_schema"]["properties"]["items"]["items"]["properties"]
        assert {"code", "name", "district", "province", "regulatedProvince"} <= set(item), tool


def test_the_pack_installs_the_filter_tools_on_dsms_master_data():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "dsms-master-data")
    assert {t for t, *_ in CHILDREN.values()} | {"getDsmsMasterData", "findDsmsMasterDataByRegulatedWard",
                                                 "findDsmsMasterDataByArea", "findDsmsMasterDataByRegion",
                                                 "findDsmsMasterDataByCode"} == set(server["allow_tools"])  # + #2799, #3036
    assert _workflow()["version"] == "1.11.1"  # 1.10.0: #2924 issue_type_to; 1.5.6: #2585, 1.5.7: #2597, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
