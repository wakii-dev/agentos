"""#2672 phần 2 — SR-05.1 1.9.0: Đặc điểm kinh doanh, TK TM FPT / Tên TK FPT, shop đã có (sheet AMS
bước 4.1, 4.2.1; aegis#489, #492) and the approval-card prefill.

- ``shopFeatures``: codes of the pack table ``dsms_shop_features``; an unknown code is a missing field.
- ``cashAccount`` = 1111001 + shop code, ``cashAccountName`` = «Tiền Việt Nam_» + short name (49 / 49
  real shops of 23 tickets follow it): a NEW value off the rule is a missing field (the shop is not
  written); a ticket without the columns gets the rule as the card's single suggestion.
- A shop DSMS already has is read before the card: a field the ticket does not give keeps its current
  value, so a ticket that only names the fields to change can be written.
Offline, no DB: the REAL derivations of the shipped pack through the real column_derive op.
Fixtures are synthetic (shop codes 8999x / 5899x, made-up names).
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2597_sr051_field_args import _update_value
from services.tests.test_dsms_aegis_w6_guards import _VALUE, _shop_value, _workflow

KSNH = {"code": "89931", "name": "LC MOCK 31 Đường Mẫu", "shortName": "LC9931-MOCK-31ĐM,M",
        "address": "31 Đường Mẫu, Tỉnh Mẫu", "shortAddress": "31 Đường Mẫu, Mẫu", "wareHouseHO": "80001",
        "wareHouseHOMRP": "80001", "regionInsurance": "II", "cashAccount": "111100189931",
        "cashAccountName": "Tiền Việt Nam_LC9931-MOCK-31ĐM,M"}


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def test_a_cash_account_that_follows_the_rule_is_written():
    got = _shop_value(shop_code="89931", ksnh=KSNH, ksnh_rows=1)
    assert got["value"]["cashAccount"] == "111100189931"
    assert got["value"]["cashAccountName"] == "Tiền Việt Nam_LC9931-MOCK-31ĐM,M"
    assert got["cash_bad"] == [] and got["sug_cash_account"] == ["111100189931"]
    assert "Tài khoản tiền mặt (cashAccount): 111100189931" in got["card_text"]


@pytest.mark.parametrize("key,bad", [("cashAccount", "111100189932"),
                                     ("cashAccountName", "Tiền Việt Nam_LC9932-MOCK")])
def test_a_new_value_off_the_rule_is_missing_and_the_card_suggests_the_rule(key, bad):
    got = _shop_value(shop_code="89931", ksnh={**KSNH, key: bad}, ksnh_rows=1)
    assert got["cash_bad"] == [key] and key in got["missing"] and got["ready"] == 0
    assert key not in got["value"] and "khác quy tắc" in got["missing_text"]
    sug = got["sug_cash_account" if key == "cashAccount" else "sug_cash_account_name"]
    assert sug == [KSNH[key]]  # the rule value, the card prefills it and AMS approves or edits


def test_a_ticket_without_the_columns_gets_the_rule_as_suggestion_only():
    got = _shop_value(shop_code="89931", ksnh={k: v for k, v in KSNH.items() if not k.startswith("cash")},
                      ksnh_rows=1)
    assert "cashAccount" not in got["value"] and "cashAccount" not in got["missing"]  # optional: only a suggestion
    assert got["sug_cash_account"] == ["111100189931"]
    assert got["sug_cash_account_name"] == ["Tiền Việt Nam_LC9931-MOCK-31ĐM,M"]


def test_shop_features_are_codes_of_the_pack_table():
    ok = _shop_value(shop_code="58991", e_shopFeatures="VAC2\nDTLD")
    assert ok["value"]["shopFeatures"] == ["VAC2", "DTLD"] and ok["sug_shop_features"] == ["VAC2", "DTLD"]
    assert "Đặc điểm kinh doanh (shopFeatures): VAC2, DTLD" in ok["card_text"]
    bad = _shop_value(shop_code="58991", e_shopFeatures="VAC2, NOPE")
    assert bad["feat_bad"] == ["NOPE"] and "shopFeatures" in bad["missing"] and "shopFeatures" not in bad["value"]


def test_an_existing_shop_keeps_what_the_ticket_does_not_name():
    """Sheet 4.2.1: the ticket names only the field to change; the rest comes from DSMS."""
    cur = {**_VALUE, "code": "89931", "shopFeatures": ["VAC2"], "cashAccount": "999"}
    got = _shop_value(shop_code="89931", ksnh={"code": "89931", "name": "LC MOCK MỚI"}, ksnh_rows=1, cur=cur)
    assert got["value"]["name"] == "LC MOCK MỚI" and got["value"]["district"] == _VALUE["district"]
    assert got["value"]["shopType"] == _VALUE["shopType"] and got["value"]["shopFeatures"] == ["VAC2"]
    assert got["value"]["cashAccount"] == "999" and got["cash_bad"] == []  # a current value is not re-checked
    assert got["ready"] == 1


def test_an_update_keeps_the_new_fields_dsms_has():
    cur = {"code": "89931", "name": "Tên cũ", "shopFeatures": ["TTXN"], "cashAccount": "111100189931",
           "cashAccountName": "Tiền Việt Nam_X"}
    got = _update_value(cur, {"code": "89931", "name": "Tên mới"})
    assert got["shopFeatures"] == ["TTXN"] and got["cashAccount"] == "111100189931"
    assert got["cashAccountName"] == "Tiền Việt Nam_X" and got["name"] == "Tên mới"
    for sid in ("s04e_update_dsms_shop", "s05_create_dsms_shop"):
        params = _steps()[sid]["params"]
        assert {params[k] for k in ("shopFeatures", "cashAccount", "cashAccountName")} == {
            "${item.value.shopFeatures?}", "${item.value.cashAccount?}", "${item.value.cashAccountName?}"}


def test_the_shop_is_read_before_the_card_as_the_monitor_and_found_again_after_it():
    steps = _steps()
    find, get = steps["s01g_find_dsms_shop"], steps["s01i_get_dsms_shop"]
    assert find["for_each"]["actor_from"] == "${item.monitorEmail}" and find["guard"] == "item.monitorEmail"
    assert get["guard"] == "item.has == 1" and get["params"] == {"shop_id": "${item.existsId}"}
    assert steps["s01e_shops_in"]["depends_on"] == ["s01i_get_dsms_shop"]
    assert steps["s02_approval"]["depends_on"] == ["s01j_card_text"]
    assert steps["s04a_find_dsms_shop"]["depends_on"] == ["s02_approval"]  # the write still re-finds
    assert "${s01j_card_text.rows_derived.0.shops_text}" in steps["s02_approval"]["payload"]["summary"]


def test_prefill_is_on_every_suggested_field_but_the_connector_and_the_multi_value_ones():
    entries = [e for e in _steps()["s02_approval"]["editable_inputs"] if isinstance(e, dict)]
    on = {e["name"] for e in entries if e.get("prefill") is True}
    off = {e["name"] for e in entries if e.get("suggested") is not None and not e.get("prefill")}
    assert off == {"skip_shops", "connector_code", "shop_features", "shop_type"}  # #2792: shop_type is multiple
    assert {"cash_account", "cash_account_name", "district", "warehouse_ho_vaccine"} <= on
    assert not any(e.get("multiple") for e in entries if e.get("prefill"))


def test_the_card_summary_is_one_line_per_shop():
    """1.9.1 (lượt thử TADS-68142): a count line, then one line per shop, nothing listed twice."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    ids = [{"code": "89981", "state": "new"}, {"code": "58981", "state": "new"}, {"code": "89993", "state": "exists"}]
    recs = [{"ready": 0, "missing_text": "Trạng thái, Pháp nhân"},
            {"ready": 0, "missing_text": "Pháp nhân, TK TM FPT (khác quy tắc 111100158981)"}, {"ready": 1}]
    shops = [{"connector": "L9981"}, {"connector": "VX981"}, {"connector": "L9993"}]
    step = _steps()["s01j_card_text"]
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([{"ids": ids, "recs": recs, "shops": shops}]),
                                            OpContext(expr=ExprEngine()))).iloc[0].to_dict()
    assert out["shops_text"].split("\n") == [
        "3 shop: 2 tạo mới, 1 cập nhật.",
        "• Shop 89981: tạo mới. Còn thiếu: Trạng thái, Pháp nhân.",
        "• Shop 58981: tạo mới. Còn thiếu: Pháp nhân, TK TM FPT (khác quy tắc 111100158981). Mã kết nối kho VX981 "
        "theo quy tắc shop Vaccine; shop Xét nghiệm thì AMS sửa ô mã kết nối.",
        "• Shop 89993: cập nhật, đủ trường. Ô ticket không nêu giữ giá trị DSMS đang có.",
        "Còn thiếu trường nào thì shop đó không ghi."]
    assert _steps()["s02_approval"]["payload"]["summary"] == "${s01j_card_text.rows_derived.0.shops_text}"


def test_the_ticket_address_is_the_new_two_level_one_and_the_old_one_is_typed_by_ams():
    """1.9.2 (AMS anh Khải): requesters write the 2-level address; AMS converts it to the 3-level one."""
    # s01c reads the «Địa chỉ» / «Địa chỉ viết tắt» columns as regulated* (test_ams_2504 pins the column map)
    ksnh = {**{k: v for k, v in KSNH.items() if k not in ("address", "shortAddress")},
            "regulatedAddress": KSNH["address"], "regulatedShortAddress": KSNH["shortAddress"]}
    got = _shop_value(shop_code="89931", ksnh=ksnh, ksnh_rows=1)
    assert got["value"]["regulatedAddress"] == KSNH["address"]
    assert got["value"]["regulatedShortAddress"] == KSNH["shortAddress"]
    assert "address" not in got["value"] and "address" in got["missing"]
    assert "Địa chỉ (address)" in got["missing_text"]
    typed = _shop_value(shop_code="89931", ksnh=ksnh, ksnh_rows=1, e_address="31 Đường Mẫu, P. Cũ, Q. Cũ, Tỉnh Mẫu",
                        e_regulatedShortAddress="31 ĐM, Mẫu")
    assert typed["value"]["address"].startswith("31 Đường Mẫu, P. Cũ")
    assert typed["value"]["regulatedShortAddress"] == "31 ĐM, Mẫu"  # the card beats the ticket


def test_the_card_groups_the_old_then_the_new_address():
    names = [e["name"] for e in _steps()["s02_approval"]["editable_inputs"] if isinstance(e, dict)]
    old = ["old_address", "short_address", "province", "district", "ward", "region", "area"]  # #2792: old_address
    new = ["province_inside", "regulated_address", "regulated_short_address", "regulated_province", "regulated_ward"]
    at = names.index("old_address")
    assert names[at:at + len(old) + len(new)] == old + new
    labels = {i["name"]: i["label"] for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"]}
    assert labels["old_address"] == "Địa chỉ (address)" and labels["regulated_address"] == "Địa chỉ hành chính (regulatedAddress)"
