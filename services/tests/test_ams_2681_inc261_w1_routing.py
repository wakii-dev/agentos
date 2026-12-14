"""#2681 (spec ams-inc-26-1-aegis, chủ chọn (b) 07/12) — W1-01 tells INC-26.1 from SR-13.1 by the TICKET TYPE.

AMS (inc-26.1-Q-4 / Q-5): never by the title. ``s07a_project_key`` (``ams_use_case_route@1.3.0``) picks the use
case exactly as 1.1.0 did (code on the ticket, else keywords), then ``ams_use_case_variants`` swaps it when the
project + issue type match a row: TADS · Incident · SR-13.1 ⇒ INC-26.1 → ``wf_ams_inc_26_1``. TADS Support
Request and VADS keep SR-13.1; a use case without a variant row routes as before (scores and ties untouched).
W1-01 phân biệt INC-26.1 / SR-13.1 theo loại ticket, không theo chữ.

Runs the pack's own ``s07a_project_key`` derivations. Texts are synthetic. Offline, no DB.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests._pack_step_params import effective_step

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
UC, WF, PROJECT = "INC-26.1", "wf_ams_inc_26_1", "TADS"
VARIANT = {"project": PROJECT, "issue_type": "Incident", "use_case": "SR-13.1", "variant_use_case": UC}
ROUTE = {"use_case": UC, "workflow_id": WF, "needs_confirmation": 0, "concludes": True}
FIELDS = {"project": PROJECT, "use_case": UC, "pl": "", "epic": "", "assignee": "", "monitor_only": True,
          "monitor_ams_required": False,
          "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}  # #2991 resync: ack_comment (#2841), required_in_use_case (#2798)
OTP = "KH 090****131 đăng nhập app không nhận được mã OTP"
NEIGHBOURS = [  # other use cases of TADS: same route whatever the ticket type / UC khác không đổi
    "Nhờ ẩn lịch sử mua hàng của KH SĐT 090****137",
    "Đơn ecom đã thanh toán online nhưng vẫn phân công về sale ecom",
    "Hoàn tất đơn báo Thanh toán không thành công! Vui lòng thử lại",
    "Đơn COD thiếu phiếu thu trên báo cáo quỹ",
    "compare báo cáo quỹ lệch",
]


def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")


def _rows(name: str) -> list[dict]:
    return next(t["rows"] for t in _w1()["tables"] if t["name"] == name)


def _route(text: str, *, project: str = PROJECT, issue_type: str | None = "Incident", variants=None,
           code: str = "") -> dict:
    """``s07a_project_key`` of the shipped W1-01 on one ticket / chạy bước s07a thật trên một ticket."""
    wf = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = effective_step(next(s for s in wf["steps"] if s["id"] == "s07a_project_key"))
    row = {"key": f"{project}-1", "text": text, "use_case_code": code, "target_user": "", "comments": None,
           "attachments": None, "kw_rules": _rows("ams_use_case_keywords"),
           "route_keys": _rows("ams_use_case_routes"),  # group + code fallback of 1.2.2 / nhóm + mã dự phòng của 1.2.2
           "variants": _rows("ams_use_case_variants") if variants is None else variants}
    if issue_type is not None:
        row["issue_type"] = issue_type
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def test_the_w1_rows_are_exactly_the_design_rows():
    tables = {t["name"]: t for t in _w1()["tables"]}
    assert {n: tables[n]["version"] for n in ("ams_use_case_routes", "ams_use_case_variants", "ams_use_case_fields",
                                               "ams_required_fields", "ams_use_case_keywords")} == {
        "ams_use_case_routes": "1.24.0", "ams_use_case_variants": "1.0.0", "ams_use_case_fields": "1.59.0",
        "ams_required_fields": "1.37.0", "ams_use_case_keywords": "1.49.0"}  # #2977 resync: fields 1.53.0 (#2746/#2798/#2841); keywords = ci's 1.42.0, no INC-26.1 row / từ khoá của ci, không dòng INC-26.1
    assert tables["ams_use_case_variants"]["rows"] == [VARIANT]
    assert [r for r in tables["ams_use_case_routes"]["rows"] if r["use_case"] == UC] == [ROUTE]
    assert [r for r in tables["ams_use_case_fields"]["rows"] if r["use_case"] == UC] == [FIELDS]
    assert not [r for r in tables["ams_use_case_keywords"]["rows"] if r["use_case"] == UC]
    sr = [{k: v for k, v in r.items() if k != "use_case"} for r in tables["ams_required_fields"]["rows"]
          if r["use_case"] == "SR-13.1"]
    assert [{k: v for k, v in r.items() if k != "use_case"} for r in tables["ams_required_fields"]["rows"]
            if r["use_case"] == UC] == sr  # Incident OTP still asks for the phone / vẫn hỏi SĐT như SR-13.1


@pytest.mark.parametrize(("project", "issue_type", "want"), [
    ("TADS", "Incident", UC),
    ("TADS", "incident", UC),            # Jira casing does not matter / không phân biệt hoa thường
    ("TADS", "Support Request", "SR-13.1"),
    ("TADS", "", "SR-13.1"),
    ("VADS", "Incident", "SR-13.1"),
    ("VADS", "Support Request", "SR-13.1"),
])
def test_the_ticket_type_decides_between_inc261_and_sr131(project, issue_type, want):
    r = _route(OTP, project=project, issue_type=issue_type)
    assert (r["use_case_base"], r["use_case"], r["route_reason"]) == ("SR-13.1", want, "")


def test_a_code_written_on_the_ticket_follows_the_same_rule():
    assert _route("Ticket mẫu", code="SR13.1")["use_case"] == UC
    assert _route("Ticket mẫu", code="SR13.1", issue_type="Support Request")["use_case"] == "SR-13.1"


def test_other_use_cases_route_as_before_whatever_the_ticket_type():
    for text in NEIGHBOURS:
        for itype in ("Incident", "Support Request"):
            got = _route(text, issue_type=itype)
            assert got["use_case"] == got["use_case_base"] == _route(text, variants=[])["use_case"] != UC, text


def test_the_routing_note_names_the_final_use_case_after_the_swap():
    """A note shown to AMS (code vs content) also names INC-26.1, not only SR-13.1; no swap ⇒ note as before.
    Ghi chú cho AMS nêu cả quy trình cuối INC-26.1; không đổi biến thể ⇒ như cũ."""
    for code in ("XYZ", "SR-13.1 abc"):  # unreadable code / code with a remainder: a note is shown
        inc = _route(OTP, code=code)
        assert inc["use_case"] == UC and inc["route_note"].startswith(" · ")
        assert inc["route_note"].endswith(" · Loại ticket Incident ⇒ quy trình INC-26.1 (thay cho SR-13.1).")
        sr = _route(OTP, code=code, issue_type="Support Request")
        assert sr["use_case"] == "SR-13.1" and sr["route_note"] != "" and "thay cho" not in sr["route_note"]
    assert _route(OTP)["route_note"] == ""  # no flag ⇒ still no note / không cờ ⇒ vẫn không ghi chú


def test_without_the_variant_row_or_the_type_a_tads_incident_is_sr131():
    """Red when the data row is removed / the input missing — the branch exists only through the table.
    Bỏ dòng bảng hoặc thiếu loại ticket ⇒ SR-13.1 như cũ."""
    assert _route(OTP, variants=[])["use_case"] == "SR-13.1"
    assert _route(OTP, issue_type=None)["use_case"] == "SR-13.1"


def test_w1_01_reads_the_issue_type_and_may_hand_over_to_inc_26_1():
    w101 = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.149.1"  # TADS-68600 INC-06.1 OCR image-type
    auth = json.loads((ROOT / "services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")
                      .read_text("utf-8"))
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == "1.149.1"
    steps = {s["id"]: s for s in w101["definition"]["steps"]}
    s07a = steps["s07a_project_key"]
    assert s07a["skill_ref"] == {"skill_id": "ams_use_case_route", "version": "1.5.0"}  # #2724: 1.4.0 = 1.3.0 + column image
    row = s07a["inputs"]["rows"][0]
    assert (row["issue_type"], row["variants"]) == ("${s01a_jira_get_issue.issuetype || ''}",
                                                    "${table.ams_use_case_variants}")
    dispatch = steps["s07c_action"]["params"]
    assert WF in dispatch["allowed_targets"] and len(dispatch["allowed_targets"]) == len(set(dispatch["allowed_targets"]))
    me = next(w for w in load_pack("ams-w2-order-payment-investigation")["workflows"] if w["id"] == WF)
    assert me["status"] == "published"
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))  # else refused at run time
    assert {n for n, i in declared.items() if i.get("required")} <= passed


def test_the_w1_01_golden_has_the_three_ticket_types():
    cases = {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}
    want = {
        "route_inc261_tads_incident_otp_no_monitor_fields_only": ("Incident", UC, WF),
        "route_inc261_tads_incident_otp_ams_monitor_hands_to_inc_26_1": ("Incident", UC, WF),
        "route_inc261_tads_support_request_otp_stays_sr131": ("Support Request", "SR-13.1", "wf_ams_sr_13_1"),
        "route_inc261_vads_incident_otp_stays_sr131": ("Incident", "SR-13.1", "wf_ams_sr_13_1"),
    }
    for cid, (itype, uc, wf) in want.items():
        c = cases[cid]
        d = c["expect"]["decisions"]
        assert c["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]["issuetype"] == itype
        assert (d["outputs.s07a_project_key.rows_derived.0.use_case"],
                d["outputs.s07b_route.rows_mapped.0.workflow_id"]) == (uc, wf)
