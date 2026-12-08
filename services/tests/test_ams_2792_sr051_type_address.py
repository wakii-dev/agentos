"""#2792 — SR-05.1 1.9.4 (AMS anh Khải, TADS-68327 / TADS-68418 / TADS-68437).

- Loại cửa hàng is a multi-value card field: one code per line, written as a list; the suggestion is the
  types DSMS already has plus the KSNH type.
- «Địa chỉ» (address) is the 3-level (old) address. W1-01's ``shop_address`` is the 2-level ticket address:
  it never reaches ``address`` (TADS-68418 overwrote shop 58287's 3-level address with it) and fills
  ``regulatedAddress`` only when the KSNH table has none.
- A shop DSMS already has is answered «đã tồn tại trên hệ thống».
- The five cadastre pickers read the standard catalogs, not the Map* old ↔ new mapping tables.
Offline, no DB: the REAL derivations of the shipped pack through the real column_derive op. Synthetic data.
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.tests.test_dsms_aegis_w6_guards import _VALUE, _shop_value, _workflow

OLD = "1 Đường Mẫu, Phường Mẫu, Quận Mẫu, Tỉnh Mẫu"
TICKET = "1 Đường Mẫu, P. Mẫu Mới, Tỉnh Mẫu"


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def test_shop_type_is_a_multi_value_card_field_without_prefill():
    card = {e["name"]: e for e in _steps()["s02_approval"]["editable_inputs"] if isinstance(e, dict)}
    assert card["shop_type"]["multiple"] is True and "prefill" not in card["shop_type"]
    assert card["shop_type"]["required"] is True


def test_each_line_of_the_shop_type_pick_is_one_code():
    assert _shop_value(given=dict(_VALUE), shop_type="VACCINE\n LAB \n")["value"]["shopType"] == ["VACCINE", "LAB"]
    assert _shop_value(given=dict(_VALUE), shop_type=["F", "SHOPMOI"])["value"]["shopType"] == ["F", "SHOPMOI"]
    assert _shop_value(given=dict(_VALUE), shop_type="F")["value"]["shopType"] == ["F"]


def test_the_shop_type_suggestion_is_the_current_types_plus_the_ksnh_one():
    cur = {**_VALUE, "code": "58991", "shopType": ["VACCINE", "LAB"]}
    types = [{"code": "LAB", "name": "Xét nghiệm"}, {"code": "F", "name": "F Longchau"}]
    got = _shop_value(shop_code="58991", cur=cur, types=types, ksnh_rows=1,
                      ksnh={"code": "58991", "typeName": "F Longchau"})
    assert got["sug_shop_type"] == ["VACCINE", "LAB", "F"]
    again = _shop_value(shop_code="58991", cur=cur, types=types, ksnh_rows=1,
                        ksnh={"code": "58991", "typeName": "Xét nghiệm"})
    assert again["sug_shop_type"] == ["VACCINE", "LAB"]  # no duplicate


def test_the_ticket_address_never_overwrites_the_old_address_dsms_has():
    cur = {**_VALUE, "code": "58991", "address": OLD, "regulatedAddress": "cũ"}
    got = _shop_value(shop_code="58991", cur=cur, ksnh_rows=1, ksnh={"code": "58991"}, e_ticketAddress=TICKET)
    assert got["value"]["address"] == OLD and got["sug_old_address"] == [OLD]
    assert got["value"]["regulatedAddress"] == TICKET  # the ticket's 2-level address is the new one


def test_the_ksnh_new_address_beats_the_ticket_one_and_the_card_beats_both():
    ksnh = {"code": "58991", "regulatedAddress": "KSNH mới"}
    got = _shop_value(shop_code="58991", ksnh=ksnh, ksnh_rows=1, e_ticketAddress=TICKET)
    assert got["value"]["regulatedAddress"] == "KSNH mới" and "address" not in got["value"]
    typed = _shop_value(shop_code="58991", ksnh=ksnh, ksnh_rows=1, e_ticketAddress=TICKET,
                        e_address=OLD, e_regulatedAddress="Phiếu mới")
    assert typed["value"]["address"] == OLD and typed["value"]["regulatedAddress"] == "Phiếu mới"


def test_the_ticket_address_is_a_handoff_input_off_the_card():
    wf = _workflow("wf_ams_sr_05_1")
    inputs = {i["name"]: i for i in wf["definition"]["inputs"]}
    assert inputs["old_address"]["label"] == "Địa chỉ (address)"
    card = {e["name"] for e in _steps()["s02_approval"]["editable_inputs"] if isinstance(e, dict)}
    assert "old_address" in card and "shop_address" not in card
    row = _steps()["s01e_shops_in"]["inputs"]["rows"][0]
    assert (row["e_address"], row["e_ticketAddress"]) == ("${old_address?}", "${shop_address?}")


def test_a_shop_that_already_exists_is_answered_as_existing():
    step = _steps()["s06e_result"]
    params = {**step["params"], "derivations": [d for d in step["params"]["derivations"] if d["as"] == "shop_reason"]}
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    frame = pd.DataFrame([{"shop_state": "updated", "shop_code": "58287", "ksnh_rows": 1, "value_code": "58287",
                           "missing_text": ""}])
    out = asyncio.run(derive_column.execute(params, frame, OpContext(expr=ExprEngine()))).iloc[0].to_dict()
    assert out["shop_reason"] == ("Shop 58287 đã tồn tại trên hệ thống nên không tạo mới, "
                                  "đã cập nhật thông tin theo yêu cầu")


def test_the_cadastre_pickers_read_the_standard_catalogs():
    lookup = {d["as"]: d["expr"] for d in _steps()["s01c_lookup"]["params"]["derivations"]}
    assert [lookup[f"opt_tpl_{k}"] for k in ("province", "district", "ward", "regulated_province",
                                             "regulated_ward")] == [
        "'Province'", "'District'", "'Ward'", "'RegulatedProvince'", "'RegulatedWard'"]
