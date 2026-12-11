"""#2834 — SR-05.1 1.9.6: the completion comment AMS writes by hand + the evidence image in «tên (mã)».

Part 2/3 (comment + 3. Testing): when EVERY shop is created / updated, its sub-warehouses exist and the read-back
shows the same code, s07d builds ``done_text`` and s08b hands it to W1-02 as ``reply_text`` with ``reply_only`` and
``reply_to_testing`` (the W1-02 / W1-04 hand-off flags SR-04.2 and SR-17.1 already use). Otherwise the three are
empty / False and the old «Kết quả / Nguyên nhân» comment stays. Part 3 (evidence): s07b prints «tên (mã)» and a
missing name falls back to the code. Real derivations through ``derive_column`` (offline)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests.test_dsms_aegis_w6_guards import _workflow

KHO = "9 kho con 010, 020, 030, 040, 050, 060, 073, 077, 090"


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def _run(step_id: str, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()[step_id]
    return asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))
                       ).iloc[0].to_dict()


def _rec(code: str, state: str, wh: str, connector: str | None = None) -> dict:
    return {"shop_code": code, "shop_state": state, "wh_state": wh, "connector_code": connector or f"VX{code[2:]}",
            "shop_text": f"shop {state}", "wh_text": f"kho {wh}", "shop_reason": f"shop {state}",
            "wh_reason": f"kho {wh}", "written": 1 if state in ("created", "updated") else 0}


def _text(recs: list[dict], rbs: list[dict] | None = None, reporter: str = "huongvtb") -> dict:
    rbs = [{"code": r["shop_code"]} for r in recs] if rbs is None else rbs
    return _run("s07d_ticket_text", {"recs": recs, "rbs": rbs, "reporter_name": reporter,
                                     "evidence_ref_raw": "ev-1", "evidence_filename_raw": "sr-05-1-x.png"})


def test_the_version_is_1_9_6():
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.0"


@pytest.mark.parametrize("state,wh,want", [
    ("created", "created",
     f"Em đã hỗ trợ tạo shop mới 58900 và kho con (mã kết nối VX900, {KHO})."),
    ("created", "exists", "Em đã hỗ trợ tạo shop mới 58900, kho con đã có sẵn."),
    ("updated", "created",
     "Shop 58900 đã tồn tại trên hệ thống nên em không tạo mới, em đã hỗ trợ cập nhật thông tin shop theo yêu cầu "
     f"và tạo kho con (mã kết nối VX900, {KHO})."),
    ("updated", "exists",
     "Shop 58900 đã tồn tại trên hệ thống nên em không tạo mới, em đã hỗ trợ cập nhật thông tin shop theo yêu cầu, "
     "kho con đã có sẵn."),
])
def test_the_done_text_of_one_shop_in_the_four_cases(state, wh, want):
    out = _text([_rec("58900", state, wh)])
    assert out["done_text"] == want + "\nNhờ [~huongvtb] kiểm tra lại giúp em nhé."
    assert out["all_done"] is True and out["to_testing"] is True


def test_the_single_shop_example_of_the_ticket_is_exact():
    out = _text([_rec("58900", "created", "created")])
    assert out["done_text"] == ("Em đã hỗ trợ tạo shop mới 58900 và kho con (mã kết nối VX900, 9 kho con 010, 020, "
                                "030, 040, 050, 060, 073, 077, 090).\nNhờ [~huongvtb] kiểm tra lại giúp em nhé.")


@pytest.mark.parametrize("name", ["", "Nguyễn Văn A", "a", "x" * 65, "a b", "[~x]"])
def test_a_reporter_without_a_valid_login_is_addressed_as_anh_chi(name):
    out = _text([_rec("58900", "created", "exists")], reporter=name)
    assert out["reporter_tag"] == "anh/chị"
    assert out["done_text"].endswith("\nNhờ anh/chị kiểm tra lại giúp em nhé.")


@pytest.mark.parametrize("name", ["huongvtb", "nv.mau-05_1", "ab"])
def test_a_valid_login_is_tagged(name):
    assert _text([_rec("58900", "created", "exists")], reporter=name)["reporter_tag"] == f"[~{name}]"


def test_several_shops_get_one_line_each_and_one_closing_line():
    out = _text([_rec("58900", "created", "created"), _rec("58901", "updated", "exists")])
    lines = out["done_text"].split("\n")
    assert lines == [
        f"Em đã hỗ trợ tạo shop mới 58900 và kho con (mã kết nối VX900, {KHO}).",
        "Shop 58901 đã tồn tại trên hệ thống nên em không tạo mới, em đã hỗ trợ cập nhật thông tin shop theo yêu cầu, "
        "kho con đã có sẵn.",
        "Nhờ [~huongvtb] kiểm tra lại giúp em nhé."]
    assert out["to_testing"] is True


@pytest.mark.parametrize("recs,rbs", [
    ([_rec("58900", "created", "created"), _rec("58901", "not_written", "waiting")], None),  # one shop not written
    ([_rec("58900", "created", "waiting")], None),                                         # no warehouse
    ([_rec("58900", "created", "unclear")], None),                                         # warehouse unclear
    ([_rec("58900", "created", "created")], [{"code": "58999"}]),                           # read-back of another code
    ([_rec("58900", "created", "created")], [{}]),                                         # no read-back
    ([_rec("58900", "no_monitor", "waiting")], None),
    ([], []),                                                                              # no shop at all
])
def test_unless_every_shop_is_done_there_is_no_done_text_and_no_testing(recs, rbs):
    out = _text(recs, rbs)
    assert out["done_text"] == "" and out["all_done"] is False and out["to_testing"] is False


def test_the_conclusion_columns_w1_needs_are_still_filled_when_all_is_done():
    out = _text([_rec("58900", "created", "created")])
    assert out["reply_result"].startswith("shop created. kho created.")
    assert out["reply_cause"] and out["ticket_note"]


def test_the_handoff_gives_w1_02_the_comment_and_the_testing_flags():
    keys = _steps()["s08b_handoff"]["params"]["handoff_inputs"]
    ref = "${s07d_ticket_text.rows_derived.0.%s}"
    assert keys["reply_text"] == ref % "reply_text"  # #2928: done_text, or the #8 / #10 reply
    assert keys["reply_only"] == ref % "reply_only" and keys["reply_to_testing"] == ref % "to_testing"
    assert keys["reply_result"] == ref % "reply_result" and keys["reply_cause"] == ref % "reply_cause"
    assert _steps()["s07d_ticket_text"]["inputs"]["rows"][0]["reporter_name"] == "${s01a_jira_get_issue.reporter_name?}"


def test_the_handoff_keys_are_inputs_of_w1_02():
    packs = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
    w1 = json.loads((packs / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    w102 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    names = {i["name"]: i for i in w102["definition"]["inputs"]}
    assert {"reply_text", "reply_only", "reply_to_testing"} <= set(names)
    assert names["reply_only"]["type"] == names["reply_to_testing"]["type"] == "boolean"
    assert _steps()["s08b_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"


# ── part 3: the evidence image ───────────────────────────────────────────────────────────────────────────────

RB = {"code": "58900", "name": "Long Châu 58900", "status": "True", "shopType": ["VACCINE", "LC"],
      "legalEntity": "090800", "region": "00514", "area": "01901", "province": "26", "district": "277",
      "ward": "00139", "address": "1 Đường A", "nameOnBill": "NHATHUOCLONGCHAU", "shopScope": "1",
      "regionInsurance": "1", "wareHouseHO": "80001", "wareHouseHOMRP": "80001", "wareHouseHOVaccine": "57000",
      "shortName": "LC 58900", "shortAddress": "1 A", "regulatedProvince": "25", "regulatedWard": "90101",
      "regulatedAddress": "1 Đường A, Phường Mới"}
NAMES_IN = {
    "areas": [{"code": "01901", "name": "KV1", "region": {"code": "00514", "name": "Miền Đông"}}],
    "types": [{"code": "VACCINE", "name": "Vaccine"}, {"code": "LC", "name": "LC"}],
    "legals": [{"code": "090800", "name": "Long Châu HCM"}],
    "t_bill": [{"code": "NHATHUOCLONGCHAU", "name": "Nhà thuốc Long Châu"}],
    "t_scope": [{"code": "1", "name": "Nội thành"}], "t_rins": [{"code": "1", "name": "Vùng 1 (I)"}],
    "t_ho": [{"code": "80001", "name": "Kho tổng HCM"}], "t_hov": [{"code": "57000", "name": "Kho tổng Vaccine"}],
    "wards": [{"items": [{"code": "00139", "name": "Phường Bồ Đề", "district": {"code": "277", "name": "Quận Long Biên"},
                          "province": {"code": "26", "name": "Hà Nội"}}]}],
    "rwards": [{"items": [{"code": "90101", "name": "Phường Mới", "regulatedProvince": {"code": "25", "name": "TP Hà Nội"}}]}]}


def _evidence(row_extra: dict | None = None, rb: dict | None = None) -> dict[str, str]:
    row = {"recs": [_rec("58900", "created", "created")], "rbs": [rb or RB], **NAMES_IN, **(row_extra or {})}
    out = _run("s07b_evidence_rows", row)
    return {r["item"]: r["value"] for r in out["evidence_all"]}


def test_the_evidence_prints_name_and_code_like_the_approval_card():
    got = _evidence()
    assert got["Loại cửa hàng"] == "Vaccine (VACCINE), LC"  # name == code ⇒ only the code
    assert got["Pháp nhân"] == "Long Châu HCM (090800)"
    assert got["Vùng"] == "Miền Đông (00514)" and got["Khu vực"] == "KV1 (01901)"
    assert got["Tỉnh"] == "Hà Nội (26)" and got["Quận / huyện"] == "Quận Long Biên (277)"
    assert got["Phường / xã"] == "Phường Bồ Đề (00139)"
    assert got["Tên in bill"] == "Nhà thuốc Long Châu (NHATHUOCLONGCHAU)"
    assert got["Phạm vi shop"] == "Nội thành (1)" and got["Vùng BH"] == "Vùng 1 (I) (1)"
    assert got["Kho tổng"] == "Kho tổng HCM (80001)" and got["Kho tổng Vaccine"] == "Kho tổng Vaccine (57000)"
    assert got["Tỉnh/Thành hành chính"] == "TP Hà Nội (25)"
    assert got["Phường/xã hành chính"] == "Phường Mới (90101)"
    assert got["Địa chỉ hành chính"] == "1 Đường A, Phường Mới"
    assert got["Mã shop"] == "58900" and got["Địa chỉ"] == "1 Đường A"


def test_the_three_administrative_rows_follow_the_short_address_and_the_others_keep_their_order():
    out = _run("s07b_evidence_rows", {"recs": [_rec("58900", "created", "created")], "rbs": [RB], **NAMES_IN})
    labels = [r["item"] for r in out["evidence_all"]]
    assert labels[:3] == ["Mã shop", "Tên", "Trạng thái"]
    i = labels.index("Địa chỉ viết tắt")
    assert labels[i + 1:i + 4] == ["Tỉnh/Thành hành chính", "Phường/xã hành chính", "Địa chỉ hành chính"]
    assert labels[-4:] == ["Bản ghi kho (mã shop)", "Mã kết nối kho", "Kho con", "Kết quả"]


def test_a_failed_name_read_never_breaks_the_image_it_prints_the_code():
    got = _evidence({"wards": [{}], "rwards": [{"skipped": True}], "areas": None, "types": None, "legals": [],
                     "t_bill": None, "t_scope": None, "t_rins": None, "t_ho": None, "t_hov": None})
    assert got["Pháp nhân"] == "090800" and got["Vùng"] == "00514" and got["Khu vực"] == "01901"
    assert got["Tỉnh"] == "26" and got["Quận / huyện"] == "277" and got["Phường / xã"] == "00139"
    assert got["Loại cửa hàng"] == "VACCINE, LC"
    assert got["Tỉnh/Thành hành chính"] == "25" and got["Phường/xã hành chính"] == "90101"
    assert got["Tên in bill"] == "NHATHUOCLONGCHAU" and got["Kho tổng"] == "80001"


def test_a_ward_the_read_did_not_return_keeps_its_code_and_the_rest_keeps_the_name():
    got = _evidence({"wards": [{"items": [{"code": "99999", "name": "Phường Khác"}]}]})
    assert got["Phường / xã"] == "00139" and got["Pháp nhân"] == "Long Châu HCM (090800)"


def test_an_empty_value_stays_empty_and_the_vaccine_warehouse_row_is_optional():
    got = _evidence(rb={**RB, "wareHouseHOVaccine": "", "shortName": ""})
    assert "Kho tổng Vaccine" not in got and got["Tên viết tắt"] == ""


def test_with_two_shops_each_shop_gets_its_own_names():
    row = {"recs": [_rec("58900", "created", "created"), _rec("58901", "updated", "exists")],
           "rbs": [RB, {**RB, "code": "58901", "ward": "00140"}], **NAMES_IN,
           "wards": [NAMES_IN["wards"][0], {"items": [{"code": "00140", "name": "Phường Khác",
                                                          "district": {"code": "277", "name": "Quận Long Biên"}}]}]}
    out = _run("s07b_evidence_rows", row)
    wards = [r["value"] for r in out["evidence_all"] if r["item"] == "Phường / xã"]
    assert wards == ["Phường Bồ Đề (00139)", "Phường Khác (00140)"]
    assert [r["item"] for r in out["evidence_all"] if r["item"].startswith("Shop ")] == ["Shop 58900", "Shop 58901"]


# ── the three new steps ──────────────────────────────────────────────────────────────────────────────────────

def test_the_geo_step_gathers_district_and_regulated_province_of_each_shop():
    recs = [_rec("58900", "created", "created"), _rec("58901", "not_written", "waiting")]
    recs[0]["monitor_email"] = "m@example.com"
    out = _run("s07e_geo_in", {"recs": recs, "rbs": [RB, {}]})
    assert out["geo"] == [{"i": 0, "monitor_email": "m@example.com", "district": "277", "regulatedProvince": "25"},
                          {"i": 1, "monitor_email": "", "district": "", "regulatedProvince": ""}]


def test_the_two_name_reads_are_l0_master_data_lookups_run_as_the_shops_monitor():
    steps = _steps()
    order = list(steps)
    assert order.index("s07a_get_dsms_shop") < order.index("s07e_geo_in") < order.index("s07f_find_wards") < order.index(
        "s07g_find_regulated_wards") < order.index("s07b_evidence_rows") < order.index("s07c_evidence")
    assert steps["s07b_evidence_rows"]["depends_on"] == ["s07g_find_regulated_wards"]
    want = {
        "s07f_find_wards": ("mcp_dsms_master_data_find_dsms_master_data_by_district", "opt_tpl_ward",
                            "district", "item.district != ''"),
        "s07g_find_regulated_wards": ("mcp_dsms_master_data_find_dsms_master_data_by_regulated_province",
                                      "opt_tpl_regulated_ward", "regulated_province", "item.regulatedProvince != ''")}
    for sid, (skill, tpl, arg, guard) in want.items():
        step = steps[sid]
        assert step["skill_ref"]["skill_id"] == skill and step["guard"] == guard
        assert step["params"] == {"tenant_name": "${s01c_lookup.rows_derived.0.opt_tenant}",
                                  "template_code": "${s01c_lookup.rows_derived.0.%s}" % tpl,
                                  arg: "${item.%s}" % ("district" if arg == "district" else "regulatedProvince")}
        fe = step["for_each"]
        assert fe["over"] == "${s07e_geo_in.rows_derived.0.geo}" and fe["actor_from"] == "${item.monitor_email}"
        assert fe["on_item_error"] == "continue"
    assert steps["s07g_find_regulated_wards"]["depends_on"] == ["s07f_find_wards"]


def test_the_template_codes_are_ward_and_regulated_ward():
    lookup = {d["as"]: d["expr"] for d in _steps()["s01c_lookup"]["params"]["derivations"]}
    assert lookup["opt_tpl_ward"] == "'Ward'" and lookup["opt_tpl_regulated_ward"] == "'RegulatedWard'"
    assert lookup["opt_tenant"] == "'flc'"
