"""#2672 — SR-05.1 1.9.0: Kho tổng Vaccine (``wareHouseHOVaccine``, sheet AMS bước 4.1, aegis#488).

The field is optional and only vaccine shops carry it: read from the KSNH column «Kho tổng Vaccine»,
turned into one of the two DSMS codes (pack table ``dsms_warehouse_ho_vaccine``: 57000 / 57002), one
picker per shop on the approval card, written by createDsmsShop / updateDsmsShop 1.1.0 only when
present, kept on an update, and shown in the read-back image when DSMS has one. A code outside the
list is a missing field (the shop is not written), never dropped in silence.
Offline, no DB: the REAL derivations of the shipped pack through the real column_derive op.
Fixtures are synthetic (shop codes 8999x / 5899x, made-up names and accounts).
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2597_sr051_field_args import _update_value
from services.tests.test_dsms_aegis_w6_guards import _VALUE, _lookup, _pack, _shop_value, _workflow

F = "wareHouseHOVaccine"
HEAD = ("|Pháp nhân công ty|ASM|Khu Vực|Mã shop|Tên Long Châu|Tên viết tắt|Địa chỉ|Địa chỉ viết tắt|"
        "Kho tổng quản lý|Kho tổng chia tồn|Kho tổng Vaccine|TK TM FPT|Tên TK FPT|Vùng BH|Loại shop|Ghi chú|")
ROW_VX = ("| HCM|ASM C|Mock A - KV1|58991|VX MOCK 25 Đường Mẫu|VX991-MOCK-25ĐM,M|25 Đường Mẫu, Tỉnh Mẫu|"
          "25 Đường Mẫu, Tỉnh Mẫu|80002|80002|57002|111100158991|Tiền Việt Nam_VX991-MOCK-25ĐM,M|II|Vaccine|Shop 2.0|")
ROW_LC = ("| HCM|ASM A|Mock A - KV1|89991|LC MOCK 12 Đường Mẫu|LC9991-MOCK-12ĐM,M|12 Đường Mẫu, Tỉnh Mẫu|"
          "12 Đường Mẫu, Tỉnh Mẫu|80001|80001| |111100189991|Tiền Việt Nam_LC9991-MOCK-12ĐM,M|I|LifeStyle|Shop 2.0|")


def _ticket(*rows: str) -> str:
    return ("Dear anh chị,\r\nNhờ team Hệ thống update địa chỉ thông tin shop và tạo trên inside kéo data MRP.. "
            "theo thông tin bên dưới giúp em ạ.\r\nEm cảm ơn!\r\n\r\n \r\n" + HEAD + "\r\n" + "\r\n".join(rows))


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def _derive(step_id: str, row: dict) -> dict:
    step = _steps()[step_id]
    return asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                             OpContext(expr=ExprEngine()))).iloc[0].to_dict()


def test_version_table_card_and_write_arguments():
    pack = _pack()
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.2"
    table = next(t for t in pack["tables"] if t["name"] == "dsms_warehouse_ho_vaccine")
    assert [(r["code"], r["name"]) for r in table["rows"]] == [
        ("57000", "Kho tổng Vaccine Miền Nam"), ("57002", "Kho tổng Vaccine Hà Nội")]
    steps = _steps()
    card = {e["name"]: e for e in steps["s02_approval"]["editable_inputs"] if isinstance(e, dict)}
    entry = card["warehouse_ho_vaccine"]
    assert entry["suggested"] == "${s01f_shop_value.rows_derived.{i}.sug_warehouse_ho_vaccine}"
    assert entry["repeat"] == card["warehouse_ho_mrp"]["repeat"] and "required" not in entry
    names = [e["name"] for e in steps["s02_approval"]["editable_inputs"] if isinstance(e, dict)]
    assert names.index("warehouse_ho_vaccine") == names.index("warehouse_ho_mrp") + 1
    inp = next(i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"] if i["name"] == "warehouse_ho_vaccine")
    assert (inp["required"], inp["type"], inp["label"]) == (False, "string", "Thuộc kho tổng Vaccine (wareHouseHOVaccine)")
    for sid in ("s05_create_dsms_shop", "s04e_update_dsms_shop"):
        assert steps[sid]["params"][F] == "${item.value.wareHouseHOVaccine?}"  # optional ⇒ dropped when empty
    pins = {s["skill_ref"]["skill_id"]: s["skill_ref"]["version"] for s in steps.values() if "skill_ref" in s}
    assert pins["mcp_dsms_shop_read_get_dsms_shop"] == "1.1.0"  # the read-back returns the field
    why = steps["s02_approval"]["payload"]["why"]
    assert "kho tổng vaccine" not in why.casefold() and "TK TM FPT" in why


def test_a_vaccine_row_carries_its_code_and_a_pharmacy_row_has_none():
    got = _lookup(shop_code="58991", description=_ticket(ROW_VX, ROW_LC))
    assert got["ksnh"][F] == "57002"
    assert [k.get(F) for k in got["ksnh_list"]] == ["57002", None]  # the blank cell of 89991 is no value
    vx = _shop_value(shop_code="58991", ksnh=got["ksnh_list"][0], ksnh_rows=2)
    assert vx["value"][F] == "57002" and vx["sug_warehouse_ho_vaccine"] == ["57002"]
    assert "Thuộc kho tổng Vaccine (wareHouseHOVaccine): 57002" in vx["card_text"] and F not in vx["missing"]
    lc = _shop_value(shop_code="89991", ksnh=got["ksnh_list"][1], ksnh_rows=2)
    assert F not in lc["value"] and lc["sug_warehouse_ho_vaccine"] == [] and "wareHouseHOVaccine" not in lc["card_text"]


def test_the_card_value_wins_and_is_trimmed():
    got = _shop_value(given=dict(_VALUE), e_wareHouseHOVaccine=" 57000 ")
    assert got["value"][F] == "57000" and got["ready"] == 1
    assert F not in _shop_value(given=dict(_VALUE))["value"]  # nothing given ⇒ nothing sent


@pytest.mark.parametrize("bad", ["57001", "Kho tổng Vaccine Hà Nội", "80002"])
def test_a_code_outside_the_list_is_missing_not_dropped(bad):
    got = _shop_value(given=dict(_VALUE), e_wareHouseHOVaccine=bad)
    assert got["ready"] == 0 and F in got["missing"] and F not in got["value"]
    assert "Thuộc kho tổng Vaccine (wareHouseHOVaccine) (giá trị không có trong danh mục DSMS)" in got["missing_text"]


def test_an_update_keeps_the_vaccine_warehouse_the_shop_already_has():
    current = {"code": "58991", "name": "Tên cũ", F: "57000"}
    assert _update_value(current, {"code": "58991", "name": "Tên mới"}) == {
        "code": "58991", "name": "Tên mới", F: "57000"}
    assert _update_value(current, {"code": "58991", F: "57002"})[F] == "57002"


def test_the_read_back_image_shows_it_only_when_dsms_has_one():
    rec = {"written": 1, "shop_code": "58991", "connector_code": "VX991", "shop_text": "Đã tạo shop",
           "wh_text": "Đã tạo kho", "wh_new_id": "w1", "wh_new_code": "58991", "wh_new_name": "VX991"}

    def rows(rb: dict) -> list:
        # #2834: the name lists of the evidence (none read here ⇒ every row prints its code)
        names = dict.fromkeys(("wards", "rwards", "areas", "types", "legals", "t_bill", "t_scope", "t_rins",
                               "t_ho", "t_hov"))
        return _derive("s07b_evidence_rows", {"recs": [rec], "rbs": [rb], **names})["evidence_all"]

    with_vx = rows({"code": "58991", "wareHouseHOMRP": "80002", F: "57002"})
    items = [r["item"] for r in with_vx]
    assert items[items.index("Kho tổng MRP") + 1] == "Kho tổng Vaccine"
    assert next(r["value"] for r in with_vx if r["item"] == "Kho tổng Vaccine") == "57002"
    assert "Kho tổng Vaccine" not in [r["item"] for r in rows({"code": "89991", "wareHouseHOMRP": "80001", F: None})]


def test_the_mock_contract_takes_the_field_and_the_definitions_send_it():
    from tools.mcp_mock import load_fixture

    tools = {t["name"]: t for t in load_fixture("dsms-shop-write")["tools"]}
    for name in ("createDsmsShop", "updateDsmsShop"):
        schema = tools[name]["input_schema"]
        assert F in schema["properties"] and F not in schema["required"]
    read = {t["name"]: t for t in load_fixture("dsms-shop-read")["tools"]}["getDsmsShop"]["output_schema"]
    assert F in read["properties"]
    lib = json.dumps([s for s in json.loads((_pack_path()).read_text("utf-8"))["skills"] if s["version"] == "1.1.0"])
    assert lib.count('"wareHouseHOVaccine": "${wareHouseHOVaccine}"') == 2  # create + update arguments


def _pack_path():
    from pathlib import Path

    return Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs/library-dsms.json"
