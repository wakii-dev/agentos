"""#2504 — SR-05.1 1.4.0 reads the KSNH table of the ticket (spec ams-sr-05-1-go-live bản 3, AD-15).

Real SR-05.1 tickets (Epic TADS-5960: TADS-67628, TADS-66948, TADS-67020, TADS-7540) carry ONE fixed
KSNH table — no reference shop. The table SHAPE below is theirs; every person / shop value is
synthetic. Offline, no DB: the REAL s01c_lookup / s01f_shop_value derivations of the shipped pack
through the real column_derive op, and the real approval-step definition.
"""
from __future__ import annotations

import pytest

from services.tests.test_dsms_aegis_w6_guards import _VALUE, _lookup, _shop_value, _workflow

HEAD = ("|Pháp nhân công ty|ASM|Khu Vực|Mã shop|Tên Long Châu|Tên viết tắt|Địa chỉ|Địa chỉ viết tắt|"
        "Kho tổng quản lý|Kho tổng chia tồn|TK TM FPT|Tên TK FPT|Vùng BH|Loại shop|")


def _row(code: str = "89903", area: str = "Mock A - KV1", kind: str = "") -> str:
    return (f"| HCM|Nguyễn Văn Mẫu|{area}|{code}|LC MOCK 1 Đường Mẫu, P. Mẫu|LC{code[1:]}-MOCK-1DM,M|"
            f"1 Đường Mẫu, P. Mẫu, Tỉnh Mẫu|1 Đường Mẫu, Tỉnh Mẫu|80001|80001|1111001{code}|"
            f"Tiền Việt Nam_LC{code[1:]}-MOCK-1DM,M|II|{kind}|")


def _ticket(*rows: str) -> str:
    """The description as Jira returns it (CRLF, a greeting, a blank line, then the table)."""
    return ("Dear anh chị,\r\nNhờ team Hệ thống update địa chỉ thông tin shop và tạo trên inside kéo data "
            "MRP.. theo thông tin bên dưới giúp em ạ.\r\nEm cảm ơn!\r\n\r\n \r\n" + HEAD + "\r\n"
            + "\r\n".join(rows))


#: the DSMS reference lists as the mock serves them (tools/mcp_mock/fixtures/dsms-master-data.json)
AREAS = [{"code": "01901", "name": "Mock A - KV1", "region": {"code": "00901", "name": "Miền Mock A"}},
         {"code": "01902", "name": "Mock B - KV1", "region": {"code": "00902", "name": "Miền Mock B"}}]
TYPES = [{"code": "LC", "name": "Long Châu"}, {"code": "LIFESTYLE", "name": "LifeStyle"},
         {"code": "LAB", "name": "Xét Nghiệm"}]


def _value(description: str, shop_code: str = "89903", **row) -> dict:
    ksnh = _lookup(shop_code=shop_code, description=description)
    return _shop_value(shop_code=shop_code, ksnh=ksnh["ksnh"], ksnh_rows=ksnh["ksnh_rows"],
                       areas=AREAS, types=TYPES, **row)


# ----------------------------------------------------------------------------- s01c: the table
def test_the_table_is_read_by_column_name():
    got = _lookup(description=_ticket(_row(kind="LifeStyle")))
    assert got["ksnh_rows"] == 1
    assert got["ksnh"] == {
        "code": "89903", "name": "LC MOCK 1 Đường Mẫu, P. Mẫu", "shortName": "LC9903-MOCK-1DM,M",
        # 1.9.2 (AMS 2026-12-03): the ticket gives the 2-level address ⇒ regulated*; the 3-level one AMS types
        "regulatedAddress": "1 Đường Mẫu, P. Mẫu, Tỉnh Mẫu", "regulatedShortAddress": "1 Đường Mẫu, Tỉnh Mẫu",
        "wareHouseHO": "80001", "wareHouseHOMRP": "80001", "regionInsurance": "II",
        "legalName": "HCM", "areaName": "Mock A - KV1", "typeName": "LifeStyle",  # #2566: a name
        # #2672 (aegis#489): the cash account columns are read; s01f checks them against the rule
        "cashAccount": "111100189903", "cashAccountName": "Tiền Việt Nam_LC9903-MOCK-1DM,M"}


def test_an_empty_cell_keeps_the_columns_in_place():
    """A blank «Loại shop» (the usual pharmacy ticket) must not shift the cells after it."""
    got = _lookup(description=_ticket(_row(kind="")))
    assert "typeName" not in got["ksnh"] and got["ksnh"]["regionInsurance"] == "II"


def test_header_case_and_line_breaks_do_not_matter():
    text = _ticket(_row()).replace("Mã shop", "Mã Shop").replace("\r\n", "\n")
    assert _lookup(description=text)["ksnh"]["code"] == "89903"


@pytest.mark.parametrize("description", [None, "", "KSNH gửi thông tin shop mới (dữ liệu mẫu).",
                                         "Mã shop: 89903, tên LC Mẫu"])
def test_no_table_means_no_ksnh_values(description):
    got = _lookup(description=description)
    assert got["ksnh"] == {} and got["ksnh_rows"] == 0


def test_a_cell_with_a_bar_never_shifts_the_columns():
    """Review P2-1: «LC | MOCK» in one cell makes the row wider than the header — the row is not
    read at all (nothing is taken) instead of every later field landing one column off."""
    bad = _row().replace("LC MOCK 1 Đường Mẫu, P. Mẫu", "LC | MOCK 1 Đường Mẫu")
    got = _lookup(description=_ticket(bad))
    assert got["ksnh"] == {} and got["ksnh_rows"] == 0
    # a header without its closing bar still reads a row that has one
    text = _ticket(_row()).replace("|Loại shop|", "|Loại shop")
    assert _lookup(description=text)["ksnh"]["regionInsurance"] == "II"


def test_two_shops_are_counted():
    got = _lookup(description=_ticket(_row("58279"), _row("58280")), shop_code="58279")
    assert got["ksnh_rows"] == 2 and got["ksnh"]["code"] == "58279"


def test_the_reference_lists_are_read_as_the_monitor_in_order():
    got = _lookup(description=_ticket(_row()))
    assert [i["template"] for i in got["master_lookup"]] == ["Area", "ShopType", "LegalEntity"]  # + #2566
    assert {i["monitorEmail"] for i in got["master_lookup"]} == {"m@example.com"}
    assert _lookup(monitor_email="")["master_lookup"] == []  # no Monitor ⇒ nothing read


# ----------------------------------------------------------------------------- s01g: the value
def test_the_ticket_values_land_in_the_value_and_names_become_codes():
    got = _value(_ticket(_row(kind="LifeStyle")))
    v = got["value"]
    assert got["source"] == "ksnh"
    assert (v["name"], v["shortName"], v["wareHouseHO"], v["wareHouseHOMRP"], v["regionInsurance"]) == (
        "LC MOCK 1 Đường Mẫu, P. Mẫu", "LC9903-MOCK-1DM,M", "80001", "80001", "2")  # #2597: Vùng BH II ⇒ DSMS code 2
    assert (v["area"], v["region"]) == ("01901", "00901")  # exact name ⇒ code + its region
    assert got["sug_shop_type"] == ["LIFESTYLE"] and v["shopType"] == []  # a suggestion, AMS picks
    assert "tra ra mã 01901" in got["source_text"] and "gợi ý mã LIFESTYLE" in got["source_text"]


def test_an_area_not_exactly_in_the_list_is_left_for_the_ams_never_the_reference_s():
    """KV numbers repeat across regions (KV22: TADS-67628 Miền Tây Nam Bộ, TADS-66948 Miền Trung)."""
    got = _value(_ticket(_row(area="Mock C - KV1")), shop_type="LC")
    assert "area" not in got["value"] and "region" not in got["value"]
    assert "area" in got["missing"] and "region" in got["missing"] and got["ready"] == 0
    assert "AMS chọn khu vực và vùng trên phiếu" in got["source_text"]
    # the AMS picks it on the card ⇒ written
    picked = _value(_ticket(_row(area="Mock C - KV1")), shop_type="LC", e_area="01902", e_region="00902")
    assert (picked["value"]["area"], picked["value"]["region"]) == ("01902", "00902")


def test_a_card_edit_beats_the_ticket_and_the_card_fills_the_gaps():
    """#2651 (1.8.0): no reference shop — what the KSNH table lacks, the AMS types on the card."""
    got = _value(_ticket(_row()), shop_type="LC", e_shortName="LC SUA", e_wareHouseHO="80002",
                 e_province="01", e_shopScope="1")
    v = got["value"]
    assert v["shortName"] == "LC SUA" and v["wareHouseHO"] == "80002"  # the card beats the ticket
    assert v["province"] == "01" and v["shopScope"] == "1"  # the gaps typed on the card
    assert v["name"] == "LC MOCK 1 Đường Mẫu, P. Mẫu"  # the ticket's own field
    assert "shop mẫu" not in got["source_text"]
    # the insurance region text is what the AMS sees (OQ-19); the legal entity NAME is never written as
    # the code (#2566: no LegalEntity match ⇒ missing)
    alone = _value(_ticket(_row()))
    assert alone["value"]["regionInsurance"] == "2"  # #2597: II ⇒ code 2
    assert "legalEntity" not in alone["value"] and "legalEntity" in alone["missing"]


def test_a_table_for_another_shop_is_ignored():
    got = _value(_ticket(_row("89904")), shop_code="89903")
    assert got["source"] != "ksnh" and "name" not in got["value"]


def test_a_ticket_with_two_shops_is_written_shop_by_shop():
    """Bản 7 (#2610): the table's rows are shops, each one is written (shop 1 here; the others are the
    next items of s01h). Only a table over the cap (200) is refused, whole."""
    got = _value(_ticket(_row("89903"), _row("89904")), shop_type="LC", e_district="d", e_ward="w",
                 e_regulatedWard="rw", e_address="a3", e_nameOnBill="NHATHUOCLONGCHAU",  # 1.9.2: AMS types the 3-level address
                 e_legalEntity="090901", e_province="01", e_regulatedProvince="911", e_provinceInside="01911", e_shopScope="1", e_status="true")
    assert got["ready"] == 1 and "multi" not in got["missing"]
    assert "AMS xử lý tay" not in got["source_text"]
    big = _shop_value(ksnh_rows=201)
    assert big["ready"] == 0 and "multi" in big["missing"]
    assert "nhiều hơn 200 shop mỗi lượt" in big["source_text"] or "nhiều hơn 200 shop" in big["ksnh_note"]


# ----------------------------------------------------------------------------- the card
def test_the_card_suggests_the_ticket_type_and_picks_area_region_from_dsms():
    wf = _workflow("wf_ams_sr_05_1")
    card = next(s for s in wf["definition"]["steps"] if s["id"] == "s02_approval")
    entries = {e["name"]: e for e in card["editable_inputs"]}
    assert entries["shop_type"]["suggested"] == "${s01f_shop_value.rows_derived.{i}.sug_shop_type}"
    assert entries["shop_type"]["required"] is True
    # #2534: each argument is ONE ${ref} (bound_arguments); the values are pinned in test_ams_2534
    # #3036: the area list is the areas OF the region on the card (test_ams_3036)
    for name, col, tool in (("area", "opt_tpl_area", "findDsmsMasterDataByRegion"),
                            ("region", "opt_tpl_region", "getDsmsMasterData")):
        src = entries[name]["x-agentos-options-from"]
        assert (src["server"], src["tool"], src["arguments"]["TemplateCode"], src["value"], src["label"]) == (
            "dsms-master-data", tool, "${s01c_lookup.rows_derived.0." + col + "}",
            "code", "name"), name
    assert "reference_shop_code" not in entries  # #2651: no reference shop on the card


def test_the_reference_lists_are_read_before_the_card_as_the_monitor():
    wf = _workflow("wf_ams_sr_05_1")
    assert wf["definition"]["mcp_server_strategies"]["dsms-master-data"] == "item_actor_sso"
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s01d_get_dsms_master_data")
    assert step["for_each"]["actor_from"] == "${item.monitorEmail}"
    assert step["params"] == {"tenant_name": "flc", "template_code": "${item.template}"}
    assert wf["version"] == "1.11.2"  # 1.10.0: #2924 issue_type_to; 1.5.4: #2566, 1.5.5: #2580, 1.5.6: #2585, 1.5.7: #2597, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
