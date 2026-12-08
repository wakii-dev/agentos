"""#2641 (spec ams-sr-17-1-go-live R-7) — SR-17.1 checks the new area against the DSMS Area (KV), not only the Region.

E2E on CI 01/12 (#2606): real tickets name the new area as a DSMS **Area** («Miền Bắc 2 - KV2», «Hồ Chí Minh 2 - KV8»),
while 1.5.x matched it against the 8 **Regions** only ⇒ every real ticket ended ``region_not_found``. Data only:

* ``s00b_lookup.master_lookup`` = two reads {Region, Area} (Monitor SSO) when the run is ready; ``s01c`` reads both;
* ``s01d``: a name that matches an Area (accents, case and spaces ignored, or its code) ⇒ is the shop's **Tỉnh/thành phân
  cấp** (``provinceInside``; name by code over every Area) among the Area's ``provinceInside`` (Default 10000 dropped)?
  ⇒ ``area_contains_province`` / ``area_mismatch``; otherwise the 1.5.x Region check, unchanged;
* 1.6.2: the shop's «tỉnh thành» is its Tỉnh/thành phân cấp, NOT its cadastral province — AMS screenshots after handling
  TADS-64076 (shop in Hòa Bình, phân cấp Phú Thọ, ticket column «Tỉnh thành» = Phú Thọ) and TADS-63255 (shop in Bình
  Dương, phân cấp Hồ Chí Minh in «Hồ Chí Minh 2 - KV8»);
* W1-01 ``s03r_required.provided.new_region`` = the new area W1-01 extracted (Jira table tickets were asked again).

Fixture values are synthetic (codes invented; area / region / province names have the DSMS shape). Offline, no DB.
Red when reverted: each test.
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2333_required_data import _run, lib  # noqa: F401 (lib: the W1 skill fixture)
from services.tests.test_dsms_aegis_w6_guards import _workflow

WF = "wf_ams_sr_17_1"
REGIONS = [
    {"code": "R01", "name": "Miền Bắc 1", "province": [{"code": "22", "name": "Tỉnh Hòa Bình"}, {"code": "25", "name": "Tỉnh Phú Thọ"}]},
    {"code": "R02", "name": "Hà Nội", "province": [{"code": "26", "name": "Hà Nội"}, {"code": "7", "name": "Tỉnh Bắc Ninh"}]},
    {"code": "R03", "name": "Hồ Chí Minh 2", "province": [{"code": "2", "name": "Tỉnh Bình Dương"}, {"code": "79", "name": "Thành phố Hồ Chí Minh"}]},
]
DEFAULT = {"code": "10000", "name": "Default"}
AREAS = [
    {"code": "A15", "name": "Miền Bắc 1 - KV15", "region": {"code": "R01", "name": "Miền Bắc 1"},
     "provinceInside": [DEFAULT, {"code": "P01", "name": "Phú Thọ"}, {"code": "P02", "name": "Tuyên Quang"}]},
    {"code": "A20", "name": "Miền Bắc 1 - KV20", "region": {"code": "R01", "name": "Miền Bắc 1"},
     "provinceInside": [DEFAULT, {"code": "P03", "name": "Phú Thọ"}]},
    {"code": "A04", "name": "Hồ Chí Minh 2 - KV4", "region": {"code": "R03", "name": "Hồ Chí Minh 2"},
     "provinceInside": [DEFAULT, {"code": "P04", "name": "Hồ Chí Minh"}, {"code": "P05", "name": "Bình Dương"}]},
    {"code": "A08", "name": "Hồ Chí Minh 2 - KV8", "region": {"code": "R03", "name": "Hồ Chí Minh 2"},
     "provinceInside": [DEFAULT, {"code": "P06", "name": "Hồ Chí Minh"}, {"code": "P07", "name": "Bà Rịa-Vũng Tàu"}]},
    {"code": "A09", "name": "Hồ Chí Minh 2 - KV 9", "region": {"code": "R03", "name": "Hồ Chí Minh 2"},
     "provinceInside": [DEFAULT, {"code": "P08", "name": "Bà Rịa-Vũng Tàu"}]},
    {"code": "A21", "name": "Miền Bắc 1 - KV21", "region": {"code": "R01", "name": "Miền Bắc 1"}, "provinceInside": [DEFAULT]},
]
# TADS-64076 shape: cadastral province Hòa Bình (22), Tỉnh/thành phân cấp Phú Thọ (P01, of its current KV15)
HOA_BINH_SHOP = {"province": "22", "inside": "P01"}
# TADS-63255 shape: cadastral province Bình Dương (2), Tỉnh/thành phân cấp Hồ Chí Minh (P04, of its current KV4)
BINH_DUONG_SHOP = {"province": "2", "inside": "P04"}


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(WF)["definition"]["steps"]}


def _check(new_region: str, shop: dict | None = None, *, areas=AREAS) -> dict:
    """``s01d_region_check`` on one shop found on DSMS (the real derive_column op)."""
    shop = shop or HOA_BINH_SHOP
    row = {"shop_code": "99001", "new_region": new_region, "find_total": 1, "find_code": "99001", "shop_name": "LC mẫu",
           "shop_province": shop["province"], "shop_province_inside": shop["inside"], "shop_reg_province": "",
           "regions": REGIONS, "areas": areas, "has_monitor": 1, "missing_text": "",
           "region_typed": "", "region_ticket": new_region,  # the name as written on the ticket (1.7.0 inputs)
           "reporter_user": "nv.mau01"}  # #2812: the requester, greeted in the reply
    out = asyncio.run(derive_column.execute(_steps()["s01d_region_check"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_both_master_lists_are_read_with_the_monitor_sso_only_when_the_run_is_ready():
    steps = _steps()
    lookup = {d["as"]: d["expr"] for d in steps["s00b_lookup"]["params"]["derivations"]}
    assert "for t in ['Region', 'Area']" in lookup["master_lookup"] and lookup["master_lookup"].endswith("if col['ready'] == 1 else []")
    s01c = steps["s01c_get_dsms_master_data"]
    assert s01c["for_each"]["over"] == "${s00b_lookup.rows_derived.0.master_lookup}"
    assert (s01c["for_each"]["actor_from"], s01c["for_each"]["max_items"]) == ("${item.monitor_email}", 2)
    assert s01c["params"] == {"tenant_name": "flc", "template_code": "${item.template}"}
    row = steps["s01d_region_check"]["inputs"]["rows"][0]
    assert (row["regions"], row["areas"]) == ("${s01c_get_dsms_master_data.items.0.items?}",
                                             "${s01c_get_dsms_master_data.items.1.items?}")
    assert row["shop_province_inside"] == "${s01b_get_dsms_shop.items.0.provinceInside?}"


def test_a_real_shaped_area_name_is_matched_ignoring_accents_case_and_spaces():
    for name in ("Miền Bắc 1 - KV20", "mien bac 1 - kv20", "MIỀN BẮC 1 - KV 20", "A20"):
        got = _check(name)
        assert (got["area_name"], got["verdict"]) == ("Miền Bắc 1 - KV20", "area_contains_province"), name
    assert _check("Hồ Chí Minh 2 - KV9", BINH_DUONG_SHOP)["area_name"] == "Hồ Chí Minh 2 - KV 9"  # DSMS writes «KV 9»
    assert _check("Miền Bắc 1 - KV")["area_found"] == 0  # a prefix is not an area


def test_the_shops_province_is_its_tinh_thanh_phan_cap_not_its_cadastral_province():
    """TADS-64076: a shop in Hòa Bình whose Tỉnh/thành phân cấp is Phú Thọ moves to a KV that has Phú Thọ ⇒ ĐÃ CÓ
    (1.6.1 compared the cadastral Hòa Bình ⇒ wrongly CHƯA CÓ)."""
    got = _check("Miền Bắc 1 - KV20")
    assert (got["shop_inside_name"], got["shop_province_label"], int(got["match_area"])) == ("Phú Thọ", "Phú Thọ", 1)
    assert got["reply"] == ("Khu vực “Miền Bắc 1 - KV20” đã có tỉnh/thành Phú Thọ của shop 99001 "
                            "(LC mẫu). Tỉnh/thành phân cấp của khu vực “Miền Bắc 1 - KV20”: Phú Thọ.")
    assert got["reply_text"] == "Dear anh/chị [~nv.mau01],\n" + got["reply"]  # #2812: no «Kết quả: / Nguyên nhân:»
    assert "Hòa Bình" not in got["reply"]
    # TADS-63255: a shop in Bình Dương, phân cấp Hồ Chí Minh ⇒ «Hồ Chí Minh 2 - KV8» has Hồ Chí Minh ⇒ ĐÃ CÓ
    assert _check("Hồ Chí Minh 2 - KV8", BINH_DUONG_SHOP)["verdict"] == "area_contains_province"


def test_an_area_without_the_shops_tinh_phan_cap_is_a_mismatch_and_names_its_list():
    got = _check("Hồ Chí Minh 2 - KV 9", BINH_DUONG_SHOP)
    assert got["verdict"] == "area_mismatch" and " chưa có tỉnh/thành Hồ Chí Minh của shop " in got["reply"]
    assert got["reply"].endswith("Tỉnh/thành phân cấp của khu vực “Hồ Chí Minh 2 - KV 9”: Bà Rịa-Vũng Tàu.")
    empty = _check("Miền Bắc 1 - KV21")  # only Default ⇒ no internal province at all
    assert empty["verdict"] == "area_mismatch" and empty["reply"].endswith("Tỉnh/thành phân cấp của khu vực “Miền Bắc 1 - KV21”: chưa có tỉnh nào.")
    for reply in (got["reply"], empty["reply"]):
        assert "AMS" not in reply and "Tỉnh Tỉnh" not in reply and "tỉnh Tỉnh" not in reply  # AD-11; review MR !966


def test_a_shop_whose_tinh_phan_cap_is_unknown_is_province_unknown_not_a_mismatch():
    for inside in ("P99", "", "10000"):
        got = _check("Miền Bắc 1 - KV20", {"province": "22", "inside": inside})
        assert got["verdict"] == "province_unknown", inside
        assert "chưa có tỉnh/thành phân cấp trên DSMS" in got["reply"] and "“Miền Bắc 1 - KV20”" in got["reply"]


def test_a_region_name_keeps_the_1_5_region_check():
    got = _check("Hà Nội", {"province": "7", "inside": "P01"})
    assert (got["area_found"], got["verdict"]) == (0, "region_contains_province")
    assert _check("Miền Bắc 1", {"province": "7", "inside": "P01"})["verdict"] == "region_mismatch"
    assert _check("Hà Nội", {"province": "7", "inside": "P01"}, areas=[])["verdict"] == "region_contains_province"


def test_a_name_that_is_neither_an_area_nor_a_region_is_not_found():
    got = _check("Miền Tây - KV35")  # DSMS names it «Miền Tây Nam Bộ - KV35» (TADS-67416): no guessing
    assert got["verdict"] == "region_not_found"
    assert "Trên DSMS không có khu vực “Miền Tây - KV35”" in got["reply"]


def test_w1_01_counts_the_extracted_new_area_of_a_jira_table_ticket(lib):
    table = ("Cập nhật ASM cho shop 99001-LC mẫu\n"  # a real one-shop ticket names the shop in its title (TADS-66304)
             "|Mã cửa hàng|Tên cửa hàng|Khu vực|Tỉnh thành|ASM mới|Khu vực mới|\n"
             "|99001|LC mẫu|Miền Bắc 1 - KV15|Phú Thọ|00001 - Nhân viên mẫu|Miền Bắc 1 - KV20|")
    asked = _run(lib, "SR-17.1", text=table)["s03r_required"]["rows_derived"][0]
    assert asked["missing_text"] == "Khu vực mới"  # the table cell has no «khu vực mới:» label for the pattern
    got = _run(lib, "SR-17.1", text=table, extracted={"new_region": "Miền Bắc 1 - KV20"})["s03r_required"]["rows_derived"][0]
    assert int(got["complete"]) == 1, got["missing_text"]


def test_versions():
    assert _workflow(WF)["version"] == "1.8.0"
