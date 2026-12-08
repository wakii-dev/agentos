"""Spec ams-dsms-aegis R-3 / R-4, T-5 / T-6 — review findings P1-a, P1-b, P2-c pinned on the W6 pack.

  * P1-a: every ``mock_servers`` host of the SR-05.1 / SR-17.1 goldens is the base_url host of a
    pack server (a golden that talks to another pod measures the wrong process);
  * P1-b: ``shop_code`` of SR-05.1 (the key of every DSMS write) carries a ``pattern`` — a code
    with a space or a different length never reaches the exact-code guard, so it cannot create a
    twin of an existing shop;
  * P2-c: SR-17.1 tells "the shop has no province" apart from "the region does not contain it".
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
GOLDEN_DIR = ROOT / "services/tests/fixtures/workflow_golden"
WORKFLOWS = ("wf_ams_sr_05_1", "wf_ams_sr_17_1")


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _workflow(wf: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf)


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("suffix", ("", "_broken"))
def test_golden_mock_hosts_are_the_pack_server_hosts(wf, suffix):
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    config = json.loads((GOLDEN_DIR / f"{wf}{suffix}.jsonl").read_text(encoding="utf-8").splitlines()[0])["golden_config"]
    for key, url in config["mock_servers"].items():
        base = servers[key].get("base_url")
        if base:  # a server without a pack base_url (jira-confluence) is resolved by the platform
            assert urlparse(url).netloc == urlparse(base).netloc, (wf, key, url, base)
        else:
            assert key == "jira-confluence", f"{key}: no base_url in the pack, nothing to compare"


def _shop_code_input() -> dict:
    return next(i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"] if i["name"] == "shop_code")


@pytest.mark.parametrize("code", ("82433", "89901", "58123"))
def test_shop_code_pattern_accepts_the_template_codes(code):
    assert re.fullmatch(_shop_code_input()["pattern"], code)


@pytest.mark.parametrize("code", ("89901 ", " 89901", "8990", "899011", "189904", "89901\n", "abcde", "", "9990 1"))
def test_shop_code_pattern_refuses_what_could_become_a_twin_shop(code):
    assert not re.fullmatch(_shop_code_input()["pattern"], code)


def test_the_region_check_has_a_verdict_for_a_shop_without_province():
    """province_unknown sits after region_not_found and BEFORE the contains/mismatch pair (chain order = precedence)."""
    steps = _workflow("wf_ams_sr_17_1")["definition"]["steps"]
    step = next(s for s in steps if s.get("id") == "s01d_region_check")
    verdict = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "verdict")
    # #2641: an Area match (KV) has its own chain before the Region one; the Region chain keeps this order
    text = verdict[verdict.index("'shop_not_found'"):]
    region = text[text.index("'region_not_found'"):]
    assert text.index("'shop_not_found'") < text.index("'region_not_found'")
    order = [region.index(v) for v in ("'region_not_found'", "'province_unknown'", "'region_contains_province'")]
    assert order == sorted(order)


def test_reads_stand_in_the_monitor_and_writes_in_the_approver():
    """Spec ams-sr-05-1-go-live R-2 (playbook, bài học INC-08.1): every DSMS read is a for_each item as the
    ticket's Monitor (item_actor_sso), never the runner (the W1-01 owner in the scanner chain); every DSMS
    write carries no per-item actor and stands in the approver (approver_sso), after the approval."""
    wf = _workflow("wf_ams_sr_05_1")
    assert wf["definition"]["mcp_server_strategies"] == {  # bản 3 (#2504): the lists too
        "dsms-master-data": "item_actor_sso",
        "dsms-shop-read": "item_actor_sso", "dsms-shop-write": "approver_sso"}
    steps = wf["definition"]["steps"]
    order = [s["id"] for s in steps]
    for s in steps:
        sid = (s.get("skill_ref") or {}).get("skill_id", "")
        if sid.startswith("mcp_dsms_shop_read_"):
            fe = s.get("for_each") or {}
            # the Monitor key of the list the step walks (#2648: s07a walks s06e, key monitor_email;
            # that the key exists in the list is test_ams_2648)
            assert fe.get("actor_from") in ("${item.monitorEmail}", "${item.monitor_email}"), s["id"]
            assert fe["over"].startswith("${s0") and fe.get("max_items") == 200, s["id"]  # bản 7: N shops
        if sid.startswith("mcp_dsms_shop_write_"):
            # bản 7: a write runs once per shop (for_each) but never as a per-item actor
            assert "actor_from" not in (s.get("for_each") or {}), s["id"]
            assert order.index(s["id"]) > order.index("s02_approval"), s["id"]
    lookup = next(s for s in steps if s["id"] == "s01c_lookup")
    assert lookup["inputs"]["rows"][0]["monitor_email"] == "${s01a_jira_get_issue.monitor_email?}"
    assert next(s for s in steps if s["id"] == "s01a_jira_get_issue")["skill_ref"]["skill_id"] == (
        "mcp_jira_requester_read_jira_get_issue")


def test_the_conclusion_goes_to_w1_02_once_per_ticket_and_no_comment_of_its_own():
    """R-4 (playbook luồng chuẩn): ONE conclusion card per ticket on W1-02 (single_card, item_key
    :conclusion, item_version = the ticket's updated), paths only in handoff_inputs (#2371)."""
    steps = {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}
    p = steps["s08b_handoff"]["params"]
    assert (p["target_workflow"], p["allowed_targets"], p["single_card"]) == ("wf_ams_w1_02", ["wf_ams_w1_02"], True)
    assert p["item_key"] == "${issue_key}:conclusion" and p["item_version"] == "${s01a_jira_get_issue.updated?}"
    assert all(re.fullmatch(r"\$\{[^}|]+\}", v) for v in p["handoff_inputs"].values()), p["handoff_inputs"]
    assert steps["s08a_jira_add_comment"]["guard"] == "False"


def test_without_a_complete_value_nothing_is_written():
    """OQ-12 / AD-14, re-cut by spec ams-sr-05-1-go-live R-6: shop_value is optional now (the value may be
    built from a reference shop), so the input gate no longer refuses a run without it. The fail-loud
    property moves to s01f_shop_value: every DSMS write needs its ``ready`` (all 20 fields) and a value for
    THIS shop; there is still no soft 'read only' write path. W1-01 keeps handing shop_value on."""
    wf = _workflow("wf_ams_sr_05_1")
    inputs = {i["name"]: i for i in wf["definition"]["inputs"]}
    assert inputs["shop_value"].get("required") is False and inputs["shop_value"]["handoff_carried"] is True
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    for sid in ("s04e_update_dsms_shop", "s05_create_dsms_shop", "s06c_create_dsms_warehouse"):
        assert steps[sid]["guard"] == "item.go == 1", sid  # bản 7: one item per shop, planned in s04b / s06b
    plan = next(d["expr"] for d in steps["s04b_plan"]["params"]["derivations"] if d["as"] == "plan")
    assert "ready" in plan and "'write'" in plan  # a shop is written only with its complete value (ready)
    assert "no_value" not in json.dumps(wf["definition"]["steps"], ensure_ascii=False)


_VALUE = {"code": "89903", "name": "Nhà thuốc Mock", "status": True, "shopType": ["01"], "nameOnBill": "NHATHUOCLONGCHAU",
          "shopScope": "01", "legalEntity": "01", "address": "1 Đường Mock", "province": "01", "district": "001",
          "ward": "00001", "region": "00901", "area": "01901", "regionInsurance": "3", "provinceInside": "01911",
          "regulatedProvince": "911", "regulatedWard": "90101", "regulatedAddress": "1 Đường Mock",
          "wareHouseHO": "80001", "wareHouseHOMRP": "80001"}
#: R-6: the fields a new shop shares with its reference shop (same area), written out independently.
_COMMON = ("legalEntity", "region", "area", "province", "provinceInside", "regulatedProvince",
           "regionInsurance", "wareHouseHO", "wareHouseHOMRP", "shopScope", "status")
#: Owner 2026-11-25: each common field is a card-editable run input (DSMS field → input).
_EDITABLE = {"legalEntity": "legal_entity", "region": "region", "area": "area", "province": "province",
             "provinceInside": "province_inside", "regulatedProvince": "regulated_province",
             "regionInsurance": "region_insurance", "wareHouseHO": "warehouse_ho",
             "wareHouseHOMRP": "warehouse_ho_mrp", "shopScope": "shop_scope", "status": "shop_status",
             # owner 2026-11-25: the shop's own fields are card-editable too
             "name": "shop_name", "nameOnBill": "name_on_bill", "address": "old_address",  # #2792
             "district": "district", "ward": "ward", "regulatedWard": "regulated_ward",
             "regulatedAddress": "regulated_address",
             # owner 2026-11-25 ("tuân theo sheet"): sheet 4.1 tên viết tắt, địa chỉ viết tắt
             "shortName": "short_name", "shortAddress": "short_address",
             # #2672 (sheet 4.1, aegis#488): Kho tổng Vaccine, optional, vaccine shops only
             "wareHouseHOVaccine": "warehouse_ho_vaccine"}


def _item_key(name: str) -> str:
    """The key of a shop-list item for an old column name (``shop_code`` -> ``shopCode``, ``e_area`` -> ``earea``)."""
    if name.startswith("e_"):
        return "e" + name[2:]
    head, *rest = name.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def _shop_value(**row) -> dict:
    """s01f_shop_value's own derivations on one row, through the real column_derive op."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    steps = _workflow("wf_ams_sr_05_1")["definition"]["steps"]
    step = next(s for s in steps if s["id"] == "s01f_shop_value")
    # bản 7 (#2610): s01i runs once per row of the shop list s01h builds; an item key has no underscore
    # (R-12), so the test rows keep the old column names and are renamed here.
    base = {"shop_code": "89903", "shop_type": None, "given": None, "fields": None, "ref_code": None, "ref": None,
            "has_monitor": 1, "ksnh": None, "ksnh_rows": 0, "areas": None, "types": None,
            "legals": None,  # #2566: the LegalEntity list (s01g item 2)
            **{f"e_{k}": None for k in _EDITABLE},
            # #2672: the card edits of the three new fields + the DSMS record read before the card
            "e_shopFeatures": None, "e_cashAccount": None, "e_cashAccountName": None, "cur": None,
            "e_regulatedShortAddress": None,  # 1.9.2: Địa chỉ hành chính mới viết tắt
            "e_ticketAddress": None}  # #2792: the 2-level ticket address W1-01 hands over (not on the card)
    # #2597 (R-14): the ${table.<name>} inputs carry the pack table rows (bound at install)
    tables = {t["name"]: t["rows"] for t in _pack().get("tables") or []}
    shops_in = next(s for s in steps if s["id"] == "s01e_shops_in")
    for key, ref in shops_in["inputs"]["rows"][0].items():
        if isinstance(ref, str) and ref.startswith("${table."):
            base[key] = tables[ref[len("${table."):-1]]
    frame = pd.DataFrame([{_item_key(k): v for k, v in {**base, **row}.items()}])
    return asyncio.run(derive_column.execute(step["params"], frame, OpContext(expr=ExprEngine()))).iloc[0].to_dict()


def test_a_write_needs_all_20_shop_fields_not_only_the_matching_code():
    """AD-14: the real aegis tool only declares `value: object`, so completeness is checked by the workflow
    (s01e ``ready``; every write guard requires it — test above)."""
    assert len(_VALUE) == 20
    assert _shop_value(given=dict(_VALUE))["ready"] == 1
    for key in _VALUE:
        got = _shop_value(given={k: v for k, v in _VALUE.items() if k != key})
        assert got["ready"] == 0 and key in got["missing"], key
    assert _shop_value(given={**_VALUE, "address": ""})["ready"] == 0
    assert _shop_value(given={**_VALUE, "shopType": []})["ready"] == 0
    assert _shop_value(given={**_VALUE, "status": False})["ready"] == 1  # a closed shop is a valid value


#: #2651 (1.8.0): no reference shop — the 11 common fields are typed on the card (or read from the KSNH
#: table). The card value of each, as an ``e_<field>`` column of the shop's row.
_CARD_COMMON = {f"e_{k}": ("true" if k == "status" else v) for k, v in _VALUE.items() if k in _COMMON}
_OWN = {"name": "Shop mới", "nameOnBill": "NHATHUOCHOPE", "address": "2 Đường Mock", "district": "002",
        "ward": "00002", "regulatedWard": "90102", "regulatedAddress": "2 Đường Mock"}


def test_the_common_fields_come_from_the_card_never_from_a_reference_shop():
    """#2651 (owner 02/12: tickets never carry a reference shop): the value is built from the card, the
    shop's own fields and the KSNH table only. A reference record next to the shop changes nothing."""
    got = _shop_value(fields=_OWN, shop_type="01", **_CARD_COMMON)
    assert got["source"] == "card" and got["ready"] == 1
    assert got["value"]["code"] == "89903" and got["value"]["shopType"] == ["01"]
    assert all(got["value"][k] == (_VALUE[k] if k != "status" else True) for k in _COMMON)
    assert all(got["value"][k] == v for k, v in _OWN.items())
    # without the card's common fields nothing is copied from anywhere: all 11 are missing
    ref = {**_VALUE, "code": "89901"}
    bare = _shop_value(ref_code="89901", ref=ref, fields=_OWN, shop_type="01")
    assert bare["ready"] == 0 and set(_COMMON) <= set(bare["missing"])
    assert "shop mẫu" not in bare["source_text"]


def test_shop_type_is_the_ams_pick():
    """R-5 + sheet Bước 4.1 (owner 2026-11-25 "tuân theo sheet"): the Typeshop follows the shop code
    class (8xxxx F Longchau, 58xxx Vaccine or Xét nghiệm) and the AMS confirms it on the card; without the
    pick nothing is written — 8xxxx too."""
    own = {"name": "Shop", "nameOnBill": "NHATHUOCLONGCHAU", "address": "a", "district": "d", "ward": "w",
           "regulatedWard": "rw", "regulatedAddress": "ra"}
    vaccine = _shop_value(shop_code="58903", fields=own, **_CARD_COMMON)
    assert vaccine["value"]["shopType"] == [] and vaccine["missing"] == ["shopType"] and vaccine["ready"] == 0
    pharmacy = _shop_value(shop_code="89903", fields=own, **_CARD_COMMON)
    assert pharmacy["value"]["shopType"] == [] and pharmacy["missing"] == ["shopType"]
    assert "F Longchau" in pharmacy["type_text"] and "Xét nghiệm" in pharmacy["type_text"]
    picked = _shop_value(shop_code="58903", shop_type="LAB", fields=own, **_CARD_COMMON)
    assert picked["value"]["shopType"] == ["LAB"] and picked["ready"] == 1
    assert _shop_value(given=dict(_VALUE), shop_type="LAB")["value"]["shopType"] == ["LAB"]


def test_the_approver_can_change_every_common_field_on_the_card():
    """Owner 2026-11-25: the AMS approver sees each common field on the card (suggested = the value that
    will be written) and may change it; the card value wins over shop_fields and the KSNH table (also over
    a given shop_value). Status is true / false."""
    wf = _workflow("wf_ams_sr_05_1")
    card = next(s for s in wf["definition"]["steps"] if s["id"] == "s02_approval")
    entries = {e["name"]: e for e in card["editable_inputs"] if isinstance(e, dict)}
    inputs = {i["name"]: i for i in wf["definition"]["inputs"]}
    for field, name in _EDITABLE.items():
        assert entries[name]["suggested"] == f"${{s01f_shop_value.rows_derived.{{i}}.sug_{name}}}", name  # {i}: the repeat's shop position
        assert inputs[name]["required"] is False and inputs[name]["type"] == "string", name
    given = _shop_value(given=dict(_VALUE))
    assert given["sug_legal_entity"] == [_VALUE["legalEntity"]] and given["sug_shop_status"] == ["true"]
    edited = _shop_value(given=dict(_VALUE), e_legalEntity="099999", e_status="false", e_wareHouseHO="80002")
    assert edited["value"]["legalEntity"] == "099999" and edited["value"]["status"] is False
    assert edited["value"]["wareHouseHO"] == "80002" and edited["value"]["region"] == _VALUE["region"]
    assert edited["ready"] == 1


def test_the_approver_can_type_the_shop_s_own_fields_on_the_card():
    """Owner 2026-11-25 ("cho sửa 7 trường riêng"): a ticket handed by W1-01 brings only the shop code
    (and maybe the address); the approver types the rest on the card and the shop becomes writable."""
    without = _shop_value(shop_type="01", **_CARD_COMMON)
    assert without["ready"] == 0 and without["missing"] == [
        "name", "nameOnBill", "address", "district", "ward", "regulatedWard", "regulatedAddress"]
    typed = _shop_value(shop_type="01", e_name="Nhà thuốc mới", e_nameOnBill=" nhathuochope ",
                        e_address="2 Đường Mock", e_district="002", e_ward="00002", e_regulatedWard="90102",
                        e_regulatedAddress="2 Đường Mock", e_shortName="LC MOI", e_shortAddress="2 Mock",
                        **_CARD_COMMON)
    assert typed["ready"] == 1 and typed["value"]["name"] == "Nhà thuốc mới"
    # sheet 4.1: tên viết tắt / địa chỉ viết tắt are typed on the card too, and shown on it
    assert typed["value"]["shortName"] == "LC MOI" and typed["value"]["shortAddress"] == "2 Mock"
    assert "Tên cửa hàng viết tắt (shortName): LC MOI" in typed["card_text"]
    assert typed["value"]["legalEntity"] == _VALUE["legalEntity"]  # the common part typed on the card
    inputs = {i["name"]: i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"]}
    # #2792: the card field is old_address (3-level); W1-01's shop_address (2-level) stays off the card
    assert not inputs["old_address"].get("handoff_only")
    approval = next(s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"] if s["id"] == "s02_approval")
    card = {e["name"] for e in approval["editable_inputs"] if isinstance(e, dict)}
    assert "old_address" in card and "shop_address" not in card


@pytest.mark.parametrize("typed,expected", [("true", True), ("TRUE", True), (" True ", True), ("false", False)])
def test_a_typed_status_is_read_in_any_case(typed, expected):
    got = _shop_value(given=dict(_VALUE), e_status=typed)
    assert got["value"]["status"] is expected and got["ready"] == 1


@pytest.mark.parametrize("typed", ["Đang hoạt động", "1", "yes"])
def test_a_status_that_is_not_true_or_false_is_never_written_as_closed(typed):
    """Review P1-1: an unreadable status is a missing field (nothing written), never False."""
    got = _shop_value(given=dict(_VALUE), e_status=typed)
    assert got["ready"] == 0 and "status" in got["missing"]


def test_a_given_value_writes_only_the_shop_template_fields_the_card_shows():
    """Review P1-2: a key outside the Shop-template allowlist in a given shop_value (e.g. a password)
    is dropped — it is neither written nor hidden from the approver. #2672 (aegis#489): the cash
    account is a Shop field now, checked against its rule (1111001 + shop code): off-rule ⇒ not written."""
    got = _shop_value(given={**_VALUE, "pwDQG": "SECRET", "accDQG": "x"})
    assert not {"pwDQG", "accDQG"} & set(got["value"]) and got["ready"] == 1
    off = _shop_value(given={**_VALUE, "cashAccount": "123"})
    assert "cashAccount" not in off["value"] and off["ready"] == 0 and "cashAccount" in off["missing"]


def test_a_blank_typed_value_is_not_a_value():
    """Review P2-3: spaces only count as empty — the field stays missing."""
    got = _shop_value(e_name="   ", e_region="  ")
    assert "name" in got["missing"] and "region" in got["missing"] and "region" not in got["value"]


def test_a_given_shop_type_as_one_text_becomes_a_list():
    """Review P2-4: a hand-off carrying shopType as a text does not break the card."""
    got = _shop_value(given={**_VALUE, "shopType": "LC"})
    assert got["value"]["shopType"] == ["LC"] and got["ready"] == 1


def _lookup(**row) -> dict:
    """s01c_lookup's own derivations on one row (real column_derive op)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = next(s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"] if s["id"] == "s01c_lookup")
    base = {"shop_code": "89903", "ref_code": None, "monitor_email": "m@example.com", "connector_given": None,
            "description": None}
    frame = pd.DataFrame([{**base, **row}])
    return asyncio.run(derive_column.execute(step["params"], frame, OpContext(expr=ExprEngine()))).iloc[0].to_dict()


@pytest.mark.parametrize("code,typed,expected", [
    ("81287", None, "L1287"), ("58187", None, "VX187"), ("81287", " L9999 ", "L9999"),
    ("81287", "   ", "L1287"), ("12345", None, ""), ("8990", None, "")])
def test_the_connector_code_is_derived_from_the_shop_code_unless_typed(code, typed, expected):
    """Owner 2026-11-25 (sheet 4.2.3) + second review P2-2: a blank typed value is no value."""
    assert _lookup(shop_code=code, connector_given=typed)["connector"] == expected


def test_the_card_follows_the_sheet_type_and_connector_rules():
    """Owner 2026-11-25 ("tuân theo sheet"): sheet 4.1 gives every shop a Typeshop ⇒ the AMS must pick
    it on the card (required entry); sheet 4.2.3 has the VX rule for VACCINE shops only while 58xxx is
    also a testing shop (AM-14) ⇒ the connector code is card-editable, suggested = the derived code, and
    a derived 58xxx code is flagged. The card also names what the tools cannot write (4.1 TK TM FPT)."""
    card = next(s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"] if s["id"] == "s02_approval")
    entries = {e["name"]: e for e in card["editable_inputs"] if isinstance(e, dict)}
    assert entries["shop_type"].get("required") is True
    # #2648: per shop (shop k's own derived code, s01h sugConnector); shop 1 reads the same value as
    # s01c sug_connector (connector_given or derived)
    assert entries["connector_code"]["suggested"] == "${s01f_shop_value.rows_derived.{i}.sugConnector}"
    # 1.9.1 (#2672): the summary is one line per shop (s01j); a 58xxx shop names the derived connector code
    assert card["payload"]["summary"] == "${s01j_card_text.rows_derived.0.shops_text}"
    s01j = next(s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"] if s["id"] == "s01j_card_text")
    assert "Xét nghiệm" in json.dumps(s01j, ensure_ascii=False)
    assert "TK TM FPT" in card["payload"]["why"] and "thông tin liên lạc" in card["payload"]["why"]
    vaccine = _lookup(shop_code="58187")
    assert vaccine["sug_connector"] == ["VX187"] and "Xét nghiệm" in vaccine["connector_note"]
    assert _lookup(shop_code="58187", connector_given="XN187")["connector_note"] == ""
    assert _lookup(shop_code="81287")["connector_note"] == ""
    assert _lookup(shop_code="12345")["sug_connector"] == [] and "AMS nhập" in _lookup(shop_code="12345")["connector_note"]


def test_card_edits_rerun_the_right_steps_and_an_empty_shop_type_refuses_approval():
    """Review pass 4 P2-1 / P3-2, on the REAL definition: an edited connector code re-runs the lookup
    and every read after it (the warehouse then uses the new code); an edited Typeshop or short name
    re-runs only the shop value; approving with no Typeshop is refused (sheet 4.1)."""
    from services.runtime.approval_amendments import dependent_steps, required_missing

    definition = _workflow("wf_ams_sr_05_1")["definition"]
    ids = lambda names: [s["id"] for s in dependent_steps(definition["steps"], "s02_approval", names)]  # noqa: E731
    # 1.8.0: no ref reads; #2672: the shop is read before the card (s01g–s01i), s01j sums it up
    reads = ["s01c_lookup", "s01d_get_dsms_master_data", "s01g_find_dsms_shop", "s01h_cur_plan",
             "s01i_get_dsms_shop", "s01e_shops_in", "s01f_shop_value", "s01j_card_text"]
    assert ids(["connector_code"]) == reads
    assert ids(["reference_shop_code"]) == []  # #2651: no reference shop any more
    shop_value = ["s01e_shops_in", "s01f_shop_value", "s01j_card_text"]
    assert ids(["shop_type"]) == shop_value and ids(["short_name"]) == shop_value
    # shop 2..N: `<name>_<k>` is folded into shop_edits (R-17); the lookup reads it (their connector),
    # so it re-runs every read
    assert ids(["shop_edits"]) == reads
    assert set(required_missing(definition, "s02_approval", {})) == {"shop_type"}
    assert required_missing(definition, "s02_approval", {"shop_type": "FLCMOCK"}) == {}


def test_a_typed_shop_type_is_trimmed_and_a_text_given_shop_type_is_never_read_as_a_list():
    """Second review P2-1: ' LAB ' ⇒ ['LAB']; ['  '] is empty (missing); a text '[x' is one value."""
    assert _shop_value(given=dict(_VALUE), shop_type=" LAB ")["value"]["shopType"] == ["LAB"]
    blank = _shop_value(given={**_VALUE, "shopType": ["  "]})
    assert blank["value"]["shopType"] == [] and "shopType" in blank["missing"]
    assert _shop_value(given={**_VALUE, "shopType": "[x"})["value"]["shopType"] == ["[x"]


@pytest.mark.parametrize("given,expected", [("TRUE", True), (" false ", False), (True, True), (False, False)])
def test_a_given_status_is_read_like_a_card_edit(given, expected):
    """Second review P2-3: the given status is normalised the same way as a typed one."""
    got = _shop_value(given={**_VALUE, "status": given})
    assert got["value"]["status"] is expected and got["ready"] == 1


def test_an_unreadable_given_status_is_missing_and_a_null_given_field_is_not_sent():
    """Second review P2-3 / P3-2 / P3-4: 'yes' is not a status; a null given field is not sent (the
    update would blank the current one); a blank given field is missing."""
    bad = _shop_value(given={**_VALUE, "status": "yes"})
    assert bad["ready"] == 0 and "status" in bad["missing"]
    got = _shop_value(given={**_VALUE, "openingDate": None})
    assert "openingDate" not in got["value"] and got["ready"] == 1
    blank = _shop_value(given={**_VALUE, "name": "   "})
    assert blank["ready"] == 0 and "name" in blank["missing"]
