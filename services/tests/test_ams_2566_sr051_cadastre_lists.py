"""#2566 — SR-05.1 1.5.4 (spec ams-sr-05-1-go-live bản 4, R-13, AD-20).

TADS-67772: the AMS had to look up province / district / ward codes on DSMS CI by hand, and the
codes copied from the reference shop (88992: province 7 = "Tỉnh Bắc Ninh", district 57 = "Thị xã
Quế Võ") went with a Cần Thơ area without the card ever showing a name. The card now offers the
DSMS lists, the ticket's legal entity NAME ("HCM") becomes the LegalEntity CODE, and the province
inside of the matched area is filled when there is exactly one. Offline, no DB: the REAL s01c /
s01g derivations of the shipped pack through the real column_derive op (as #2504), every
person / shop value synthetic.
"""
from __future__ import annotations

from services.tests.test_ams_2504_sr051_ksnh import AREAS, TYPES, _row, _ticket
from services.tests.test_dsms_aegis_w6_guards import _VALUE, _lookup, _shop_value, _workflow

LEGALS = [{"code": "090901", "name": "HCM"}, {"code": "090902", "name": "HN"}]
#: Area rows with their province-inside lists (as DSMS returns them: "Default" 10000 first)
ONE = {**AREAS[0], "provinceInside": [{"code": "10000", "name": "Default"},
                                      {"code": "01911", "name": "Tỉnh Mock 1"}]}
TWO = {**AREAS[0], "provinceInside": [{"code": "10000", "name": "Default"},
                                      {"code": "01911", "name": "Tỉnh Mock 1"},
                                      {"code": "01912", "name": "Tỉnh Mock 2"}]}
NONE = {**AREAS[0], "provinceInside": [{"code": "10000", "name": "Default"}]}


def _value(area_row: dict = ONE, legals=LEGALS, legal: str = "HCM", **row) -> dict:
    description = _ticket(_row()).replace("| HCM|", f"| {legal}|")
    ksnh = _lookup(shop_code="89903", description=description)
    return _shop_value(shop_code="89903", ksnh=ksnh["ksnh"], ksnh_rows=ksnh["ksnh_rows"],
                       areas=[area_row, AREAS[1]], types=TYPES, legals=legals, **row)


def test_the_ticket_legal_entity_name_becomes_the_dsms_code():
    got = _value()
    assert got["legal_code"] == "090901" and got["value"]["legalEntity"] == "090901"
    assert got["sug_legal_entity"] == ["090901"]
    assert "pháp nhân «HCM» tra ra mã 090901" in got["source_text"]
    # matched on the code too, folded (the ticket may already carry the code)
    assert _value(legal="090902")["value"]["legalEntity"] == "090902"


def test_a_legal_entity_not_exactly_in_the_list_is_never_written_as_text():
    for legals in ([], [{"code": "090901", "name": "HCM"}, {"code": "090903", "name": "hcm"}]):
        got = _value(legals=legals)
        assert "legalEntity" not in got["value"] and "legalEntity" in got["missing"]
        assert "AMS chọn pháp nhân trên phiếu" in got["source_text"]
    # the reference shop's code fills the gap; the AMS's pick on the card beats everything
    ref = {**_VALUE, "code": "89901"}
    assert _value(legals=[], ref_code="89901", ref=ref)["value"]["legalEntity"] == ref["legalEntity"]
    assert _value(e_legalEntity="090902")["value"]["legalEntity"] == "090902"


def test_province_inside_is_filled_only_from_one_area_province():
    """AD-20: the matched area's list without Default — exactly one ⇒ filled; else the AMS picks."""
    one = _value(ONE)
    assert one["value"]["provinceInside"] == "01911" and one["sug_province_inside"] == ["01911"]
    for area in (TWO, NONE):
        got = _value(area)
        assert "provinceInside" not in got["value"] and "provinceInside" in got["missing"], area
    # the card edit wins over the filled one
    assert _value(ONE, e_provinceInside="01912")["value"]["provinceInside"] == "01912"


def test_the_legal_entity_list_is_read_before_the_card_as_the_monitor():
    wf = _workflow("wf_ams_sr_05_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s01g_get_dsms_master_data")
    assert step["for_each"]["max_items"] == 3
    shop_value = next(s for s in wf["definition"]["steps"] if s["id"] == "s01h_shops_in")  # bản 7: the lists feed the shop list
    assert shop_value["inputs"]["rows"][0]["legals"] == "${s01g_get_dsms_master_data.items.2.items?}"
    got = _lookup(description=_ticket(_row()))
    assert [i["template"] for i in got["master_lookup"]] == ["Area", "ShopType", "LegalEntity"]
