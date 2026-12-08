"""#2799 — SR-05.1 1.9.5: the old address (3 levels) is suggested from the new ward (2 levels).

aegis#522 (!504): ``dsms-master-data.findDsmsMasterDataByRegulatedWard`` lists the MapWard
rows (old ward, with its old district and province as ``{code, name}``) of one new ward code.
On the approval card the old ward / district / province each re-read it from the
``regulated_ward`` the approver picked. Several old wards ⇒ several suggestions; the same
district or province on many rows ⇒ one suggestion.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.api import _approval_options as ao
from services.runtime.tools.mcp_options import (
    OptionsSourceError, bound_arguments, parse_source, pick)
from services.runtime.tools.mcp_arg_validate import validate_schema
from services.tests.test_ams_2534_sr051_card_lists import _board, _workflow

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "tools/mcp_mock/fixtures/dsms-master-data.json"
TOOL = "findDsmsMasterDataByRegulatedWard"
#: MapWard?regulatedWard=00130 read on DSMS CI 2026-12-08 (shape: two old wards, one district)
ROWS = [
    {"code": "00139", "name": "Phường Bồ Đề", "status": True,
     "district": {"code": "277", "name": "Quận Long Biên"}, "province": {"code": "26", "name": "Hà Nội"},
     "regulatedWard": [{"code": "00097", "name": "Phường Hồng Hà"}, {"code": "00130", "name": "Phường Bồ Đề"}],
     "regulatedProvince": {"code": "01", "name": "Hà Nội"}},
    {"code": "00130", "name": "Phường Gia Thụy", "status": True,
     "district": {"code": "277", "name": "Quận Long Biên"}, "province": {"code": "26", "name": "Hà Nội"},
     "regulatedWard": [{"code": "00130", "name": "Phường Bồ Đề"}],
     "regulatedProvince": {"code": "01", "name": "Hà Nội"}},
]


def _entries() -> dict[str, dict]:
    card = next(s for s in _workflow()["definition"]["steps"] if s["id"] == "s02_approval")
    return {e["name"]: e for e in card["editable_inputs"]}


def _source(name: str) -> dict:
    # shop 1 of the repeat: the `{s}` placeholder is empty there
    return json.loads(json.dumps(_entries()[name]["suggested_from"]).replace("{s}", ""))


def test_the_contract_declares_the_tool_and_regulated_ward_on_every_filter_tool():
    tools = {t["name"]: t for t in json.loads(CONTRACT.read_text(encoding="utf-8"))["tools"]}
    t = tools[TOOL]
    assert (t["effects"], t["delegation_level"]) == ("read", "L0")
    assert set(t["input_schema"]["required"]) == {"TenantName", "TemplateCode", "regulatedWard"}
    for name in ("findDsmsMasterDataByProvince", "findDsmsMasterDataByDistrict",
                 "findDsmsMasterDataByRegulatedProvince", TOOL):
        item = tools[name]["output_schema"]["properties"]["items"]["items"]["properties"]
        assert "regulatedWard" in item, name
    validate_schema({"items": ROWS}, t["output_schema"], what="Kết quả trả về")


def test_the_pack_installs_the_tool():
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
                       ).read_text(encoding="utf-8"))
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "dsms-master-data")
    assert TOOL in server["allow_tools"]


@pytest.mark.parametrize("name", ["ward", "district", "province"])
def test_each_old_address_field_suggests_from_the_regulated_ward_on_the_card(name):
    source = _source(name)
    assert (source["server"], source["tool"]) == ("dsms-master-data", TOOL)
    board = _board(_workflow())
    bound, missing = bound_arguments(source, board)  # nothing picked yet: nothing is called
    assert missing == ["regulated_ward"] and "regulatedWard" not in bound
    bound, missing = bound_arguments(source, {**board, "regulated_ward": "00130"})
    assert missing == [] and bound == {
        "TenantName": "flc", "TemplateCode": "Ward", "regulatedWard": "00130"}
    assert _entries()[name]["suggested"] and _entries()[name]["prefill"] is True  # static one stays


def test_the_full_list_of_each_field_still_follows_its_parent():
    entries = _entries()
    assert entries["district"]["x-agentos-options-from"]["tool"] == "findDsmsMasterDataByProvince"
    assert entries["ward"]["x-agentos-options-from"]["tool"] == "findDsmsMasterDataByDistrict"


def _choices(name: str, rows=ROWS):
    return pick({"items": rows}, parse_source(_source(name), default_server=None))


def test_one_suggestion_per_old_ward_and_one_per_shared_district_and_province():
    assert [(c.value, c.label) for c in _choices("ward")] == [
        ("00139", "Phường Bồ Đề (00139)"), ("00130", "Phường Gia Thụy (00130)")]
    assert [(c.value, c.label) for c in _choices("district")] == [("277", "Quận Long Biên (277)")]
    assert [(c.value, c.label) for c in _choices("province")] == [("26", "Hà Nội (26)")]


def test_two_districts_stay_two_suggestions_and_none_stays_none():
    other = {**ROWS[1], "code": "00200", "district": {"code": "278", "name": "Quận Hoàng Mai"}}
    assert [c.value for c in _choices("district", ROWS + [other])] == ["277", "278"]


def test_no_old_ward_gives_no_suggestion_not_an_error():
    assert pick({"items": []}, parse_source(_source("district"), default_server=None),
                allow_empty=True) == []


def test_a_row_without_the_district_fails_loud_never_an_empty_choice():
    broken = [{k: v for k, v in ROWS[0].items() if k != "district"}]
    with pytest.raises(OptionsSourceError):
        _choices("district", broken)


def test_without_distinct_a_repeated_value_is_still_refused():
    raw = {**_source("district")}
    raw.pop("distinct")
    with pytest.raises(OptionsSourceError):
        pick({"items": ROWS}, parse_source(raw, default_server=None))


def test_distinct_must_be_a_bool():
    with pytest.raises(OptionsSourceError):
        parse_source({**_source("district"), "distinct": "yes"}, default_server=None)


def test_a_suggestion_is_read_on_the_regulated_ward_now_on_the_card(monkeypatch):
    """The suggestion follows the ward as the card holds it (an edit re-computes it)."""
    from services.runtime.tools.mcp_options import Choice

    entry = _entries()["district"]
    base = {"s01c_lookup": {"rows_derived": [{"opt_tenant": "flc", "opt_tpl_ward": "Ward"}]}}
    monkeypatch.setattr(ao, "_board", lambda store, run, definition, edits=None: {**base, **dict(edits or {})})
    seen: list[dict] = []

    async def load(raw, bound):
        seen.append(bound)
        return [Choice("277", "Quận Long Biên (277)")]

    pairs, _ = asyncio.run(ao._suggested(
        None, {**entry, "suggested_from": _source("district")}, {}, {},
        {"regulated_ward": "00130"}, query="", load=load))
    assert seen == [{"TenantName": "flc", "TemplateCode": "Ward", "regulatedWard": "00130"}] \
        and [c.value for c in pairs] == ["277"]
