"""#2641 (spec ams-sr-17-1-go-live R-7) — SR-17.1 checks the new area against the DSMS Area (KV), not only the Region.

E2E on CI 01/12 (#2606): real tickets name the new area as a DSMS **Area** («Miền Bắc 2 - KV2», «Hồ Chí Minh 2 - KV8»),
while 1.5.x matched it against the 8 **Regions** only ⇒ every real ticket ended ``region_not_found``. Data only:

* ``s00b_lookup.master_lookup`` = two reads {Region, Area} (Monitor SSO) when the run is ready; ``s01c`` reads both;
* ``s01d``: a name that matches an Area (accents, case and spaces ignored) ⇒ is the shop's province (its name in the
  Region master, by the shop's province code) in the Area's ``provinceInside`` (Default 10000 dropped)?
  ⇒ ``area_contains_province`` / ``area_mismatch``; otherwise the 1.5.x Region check, unchanged;
* W1-01 ``s03r_required.provided.new_region`` = the new area W1-01 extracted (Jira table tickets were asked again).

Fixture values are synthetic (codes invented; area / region names have the DSMS shape). Offline, no DB. Red when
reverted: each test.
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
    {"code": "R01", "name": "Miền Bắc 2", "province": [{"code": "43", "name": "Tỉnh Ninh Bình"}, {"code": "57", "name": "Tỉnh Thanh Hóa"}],
     "regulatedProvince": [{"code": "37", "name": "Tỉnh Ninh Bình"}]},
    {"code": "R02", "name": "Hà Nội", "province": [{"code": "26", "name": "Hà Nội"}, {"code": "7", "name": "Tỉnh Bắc Ninh"}],
     "regulatedProvince": [{"code": "24", "name": "Tỉnh Bắc Ninh"}]},
    {"code": "R03", "name": "Miền Đông", "province": [{"code": "8", "name": "Tỉnh Bà Rịa - Vũng Tàu"}], "regulatedProvince": []},
]
DEFAULT = {"code": "10000", "name": "Default"}
AREAS = [
    {"code": "A02", "name": "Miền Bắc 2 - KV2", "region": {"code": "R01", "name": "Miền Bắc 2"},
     "provinceInside": [DEFAULT, {"code": "P1", "name": "Thanh Hóa"}, {"code": "P2", "name": "Ninh Bình"}]},
    {"code": "A16", "name": "Miền Bắc 2 - KV16", "region": {"code": "R01", "name": "Miền Bắc 2"},
     "provinceInside": [DEFAULT, {"code": "P3", "name": "Thanh Hóa"}, {"code": "P4", "name": "Nghệ An"}]},
    {"code": "A20", "name": "Miền Đông - KV 20", "region": {"code": "R03", "name": "Miền Đông"},
     "provinceInside": [DEFAULT, {"code": "P5", "name": "Bà Rịa-Vũng Tàu"}]},
    {"code": "A21", "name": "Miền Đông - KV21", "region": {"code": "R03", "name": "Miền Đông"}, "provinceInside": [DEFAULT]},
]


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(WF)["definition"]["steps"]}


def _check(new_region: str, province: str = "43", *, areas=AREAS) -> dict:
    """``s01d_region_check`` on one shop found on DSMS (the real derive_column op)."""
    row = {"shop_code": "99001", "new_region": new_region, "find_total": 1, "find_code": "99001", "shop_name": "LC mẫu",
           "shop_province": province, "shop_reg_province": "", "regions": REGIONS, "areas": areas, "has_monitor": 1,
           "missing_text": ""}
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


def test_a_real_shaped_area_name_is_matched_ignoring_accents_case_and_spaces():
    for name in ("Miền Bắc 2 - KV2", "mien bac 2 - kv2", "MIỀN BẮC 2 - KV 2", "A02"):
        got = _check(name)
        assert (got["area_name"], got["verdict"]) == ("Miền Bắc 2 - KV2", "area_contains_province"), name
    assert _check("Miền Đông - KV20", province="8")["area_name"] == "Miền Đông - KV 20"  # DSMS writes «KV 20»
    assert _check("Miền Bắc 2 - KV")["area_found"] == 0  # a prefix is not an area


def test_the_area_has_the_shop_province_in_its_internal_provinces():
    got = _check("Miền Bắc 2 - KV2")
    assert (got["shop_province_name"], int(got["match_area"])) == ("Tỉnh Ninh Bình", 1)
    assert got["reply"] == ("Khu vực “Miền Bắc 2 - KV2” (vùng Miền Bắc 2) ĐÃ CÓ tỉnh Ninh Bình của shop 99001 (LC mẫu) "
                            "trong danh sách tỉnh nội bộ. Tỉnh nội bộ của khu vực: Thanh Hóa, Ninh Bình.")
    # «Tỉnh Bà Rịa - Vũng Tàu» (Region master) == «Bà Rịa-Vũng Tàu» (provinceInside)
    kv20 = _check("Miền Đông - KV 20", province="8")
    assert kv20["verdict"] == "area_contains_province" and kv20["shop_province_label"] == "Bà Rịa - Vũng Tàu"
    assert " ĐÃ CÓ tỉnh Bà Rịa - Vũng Tàu của shop " in kv20["reply"]


def test_an_area_without_the_shop_province_is_a_mismatch_and_names_its_provinces():
    got = _check("Miền Bắc 2 - KV16")
    assert got["verdict"] == "area_mismatch" and " CHƯA CÓ tỉnh Ninh Bình " in got["reply"]
    assert "Tỉnh Tỉnh" not in got["reply"] and "tỉnh Tỉnh" not in got["reply"]  # review MR !966: no doubled prefix
    assert got["reply"].endswith("Tỉnh nội bộ của khu vực: Thanh Hóa, Nghệ An.")
    empty = _check("Miền Đông - KV21", province="8")  # only Default ⇒ no internal province at all
    assert empty["verdict"] == "area_mismatch" and empty["reply"].endswith("Tỉnh nội bộ của khu vực: chưa có tỉnh nào.")
    assert "AMS" not in got["reply"] + empty["reply"]  # AD-11: facts only


def test_a_shop_province_the_region_master_does_not_name_is_unknown_not_a_mismatch():
    for province in ("999", ""):
        got = _check("Miền Bắc 2 - KV2", province=province)
        assert got["verdict"] == "province_unknown", province
        assert "chưa xác định được tỉnh trên DSMS" in got["reply"] and "“Miền Bắc 2 - KV2”" in got["reply"]


def test_a_region_name_keeps_the_1_5_region_check():
    got = _check("Hà Nội", province="7")
    assert (got["area_found"], got["verdict"]) == (0, "region_contains_province")
    assert _check("Miền Bắc 2", province="7")["verdict"] == "region_mismatch"
    assert _check("Hà Nội", province="7", areas=[])["verdict"] == "region_contains_province"  # Area list unread ⇒ same


def test_a_name_that_is_neither_an_area_nor_a_region_is_not_found():
    got = _check("Miền Tây - KV35")  # DSMS names it «Miền Tây Nam Bộ - KV35» (TADS-67416): no guessing
    assert got["verdict"] == "region_not_found"
    assert "DSMS không có khu vực (KV) hay vùng miền nào có tên hoặc mã “Miền Tây - KV35”." in got["reply"]


def test_w1_01_counts_the_extracted_new_area_of_a_jira_table_ticket(lib):
    table = ("Cập nhật ASM cho shop 99001-LC mẫu\n"  # a real one-shop ticket names the shop in its title (TADS-66304)
             "|Mã cửa hàng|Tên cửa hàng|Khu vực|Tỉnh thành|ASM mới|Khu vực mới|\n"
             "|99001|LC mẫu|Miền Bắc 2 - KV16|Ninh Bình|00001 - Nhân viên mẫu|Miền Bắc 2 - KV2|")
    asked = _run(lib, "SR-17.1", text=table)["s03r_required"]["rows_derived"][0]
    assert asked["missing_text"] == "Khu vực mới"  # the table cell has no «khu vực mới:» label for the pattern
    got = _run(lib, "SR-17.1", text=table, extracted={"new_region": "Miền Bắc 2 - KV2"})["s03r_required"]["rows_derived"][0]
    assert int(got["complete"]) == 1, got["missing_text"]


def test_versions():
    assert _workflow(WF)["version"] == "1.6.1"
