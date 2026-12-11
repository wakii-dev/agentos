"""#2597 (spec ams-sr-05-1-go-live R-14, AD-22..AD-24) — SR-05.1 1.5.7 writes DSMS per field.

Lần ghi thật đầu tiên (TADS-67869) bị DSMS trả HTTP 500 «Guid should contain 32 digits»: DSMS cần
khoá của ``value`` là id GUID của trường, tool aegis gửi tên trường. aegis !452 (aegis #470) đổi ba
tool ghi sang mỗi trường một tham số (tên = propertyName). Pinned here, offline on the REAL pack /
mock contract / derivations (red on the 1.5.6 pack of ``ci``):

  * the arguments of the three write steps are exactly the ``input_schema`` of the tool (no
    ``value``), required ones without ``?``, optional ones with ``?`` (left out of the call when empty);
  * Vùng BH is a DSMS code 1-4 (KSNH Roman numeral ⇒ code), Tên in bill and Kho tổng / Kho tổng MRP
    take only the values of the pack tables; anything else is MISSING (nothing written);
  * the update merge keeps only the 29 fields the tool can write.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_dsms_aegis_w6_guards import _VALUE, _pack, _shop_value, _workflow

WRITE_STEPS = {"s05_create_dsms_shop": "createDsmsShop", "s04e_update_dsms_shop": "updateDsmsShop",
               "s06c_create_dsms_warehouse": "createDsmsWarehouse"}
#: library input name of the update's two head parameters ↔ the tool argument
HEAD = {"shop_id": "id", "modify_description": "modifyDescription"}


def _steps() -> dict:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def _schema(tool: str) -> dict:
    from tools.mcp_mock import load_fixture

    return next(t for t in load_fixture("dsms-shop-write")["tools"] if t["name"] == tool)["input_schema"]


@pytest.mark.parametrize("sid,tool", list(WRITE_STEPS.items()))
def test_the_write_step_arguments_are_exactly_the_tool_arguments(sid, tool):
    params = _steps()[sid]["params"]
    schema = _schema(tool)
    assert "value" not in params
    assert {HEAD.get(k, k) for k in params} == set(schema["properties"])
    for name, ref in params.items():
        arg = HEAD.get(name, name)
        if arg in ("id", "modifyDescription") or sid == "s06c_create_dsms_warehouse":
            continue
        # a required argument is a plain ref (a missing one fails loud); an optional one is ``${…?}``
        assert ref.endswith("?}") is (arg not in schema["required"]), (sid, arg, ref)


def test_the_update_and_create_send_the_same_fields_from_their_own_value():
    steps = _steps()
    create, update = steps["s05_create_dsms_shop"]["params"], steps["s04e_update_dsms_shop"]["params"]
    # bản 7 (#2610): both run once per shop (for_each), each from its own `item.value`
    assert {k: v.replace("item.value.", "") for k, v in create.items()} == {
        k: v.replace("item.value.", "") for k, v in update.items() if k not in HEAD}


def test_the_warehouse_is_code_and_connector_only():
    assert _steps()["s06c_create_dsms_warehouse"]["params"] == {
        "code": "${item.code}", "name": "${item.connector}"}


def test_the_optional_fields_are_written_when_they_have_a_value():
    value_keys = set(_steps()["s05_create_dsms_shop"]["params"])
    # #2672 (aegis#492, #489): shopFeatures and the cash account are written too
    assert {"isSameHubAddress", "grandOpeningDate", "closingDate", "shopFeatures", "cashAccount",
            "cashAccountName"} <= value_keys
    assert _steps()["s05_create_dsms_shop"]["params"]["shopFeatures"] == "${item.value.shopFeatures?}"


@pytest.mark.parametrize("ksnh,code", [("I", "1"), ("II", "2"), (" iii ", "3"), ("IV", "4"), ("3", "3")])
def test_region_insurance_is_a_dsms_code(ksnh, code):
    got = _shop_value(given={**_VALUE, "regionInsurance": ksnh})
    assert got["value"]["regionInsurance"] == code and got["ready"] == 1


@pytest.mark.parametrize("bad", ["V", "5", "0", "Vùng 2", "II/III"])
def test_a_region_insurance_outside_the_list_is_missing(bad):
    got = _shop_value(given={**_VALUE, "regionInsurance": bad})
    assert got["ready"] == 0 and "regionInsurance" in got["missing"]
    assert "regionInsurance" not in got["value"] and "Vùng bảo hiểm (regionInsurance)" in got["missing_text"]


def test_a_ticket_value_is_turned_into_the_code_too():
    ksnh = {"code": "89903", "regionInsurance": "II", "wareHouseHO": "80002", "wareHouseHOMRP": "80001"}
    got = _shop_value(ksnh=ksnh, ksnh_rows=1)
    assert (got["value"]["regionInsurance"], got["value"]["wareHouseHO"],
            got["value"]["wareHouseHOMRP"]) == ("2", "80002", "80001")


@pytest.mark.parametrize("typed,code", [("NHATHUOCLONGCHAU", "NHATHUOCLONGCHAU"), (" nhathuochope ", "NHATHUOCHOPE")])
def test_name_on_bill_takes_the_code_of_one_dsms_row(typed, code):
    got = _shop_value(given={**_VALUE, "nameOnBill": "x"}, e_nameOnBill=typed)
    assert got["value"]["nameOnBill"] == code and got["ready"] == 1


@pytest.mark.parametrize("bad", ["NT Mock", "Nhà thuốc Long Châu", "LONGCHAU"])
def test_a_name_on_bill_outside_the_list_is_missing_never_sent_as_typed(bad):
    got = _shop_value(given={**_VALUE}, e_nameOnBill=bad)
    assert got["ready"] == 0 and "nameOnBill" in got["missing"] and "nameOnBill" not in got["value"]


def test_name_on_bill_has_no_default_the_ams_must_pick():
    """Owner 75981 (30/11, option b): no suggestion, not even for an 8xxxx shop."""
    ref = {**_VALUE, "code": "89901"}
    own = {"name": "Shop", "address": "a", "district": "d", "ward": "w", "regulatedWard": "rw",
           "regulatedAddress": "ra"}
    got = _shop_value(ref_code="89901", ref=ref, fields=own, shop_type="01")
    assert "nameOnBill" in got["missing"] and got["sug_name_on_bill"] == [] and got["ready"] == 0


@pytest.mark.parametrize("field,edit", [("wareHouseHO", "e_wareHouseHO"), ("wareHouseHOMRP", "e_wareHouseHOMRP")])
@pytest.mark.parametrize("ok", ["80001", " 80002 "])
def test_warehouse_ho_takes_80001_or_80002(field, edit, ok):
    got = _shop_value(given=dict(_VALUE), **{edit: ok})
    assert got["value"][field] == ok.strip() and got["ready"] == 1


@pytest.mark.parametrize("field,edit", [("wareHouseHO", "e_wareHouseHO"), ("wareHouseHOMRP", "e_wareHouseHOMRP")])
@pytest.mark.parametrize("bad", ["80003", "HCM", "8000"])
def test_a_warehouse_ho_outside_the_list_is_missing(field, edit, bad):
    got = _shop_value(given=dict(_VALUE), **{edit: bad})
    assert got["ready"] == 0 and field in got["missing"] and field not in got["value"]


def test_the_card_lists_come_from_the_pack_tables_and_the_checks_read_the_same_tables():
    pack = _pack()
    tables = {t["name"]: t for t in pack["tables"]}
    assert {n: [r["code"] for r in t["rows"]] for n, t in tables.items()} == {
        "dsms_region_insurance": ["1", "2", "3", "4"],
        "dsms_name_on_bill": ["NHATHUOCLONGCHAU", "NHATHUOCHOPE"],
        "dsms_warehouse_ho": ["80001", "80002"],
        "dsms_shop_scope": ["1", "0"], "dsms_shop_status": ["true", "false"],  # #2648
        "dsms_warehouse_ho_vaccine": ["57000", "57002"],  # #2672
        "dsms_shop_features": ["VAC2", "DTLD", "CSDD", "TTXN"]}  # #2672 (aegis#492)
    assert [r["ksnh"] for r in tables["dsms_region_insurance"]["rows"]] == ["I", "II", "III", "IV"]
    steps = _steps()
    entries = {e["name"]: e["x-agentos-options-from"] for e in steps["s02_approval"]["editable_inputs"]
               if isinstance(e, dict) and "table" in e.get("x-agentos-options-from", {})}
    assert entries == {
        "region_insurance": {"table": "dsms_region_insurance", "value": "code", "label": "name"},
        "name_on_bill": {"table": "dsms_name_on_bill", "value": "code", "label": "name"},
        "warehouse_ho": {"table": "dsms_warehouse_ho", "value": "code", "label": "name"},
        "warehouse_ho_mrp": {"table": "dsms_warehouse_ho", "value": "code", "label": "name"},
        "shop_scope": {"table": "dsms_shop_scope", "value": "code", "label": "name"},  # #2648
        "shop_status": {"table": "dsms_shop_status", "value": "code", "label": "name"},
        "warehouse_ho_vaccine": {"table": "dsms_warehouse_ho_vaccine", "value": "code", "label": "name"},  # #2672
        "shop_features": {"table": "dsms_shop_features", "value": "code", "label": "name"}}
    row = steps["s01e_shops_in"]["inputs"]["rows"][0]  # bản 7: the tables are bound where the list is built
    assert {row[k] for k in ("t_rins", "t_bill", "t_ho", "t_hov")} == {
        "${table.dsms_region_insurance}", "${table.dsms_name_on_bill}", "${table.dsms_warehouse_ho}",
        "${table.dsms_warehouse_ho_vaccine}"}  # #2672


def _update_value(current: dict, value: dict) -> dict:
    """s04d_update_value's own derivation on one row (real column_derive op)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()["s04d_update_value"]
    plan = [{"i": 0, "code": value["code"], "update": 1, "create": 0, "exists_id": "id-1",
             "monitorEmail": "m@example.com"}]
    frame = pd.DataFrame([{"plan": plan, "gets": [current], "vals": [{"value": value}], "issue_key": "TADS-1"}])
    return asyncio.run(derive_column.execute(step["params"], frame, OpContext(expr=ExprEngine()))
                       ).iloc[0].to_dict()["upd"][0]["value"]


def test_the_update_keeps_only_the_fields_the_tool_can_write():
    """AD-23: a field read from DSMS that the tool has no argument for (and a null) is not sent."""
    current = {"code": "89903", "name": "Tên cũ", "shortName": "TN", "closingDate": "2027-07-24T00:00:00",
               "shopFeatures": ["x"], "cashAccount": "111", "pwDQG": "SECRET", "remark": "r", "isGDP": None}
    got = _update_value(current, {"code": "89903", "name": "Tên mới"})
    # #2672: the tool writes shopFeatures / cashAccount now, so the update keeps them (a PUT erased them)
    assert got == {"code": "89903", "name": "Tên mới", "shortName": "TN", "closingDate": "2027-07-24T00:00:00",
                   "shopFeatures": ["x"], "cashAccount": "111"}


def test_the_new_write_definitions_are_pinned_and_the_old_ones_are_not():
    pins = {s["skill_ref"]["skill_id"]: s["skill_ref"]["version"] for s in _steps().values()
            if "skill_ref" in s and "dsms_shop_write" in s["skill_ref"]["skill_id"]}
    assert pins == {"mcp_dsms_shop_write_create_dsms_shop_by_field": "1.1.0",  # #2672: + wareHouseHOVaccine
                    "mcp_dsms_shop_write_update_dsms_shop_by_field": "1.1.0",
                    "mcp_dsms_shop_write_create_dsms_warehouse_by_field": "1.0.0"}
    assert "mcp_dsms_shop_write_create_dsms_shop\"" not in json.dumps(_pack())


def test_sr_05_1_is_bumped_for_the_write_contract():
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.1"  # 1.10.0: #2924 issue_type_to; 1.5.6: #2585, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng


def test_shop_scope_is_the_string_1_or_0_the_tool_takes():
    """aegis !452: shopScope is "1" (inner city) or "0" (outer); a typed word would be refused by DSMS."""
    import re
    scope = next(i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"] if i["name"] == "shop_scope")
    assert scope["pattern"] == "^[01]$"
    assert all(re.fullmatch(scope["pattern"], v) for v in ("0", "1"))
    assert not any(re.fullmatch(scope["pattern"], v) for v in ("", "2", "nội thành", "01", "true"))
