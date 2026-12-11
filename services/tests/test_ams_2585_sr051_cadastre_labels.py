"""#2585 — SR-05.1 1.5.6: a cadastre list never fails on a repeated name.

A card label must name ONE code (``mcp_options.pick`` fails loud otherwise). DSMS CI repeats
cadastre names (read 2026-11-30): two "Huyện Vĩnh Thạnh" (127 Cần Thơ, 24 Bình Định), two
"Huyện Hòa Bình" inside province 6 (1004, 54), ProvinceInside 762 distinct codes with 78
repeated names (one record per area). The cadastre lists therefore label "name (code)"
(``label_fields``); the code is unique, so the list loads. Rows below are synthetic except
the public administrative names.
"""
from __future__ import annotations

import pytest

from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY, OptionsSourceError, parse_source, pick
from services.tests.test_ams_2534_sr051_card_lists import _workflow

CADASTRE = ("province", "district", "ward", "regulated_province", "regulated_ward", "province_inside")
PLAIN = ("shop_type", "legal_entity", "area", "region")
DUPLICATED = {"items": [{"code": "1004", "name": "Huyện Hòa Bình"}, {"code": "54", "name": "Huyện Hòa Bình"},
                        {"code": "127", "name": "Huyện Vĩnh Thạnh"}]}


def _sources() -> dict[str, dict]:
    card = next(s for s in _workflow()["definition"]["steps"] if s["id"] == "s02_approval")
    return {e["name"]: e[OPTIONS_FROM_KEY] for e in card["editable_inputs"] if OPTIONS_FROM_KEY in e}


#: #3036: province / regulated_province read the lists of ONE Region row (Region?code=)
NESTED = {"province": {"items": [{"code": "00570", "province": DUPLICATED["items"]}]},
          "regulated_province": {"items": [{"code": "00570", "regulatedProvince": DUPLICATED["items"]}]}}


@pytest.mark.parametrize("name", CADASTRE)
def test_a_cadastre_list_with_repeated_names_loads_as_name_and_code(name):
    source = parse_source(_sources()[name], default_server=None)
    pairs = pick(NESTED.get(name, DUPLICATED), source)
    assert [(p.value, p.label) for p in pairs] == [
        ("1004", "Huyện Hòa Bình (1004)"), ("54", "Huyện Hòa Bình (54)"), ("127", "Huyện Vĩnh Thạnh (127)")]


def test_the_plain_lists_keep_the_name_and_a_repeated_name_still_fails_loud_there():
    sources = _sources()
    for name in PLAIN:
        assert "label_fields" not in sources[name], name
    with pytest.raises(OptionsSourceError, match="bị trùng"):
        pick(DUPLICATED, parse_source(sources["area"], default_server=None))


def test_sr_05_1_is_bumped():
    assert _workflow()["version"] == "1.11.0"  # 1.10.0: #2924 issue_type_to; 1.5.7: #2597, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
