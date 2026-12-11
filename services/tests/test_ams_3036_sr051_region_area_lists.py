"""#3036 — SR-05.1 1.11.0: Khu vực, Tỉnh, Tỉnh hành chính follow the Vùng on the card; Tỉnh/thành
phân cấp follows the Khu vực.

AMS (anh Khải, 10/12, TADS-68643): choosing another Khu vực left the Tỉnh/thành phân cấp list
showing EVERY ProvinceInside row of DSMS (762, many with the same name — «Cà Mau» 8, «Đà Nẵng» 18,
one per area), so the reviewer could not tell which code to pick. aegis#554 (!537) added three
filter tools to dsms-master-data; DSMS answers (read on CI 2026-12-10):
``ProvinceInside?area=00805`` → 2 rows (Đà Nẵng 00806 and 10000 Default),
``Area?region=00570`` → 36, ``Region?code=00570`` → 1 row with its ``province[]`` and
``regulatedProvince[]``. The provinceInside of 24 real shops of differing areas is in
``ProvinceInside?area=`` 24 / 24 times (``Area.provinceInside`` only 10 / 24), so that is the
source. Each list reads its PARENT card field (#1831), as ward ← district: an empty parent ⇒
nothing is called and the card asks for it first.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.api import _approval_options as ao
from services.runtime.approval_repeat import expand_definition
from services.runtime.tools.mcp_arg_validate import validate_schema
from services.runtime.tools.mcp_options import (
    OPTIONS_FROM_KEY, OptionsSourceError, bound_arguments, parse_source, pick)
from services.tests.test_ams_2534_sr051_card_lists import _board, _workflow

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "tools/mcp_mock/fixtures/dsms-master-data.json"
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
#: card field → (tool, filter argument, parent card field, DSMS template, rows pointer)
CHILDREN = {
    "province_inside": ("findDsmsMasterDataByArea", "area", "area", "ProvinceInside", "/items"),
    "area": ("findDsmsMasterDataByRegion", "region", "region", "Area", "/items"),
    "province": ("findDsmsMasterDataByCode", "code", "region", "Region", "/items/0/province"),
    "regulated_province": ("findDsmsMasterDataByCode", "code", "region", "Region",
                           "/items/0/regulatedProvince"),
}
#: tool → (required filter argument, fields of a row) — the aegis#554 allowlists
CONTRACTS = {
    "findDsmsMasterDataByArea": ("area", {"code", "name", "status", "area", "province"}),
    "findDsmsMasterDataByRegion": ("region", {"code", "name", "status", "region"}),
    "findDsmsMasterDataByCode": ("code", {"code", "name", "status", "province", "regulatedProvince"}),
}
#: ProvinceInside?area=00805 on DSMS CI 2026-12-10 (shape) + a second province of the area
INSIDE = [
    {"code": "00806", "name": "Đà Nẵng", "status": True,
     "area": [{"code": "00805", "name": "Miền Trung - KVBO"}], "province": {"code": "17", "name": "Đà Nẵng"}},
    {"code": "10000", "name": "Default", "status": True,
     "area": [{"code": "00805", "name": "Miền Trung - KVBO"}, {"code": "01656", "name": "Miền Trung - KV32"}],
     "province": {"code": "23", "name": "Hồ Chí Minh"}},
]
#: Region?code=00570 (shape): one row, the province lists of the region
REGION = [{"code": "00570", "name": "Miền Trung", "status": True,
           "province": [{"code": "17", "name": "Đà Nẵng"}, {"code": "40", "name": "Tỉnh Nghệ An"}],
           "regulatedProvince": [{"code": "48", "name": "Thành phố Đà Nẵng"},
                                 {"code": "40", "name": "Tỉnh Nghệ An"}]}]


def _entries(definition: dict | None = None) -> dict[str, dict]:
    definition = definition or _workflow()["definition"]
    card = next(s for s in definition["steps"] if s["id"] == "s02_approval")
    return {e["name"]: e for e in card["editable_inputs"]}


def _source(name: str, key: str = OPTIONS_FROM_KEY) -> dict:
    # shop 1 of the repeat (#2610): the `{s}` placeholder is empty there
    return json.loads(json.dumps(_entries()[name][key]).replace("{s}", ""))


@pytest.mark.parametrize("name", sorted(CHILDREN))
def test_a_list_asks_for_its_parent_first_then_filters_by_it(name):
    tool, arg, parent, template, items = CHILDREN[name]
    source = _source(name)
    assert (source["server"], source["tool"], source["items"]) == ("dsms-master-data", tool, items)
    board = _board(_workflow())
    bound, missing = bound_arguments(source, board)  # parent still empty: nothing is called
    assert missing == [parent] and arg not in bound
    bound, missing = bound_arguments(source, {**board, parent: "00570"})
    assert missing == [] and bound == {"TenantName": "flc", "TemplateCode": template, arg: "00570"}


@pytest.mark.parametrize("name", sorted(CHILDREN))
def test_shop_k_reads_its_own_parent_field(name):
    _tool, arg, parent, _template, _items = CHILDREN[name]
    wf = _workflow()
    board = _board(wf)
    board["s01c_lookup"]["rows_derived"][0]["shops"] = [{"code": "89901"}, {"code": "89902"}]
    entry = _entries(expand_definition(wf["definition"], "s02_approval", board))[f"{name}_2"]
    bound, missing = bound_arguments(entry[OPTIONS_FROM_KEY], board)
    assert missing == [f"{parent}_2"]
    bound, _ = bound_arguments(entry[OPTIONS_FROM_KEY], {**board, f"{parent}_2": "00805",
                                                         parent: "99999"})
    assert bound[arg] == "00805"  # shop 2's own field, never shop 1's


def test_province_inside_lists_the_provinces_of_the_area_without_default():
    choices = pick({"items": INSIDE}, parse_source(_source("province_inside"), default_server=None))
    assert [(c.value, c.label) for c in choices] == [("00806", "Đà Nẵng (00806)")]
    only_default = {"items": [INSIDE[1]]}
    with pytest.raises(OptionsSourceError):  # an area with no province but Default: said, not empty
        pick(only_default, parse_source(_source("province_inside"), default_server=None))


def test_the_default_province_inside_cannot_be_typed_either():
    from services.runtime.approval_amendments import editable_inputs

    allowed = editable_inputs(_workflow()["definition"], "s02_approval")
    problems = ao.excluded_problems(allowed, {"province_inside": (None, "10000")},
                                    _workflow()["definition"])
    assert "province_inside" in problems
    assert ao.excluded_problems(allowed, {"province_inside": (None, "00806")},
                                _workflow()["definition"]) == {}


@pytest.mark.parametrize("name,want", [
    ("province", [("17", "Đà Nẵng (17)"), ("40", "Tỉnh Nghệ An (40)")]),
    ("regulated_province", [("48", "Thành phố Đà Nẵng (48)"), ("40", "Tỉnh Nghệ An (40)")])])
def test_the_provinces_are_the_lists_of_the_region_row(name, want):
    choices = pick({"items": REGION}, parse_source(_source(name), default_server=None))
    assert [(c.value, c.label) for c in choices] == want


def test_an_unknown_region_says_so_instead_of_an_empty_list():
    with pytest.raises(OptionsSourceError):
        pick({"items": []}, parse_source(_source("province"), default_server=None))


def test_the_province_inside_suggestions_follow_the_area_now_on_the_card(monkeypatch):
    """The suggestion re-reads the area as the card holds it (an edit re-computes it); the run's
    static suggestion stays the fallback and the prefill (prefill reads it when the card is built)."""
    from services.runtime.tools.mcp_options import Choice

    entry = _entries()["province_inside"]
    source = _source("province_inside", "suggested_from")
    assert source == _source("province_inside")  # the same list: suggested = the area's provinces
    assert entry["suggested"] and entry["prefill"] is True
    base = {"s01c_lookup": {"rows_derived": [{"opt_tenant": "flc",
                                              "opt_tpl_province_inside": "ProvinceInside"}]}}
    monkeypatch.setattr(ao, "_board", lambda store, run, definition, edits=None: {**base, **dict(edits or {})})
    seen: list[dict] = []

    async def load(raw, bound):
        seen.append(bound)
        return [Choice("00806", "Đà Nẵng (00806)")]

    pairs, _ = asyncio.run(ao._suggested(None, {**entry, "suggested_from": source}, {}, {},
                                         {"area": "00805"}, query="", load=load))
    assert seen == [{"TenantName": "flc", "TemplateCode": "ProvinceInside", "area": "00805"}]
    assert [c.value for c in pairs] == ["00806"]


def test_the_contract_declares_the_three_tools_as_reads_with_their_filter_required():
    tools = {t["name"]: t for t in json.loads(CONTRACT.read_text(encoding="utf-8"))["tools"]}
    for name, (arg, fields) in CONTRACTS.items():
        t = tools[name]
        assert (t["effects"], t["delegation_level"]) == ("read", "L0"), name
        assert set(t["input_schema"]["required"]) == {"TenantName", "TemplateCode", arg}, name
        assert set(t["output_schema"]["properties"]["items"]["items"]["properties"]) == fields, name
    validate_schema({"items": INSIDE}, tools["findDsmsMasterDataByArea"]["output_schema"], what="Kết quả")
    validate_schema({"items": REGION}, tools["findDsmsMasterDataByCode"]["output_schema"], what="Kết quả")


def test_the_pack_installs_the_tools_and_bumps_sr_05_1():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "dsms-master-data")
    assert set(CONTRACTS) <= set(server["allow_tools"])
    assert _workflow()["version"] == "1.11.0"  # 1.11.0: #3036


def test_the_other_lists_of_the_card_are_unchanged():
    entries = _entries()
    assert entries["region"][OPTIONS_FROM_KEY]["tool"] == "getDsmsMasterData"
    assert entries["district"][OPTIONS_FROM_KEY]["tool"] == "findDsmsMasterDataByProvince"
    assert entries["ward"][OPTIONS_FROM_KEY]["tool"] == "findDsmsMasterDataByDistrict"
    assert entries["regulated_ward"][OPTIONS_FROM_KEY]["tool"] == "findDsmsMasterDataByRegulatedProvince"
    for name in ("province", "district", "ward"):  # #2799: old address suggested from the new ward
        assert entries[name]["suggested_from"]["tool"] == "findDsmsMasterDataByRegulatedWard", name
