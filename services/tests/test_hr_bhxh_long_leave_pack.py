"""WF-HR-12f ``wf_hr_12f`` — giảm BHXH nghỉ ốm / nghỉ không lương.

Spec ``docs/specs/hr-12f-bhxh-decrease-long-leave.html``. The sixth fragment of the H6 BHXH worker
``hr-h6-social-insurance``; HR-12a (``test_hr_bhxh_decrease_pack.py``) owns the fake-engine run and
the shared mapping / lookup steps, HR-12e (``test_hr_bhxh_salary_adjust_pack.py``) the one-row
table that carries a run input into an expression.

Pinned (red when the property breaks):
  * R-1: s01 reads aegis ``lc-hr-long-leave.getLongLeaveEmployees(month, year)`` (read, L0) with the
    form's two integers untouched; the 403 FORBIDDEN stops the run at the source;
  * R-2: every row the tool returns is in the file (rows in = rows out), no threshold filter;
  * R-3 / R-4: Z = leaveFrom, AD = Z, AA = the run month MM/yyyy (zero-padded, from the form, not
    from the leave date), AB = OF (ODS) / KL (OKL) / blank + reason, AG and AC / AF / AH blank;
  * R-5 / R-6: the shared lookups and the rate decode are HR-12a's byte for byte;
  * R-7: nine reasons joined by "; " into AJ, the row kept — CCCD blank vs not 12 digits;
  * R-8: the filled sheet is "Giảm BHXH", data from row 7, real dates / text ids / numbers;
  * R-9 / R-10: name, tenant, chat-only trigger, form; the approval card names month, people, rows;
  * R-11: 403 stops at s01, never an empty list.
"""
from __future__ import annotations

import copy
import io
import json
from datetime import datetime

import pytest

from services.tests._golden_fake_engine import MODEL_KINDS, PACKS, compiled_definition
from services.tests.test_hr_bhxh_decrease_pack import (
    GOLDEN, MARKER, WF as WF_A, _pack, _records, _run,
)
from services.tests.test_hr_bhxh_increase_pack import FORBIDDEN_MESSAGE

WF = "wf_hr_12f"
NAME = "HR-12f - Giảm BHXH nghỉ ốm / không lương"
AEGIS = "lc-hr-long-leave"  # own aegis server (health data [pii, phi]; aegis MR !348, GitLab #2401)
TOOL = "getLongLeaveEmployees"
SKILL = ("mcp_lc_hr_long_leave_get_long_leave_employees", "1.0.0")
#: s01 as written: the tenant picks its Inside server (hr-12-fptshop-tenant R-3); SKILL
#: is what long_chau binds it to.
SOURCE = "mcp_${tenant.hr_long_leave}_get_long_leave_employees"
S01 = "s01_list_long_leave"
TEMPLATE = GOLDEN / "files" / "d02lt-decrease-long-leave-marked-template.xlsx"
SHEET = "Giảm BHXH"
#: Steps HR-12f shares with HR-12a unchanged (s02a differs only by its source step).
SHARED = ("s02m_ward_region_table", "s02j_job_title_table", "s02t_address_table",
          "s02b_rate_code", "s03_ward_region", "s04_address", "s06b_ward_note")
STEPS = [S01, *SHARED[:3], "s02a_job_title", *SHARED[3:6], "s05k_run_key", "s05r_run_period",
         "s05_derive", "s06_check", "s06b_ward_note", "s06c_error_count", "s07_select",
         "s08_fill", "s09_approval"]
M11, M12, JAN, M9, REJECT = ("hdl_month_11_every_row_kept", "hdl_month_12_of_the_year",
                             "hdl_january_of_next_year", "hdl_month_9_default_row",
                             "hdl_rejected_by_hr")
LENGTH = "Số CCCD không đủ 12 số"
REASONS = {
    "thieu_so_so_bhxh": "Thiếu số sổ BHXH", "thieu_ngay_sinh": "Thiếu hoặc sai ngày sinh",
    "thieu_cccd": "Thiếu số CCCD", "cccd_khong_du_12_so": LENGTH,
    "thieu_muc_luong": "Thiếu mức lương", "thieu_ngay_bat_dau_nghi": "Thiếu ngày bắt đầu nghỉ",
    "loai_nghi_ngoai_danh_muc": "Loại nghỉ không thuộc ODS/OKL",
    "ty_le_ngoai_danh_muc": "Tỷ lệ đóng không thuộc 32% hoặc 0,5%",
    "khong_tra_duoc_ma_phuong": "Không tra được mã phường trong bảng vùng bảo hiểm"}
WARD = "Không tra được mã phường {} trong bảng vùng bảo hiểm"


def _wf(wf_id: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _rows(records: dict, case: str) -> dict[str, dict]:
    out = records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]
    return {r["ma_nv"]: r for r in out}


def _run_12f(tmp_path, golden):
    return _run(tmp_path, golden, "long_chau", template=TEMPLATE, template_input="bhxh_template")


@pytest.fixture(scope="module")
def golden_records(tmp_path_factory):
    path = tmp_path_factory.mktemp("hr12f")
    code, scores, _ = _run_12f(path, GOLDEN / f"{WF}.jsonl")
    return code, scores, _records(path)


# ── shape ────────────────────────────────────────────────────────────────────

def test_the_workflow_is_hr_12f_of_the_bhxh_worker_in_both_tenants_chat_only():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == (
        "1.0.2", "published", WF)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}
    assert wf["source_ref"] == "docs/specs/hr-12f-bhxh-decrease-long-leave.html"
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    # ODS sick leave is health data (NĐ 13/2023), as 12b / 12d declare; the RAI record says so too
    assert wf["data_classes"] == ["employee_personal_data", "social_insurance", "health_data"]
    assert pack["worker"]["worker_id"] == "wk_hr_h6" and pack["pack_version"] == "1.6.0"
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop", "long_chau"]  # #2540 R-1
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert _steps()["s09_approval"]["payload"]["summary"].startswith(
        "Giảm BHXH nghỉ ốm / không lương")


def test_the_run_form_is_two_integers_and_two_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert list(inputs) == ["bhxh_template", "bhxh_mapping", "run_month", "run_year"]
    month, year = inputs["run_month"], inputs["run_year"]
    # the integer type is the one the run door types (run_param_check.typed_run_inputs)
    assert (month["type"], month["required"], month["min"], month["max"]) == (
        "integer", True, 1, 12)
    assert (year["type"], year["required"]) == ("integer", True)
    assert month["label"] == "Tháng" and year["label"] == "Năm"
    for name in ("bhxh_template", "bhxh_mapping"):
        assert inputs[name]["type"] == "file" and inputs[name]["stored"] is True
    a_inputs = {i["name"]: i for i in _wf(WF_A)["definition"]["inputs"]}
    assert inputs["bhxh_mapping"] == a_inputs["bhxh_mapping"]  # the same saved mapping workbook
    assert inputs["bhxh_template"] == a_inputs["bhxh_template"]  # the same saved D02-LT


def test_no_step_is_a_model_one_read_call_and_approval_last():
    compiled = compiled_definition(_pack(), WF, "long_chau")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert [(s["inputs"]["tool"], s["inputs"]["compiled_effects"]) for s in calls] == [
        (TOOL, "read")]
    assert compiled["steps"][-1]["type"] == "approval"
    assert [s["id"] for s in _wf()["definition"]["steps"]] == STEPS


def test_the_intents_do_not_overlap_with_the_other_bhxh_workflows():
    e = _wf()["intent"]
    assert len(e["examples"]) >= 8 and len(e["negative_examples"]) >= 3
    assert all("nghỉ ốm" in t or "nghỉ không lương" in t for t in e["examples"])
    for other in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e", "wf_hr_08"):
        theirs = _wf(other)["intent"]
        assert not set(e["examples"]) & set(theirs["examples"]), other
        assert not set(e["examples"]) & set(theirs["negative_examples"]), other
    for other in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e"):  # each is a negative
        assert set(e["negative_examples"]) & set(_wf(other)["intent"]["examples"]), other


# ── the source (R-1) ─────────────────────────────────────────────────────────

def test_s01_sends_the_form_month_and_year_as_integers_to_the_tool():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    step = _steps()[S01]
    assert step["skill_ref"] == {"skill_id": SOURCE, "version": SKILL[1]}  # bound per tenant
    assert step["params"] == {"run_month": "${run_month}", "run_year": "${run_year}"}
    [call] = [s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
              if s.get("activity") == "mcp_call"]
    assert (call["inputs"]["server"], call["inputs"]["tool"]) == (AEGIS, TOOL)
    assert call["inputs"]["arguments"] == {"month": "${run_month}", "year": "${run_year}"}
    tool = next(t for t in mock.load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert set(call["inputs"]["arguments"]) == set(tool["input_schema"]["required"])
    assert tool["fixture_by_argument"] == ["month", "year"]
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    assert (entry["mcp_server"], entry["tools"], entry["delegation_level"]) == (AEGIS, [TOOL], "L0")
    assert trial(mock, entry) == gate_signature(entry["spec"])


def test_the_mock_publishes_the_tool_on_the_wire_with_month_and_year():
    from tools import mcp_mock

    wire = next(t for t in mcp_mock.wire_tools(AEGIS) if t["name"] == TOOL)
    assert wire["inputSchema"]["required"] == ["month", "year"]
    assert wire["inputSchema"]["additionalProperties"] is False
    assert {k: v["type"] for k, v in wire["inputSchema"]["properties"].items()} == {
        "month": "integer", "year": "integer"}
    assert FORBIDDEN_MESSAGE in wire["description"] and "nghỉ ốm dài ngày" in wire["description"]


def test_the_servers_and_rate_table_are_declared_consistently_by_every_fragment():
    """The finisher refuses two different declarations of one server or table. 12a..12e declare
    the same lc-inside-hr block (without getLongLeaveEmployees, which moved out); 12f declares
    its own server lc-hr-long-leave with that one tool, and its FPT Shop twin ict-hr-long-leave
    (hr-12-fptshop-tenant R-3)."""
    frags = [json.loads((PACKS / "authoring" / "fragments" / f"{w}.json").read_text("utf-8"))
             for w in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e", WF)]
    assert all(f["mcp_servers"] == frags[0]["mcp_servers"] for f in frags[:-1])
    assert TOOL not in frags[0]["mcp_servers"][0]["allow_tools"]
    assert all(f.get("tables", frags[0]["tables"]) == frags[0]["tables"] for f in frags)
    assert "tables" in frags[-1]
    own = frags[-1]["mcp_servers"]
    assert [(m["server_key"], m["allow_tools"], m["transport"], m["token_strategy"],
             m["delegation_level"]) for m in own] == [
        (AEGIS, [TOOL], "aegis", "user", "L0"), ("ict-hr-long-leave", [TOOL], "aegis", "user", "L0")]
    assert own[0]["base_url"] == f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}"
    assert AEGIS not in {m["server_key"] for m in frags[0]["mcp_servers"]}


# ── the boundary with 12a ───────────────────────────────────────────────────

def test_the_shared_steps_are_12as_byte_for_byte():
    a, f = _steps(WF_A), _steps()
    for sid in SHARED:
        assert f[sid] == a[sid], sid
    a_job = json.loads(json.dumps(a["s02a_job_title"]).replace("s01_list_resigned", S01))
    assert f["s02a_job_title"] == a_job
    a_derive, f_derive = (copy.deepcopy(s["s05_derive"]["params"]["derivations"]) for s in (a, f))
    by_as = {d["as"]: d["expr"] for d in f_derive}
    for d in a_derive:  # the HR rules both files share are written once, the same way
        if d["as"] in ("vung_bhxh", "ngay_sinh", "nu", "chuc_danh", "ngay_ky_qd"):
            assert by_as[d["as"]] == d["expr"], d["as"]


def test_the_run_month_and_year_reach_every_row_through_a_one_row_table_lookup():
    """No engine change: a constant key column + ``table_lookup`` against the literal one-row
    table ``[{khoa_ky: "1", run_month, run_year}]`` puts the form's two integers on each row."""
    steps = _steps()
    key, lookup = steps["s05k_run_key"], steps["s05r_run_period"]
    assert key["skill_ref"] == {"skill_id": "column_derive", "version": "1.0.1"}
    assert key["params"]["derivations"] == [{"as": "khoa_ky", "expr": "'1'"}]
    assert lookup["skill_ref"] == {"skill_id": "table_lookup", "version": "1.0.0"}
    assert lookup["inputs"]["reference"] == [
        {"khoa_ky": "1", "run_month": "${run_month}", "run_year": "${run_year}"}]
    assert lookup["params"] == {"left_on": ["khoa_ky"], "right_on": ["khoa_ky"]}
    assert steps["s05_derive"]["inputs"]["rows"] == "${s05r_run_period.rows_mapped}"


def test_the_checks_name_every_reason_into_column_aj():
    params = _steps()["s06_check"]["params"]
    assert params["reason_column"] == "ghi_chu"
    assert {c["id"]: c["reason"] for c in params["checks"]} == REASONS
    assert [c["id"] for c in params["checks"]] == list(REASONS)  # the order AJ joins them in
    assert all(c["severity"] == "error" for c in params["checks"])


def test_the_selected_fields_are_exactly_the_template_markers_and_ag_is_not_one():
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATE)[SHEET]
    markers = {c.column_letter: MARKER.match(str(c.value)).group(1)
               for c in ws[7] if c.value and MARKER.match(str(c.value))}
    fields = [c["as"] for c in _steps()["s07_select"]["params"]["columns"]]
    assert sorted(fields) == sorted(markers.values()) and len(fields) == 16
    assert (markers["Z"], markers["AA"], markers["AB"], markers["AD"], markers["AJ"]) == (
        "ket_thuc_dong", "den_thang", "phuong_an", "ngay_ky_qd", "ghi_chu")
    for blank in ("X", "Y", "AC", "AF", "AG", "AH"):  # R-4: never marked, never filled
        assert blank not in markers
    assert "ly_do" not in fields
    assert all(ws.cell(r, c).value in (None, "") for r in range(8, 12) for c in range(1, 37))


# ── the golden on the fake engine (real ops, real mock contract) ─────────────

def test_the_golden_names_synthetic_pii_clean_files():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


def test_the_golden_passes_every_gate_in_long_chau(golden_records):
    code, scores, _ = golden_records
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run_12f(tmp_path, GOLDEN / f"{WF}_broken.jsonl")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_the_month_of_the_form_is_column_aa_zero_padded_not_the_leave_date(golden_records):
    """R-4: AA = MM/yyyy of the form's month and year — 1 ⇒ 01/2027, 9 ⇒ 09/2026, 11, 12 —
    while Z = the leave start (02/01/2027 sits in AA 01/2027, 05/11/2026 in 11/2026)."""
    records = golden_records[2]
    expected = {M11: "11/2026", M12: "12/2026", JAN: "01/2027", M9: "09/2026"}
    for case, month in expected.items():
        rows = _rows(records, case)
        assert rows, case
        assert {r["den_thang"] for r in rows.values()} == {month}, case
    assert _rows(records, JAN)["NV-MOCK-0731"]["ket_thuc_dong"] == "02/01/2027"
    assert _rows(records, M9)["NV-MOCK-0701"]["ket_thuc_dong"] == "01/11/2026"  # not the form month
    assert _rows(records, M11)["NV-MOCK-0702"]["ket_thuc_dong"] == "05/11/2026"


def test_month_and_year_reach_the_mock_and_come_back_as_that_months_rows(golden_records):
    """One value end to end: the form's (month, year) keys the mock (month|year) and the
    month's own rows come back — 12|2026 ⇒ NV-MOCK-0721 dated 01/12/2026, 1|2027 ⇒ 0731."""
    records = golden_records[2]
    assert list(_rows(records, M12)) == ["NV-MOCK-0721"]
    assert _rows(records, M12)["NV-MOCK-0721"]["ket_thuc_dong"] == "01/12/2026"
    assert list(_rows(records, JAN)) == ["NV-MOCK-0731"]
    assert len(_rows(records, M11)) == 12


def test_every_row_the_tool_returns_is_in_the_file(golden_records):
    """R-2: rows in = rows out, no threshold filter and no ODS + OKL merge."""
    records = golden_records[2]
    for case in (M11, M12, JAN, M9):
        out = records[case]["run"]["outputs"]
        assert out[S01]["totalEmployee"] == len(_rows(records, case))
        assert out["s08_fill"]["report"]["row_count"] == len(_rows(records, case))
    assert records[REJECT]["run"]["outputs"][S01]["totalEmployee"] == 12


def test_leave_type_decides_the_plan_and_the_rate_the_group(golden_records):
    """R-4 / R-6: ODS ⇒ OF, OKL ⇒ KL, any other code ⇒ blank; 32PT ⇒ 32, 05PT ⇒ 0,5, 0PT ⇒ none."""
    rows = _rows(golden_records[2], M11)
    assert [(rows[c]["phuong_an"], rows[c]["ty_le"], rows[c]["nu"]) for c in (
        "NV-MOCK-0701", "NV-MOCK-0702")] == [("OF", 32, "X"), ("KL", 0.5, "")]
    assert (rows["NV-MOCK-0701"]["ket_thuc_dong"], rows["NV-MOCK-0701"]["ngay_ky_qd"]) == (
        "01/11/2026",) * 2  # AD = Z
    assert rows["NV-MOCK-0702"]["ngay_ky_qd"] == rows["NV-MOCK-0702"]["ket_thuc_dong"]
    assert rows["NV-MOCK-0703"]["phuong_an"] == "" and rows["NV-MOCK-0710"]["ty_le"] is None
    assert rows["NV-MOCK-0701"]["tien_luong"] == 5330000
    assert rows["NV-MOCK-0701"]["chuc_danh"] == "Nhân sự khám sàng lọc, Vùng 2"
    assert rows["NV-MOCK-0701"]["ma_vung"] == "99000002"


def test_each_reason_lands_in_aj_the_row_stays_and_the_reasons_join(golden_records):
    rows = _rows(golden_records[2], M11)
    expected = {  # every mock CCCD is short, so each row carries LENGTH first (or after its own)
        "NV-MOCK-0701": LENGTH, "NV-MOCK-0702": LENGTH,
        "NV-MOCK-0703": f"{LENGTH}; {REASONS['loai_nghi_ngoai_danh_muc']}",
        "NV-MOCK-0704": f"{LENGTH}; {REASONS['thieu_ngay_bat_dau_nghi']}",
        "NV-MOCK-0705": f"{REASONS['thieu_so_so_bhxh']}; {LENGTH}",
        "NV-MOCK-0706": f"{REASONS['thieu_so_so_bhxh']}; {LENGTH}",
        "NV-MOCK-0707": f"{REASONS['thieu_ngay_sinh']}; {LENGTH}",
        "NV-MOCK-0708": LENGTH,  # 7 digits
        "NV-MOCK-0709": f"{LENGTH}; {REASONS['thieu_muc_luong']}",
        "NV-MOCK-0710": f"{LENGTH}; {REASONS['ty_le_ngoai_danh_muc']}",
        "NV-MOCK-0711": f"{LENGTH}; {WARD.format('99999')}"}
    for code, reason in expected.items():
        assert rows[code]["ghi_chu"] == reason, code
    assert rows["NV-MOCK-0712"]["ghi_chu"] == "; ".join([  # CCCD null ⇒ "Thiếu", not LENGTH
        REASONS["thieu_so_so_bhxh"], REASONS["thieu_ngay_sinh"], REASONS["thieu_cccd"],
        REASONS["thieu_muc_luong"], REASONS["thieu_ngay_bat_dau_nghi"],
        REASONS["loai_nghi_ngoai_danh_muc"], REASONS["ty_le_ngoai_danh_muc"], WARD.format("99999")])
    assert (rows["NV-MOCK-0705"]["so_so_bhxh"], rows["NV-MOCK-0709"]["tien_luong"]) == (None, None)
    assert rows["NV-MOCK-0711"]["ma_vung"] is None and rows["NV-MOCK-0704"]["ket_thuc_dong"] == ""


def test_the_approval_card_names_month_people_and_error_rows(golden_records):
    """R-10: the card HR reads names the run month/year, the people and the rows with a reason
    in AJ — counted by the library ``rule_check_summary``, never by hand."""
    from services.runtime.specs.text_render import render_text

    summary = _steps()["s09_approval"]["payload"]["summary"]
    expected = {M11: ("tháng 11/2026", "12 người, 12 dòng"), M12: ("tháng 12/2026", "1 người, 1 dòng"),
                JAN: ("tháng 1/2027", "1 người, 1 dòng")}
    for case, (month, counts) in expected.items():
        run = golden_records[2][case]["run"]
        text = render_text(summary, {**run["outputs"], "run_month": int(month.split()[1].split("/")[0]),
                                     "run_year": int(month[-4:])})
        assert month in text and counts in text, (case, text)


def test_the_filled_sheet_has_real_dates_text_ids_numbers_and_blank_columns(golden_records):
    """R-8: sheet 'Giảm BHXH', data from row 7, Z and AD real Excel dates, C / F / AI text,
    M a number, the reasons in AJ, every flagged row kept, X / Y / AC / AF / AG / AH empty."""
    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.report_delivery.template_marker import fill_marker_template

    report = golden_records[2][M11]["run"]["outputs"]["s08_fill"]["report"]
    assert report["deliverables"][0]["filename"] == "d02-lt-decrease-long-leave.xlsx"
    filled = fill_marker_template(pd.DataFrame(report["frame"]), TEMPLATE.read_bytes(),
                                  sheet=SHEET)
    assert filled.rows == 12
    wb = load_workbook(io.BytesIO(filled.content))
    assert wb.sheetnames == [SHEET]
    ws = wb[SHEET]
    assert ws["A6"].value is None and ws["B6"].value == "CT03"  # HR header rows untouched
    at = {ws.cell(r, 1).value: r for r in range(7, 19)}
    assert len(at) == 12 and min(at.values()) == 7
    first, second, short = at["NV-MOCK-0701"], at["NV-MOCK-0702"], at["NV-MOCK-0704"]
    assert (ws[f"Z{first}"].value, ws[f"AD{first}"].value) == (datetime(2026, 11, 1),) * 2
    assert ws[f"Z{second}"].value == ws[f"AD{second}"].value == datetime(2026, 11, 5)
    assert ws[f"AA{first}"].value == datetime(2026, 11, 1)  # R-8: a month cell (mm/yyyy marker)
    assert ws[f"AA{first}"].number_format == "mm/yyyy"
    assert (ws[f"C{first}"].value, ws[f"F{first}"].value) == ("BHXH-MOCK-0701", "00990701")
    assert isinstance(ws[f"AI{first}"].value, str) and ws[f"AI{first}"].value.startswith("99")
    assert ws[f"M{first}"].value == 5330000
    assert (ws[f"AB{first}"].value, ws[f"AB{second}"].value) == ("OF", "KL")
    assert (ws[f"AE{first}"].value, ws[f"AE{second}"].value) == (32, 0.5)
    assert ws[f"AJ{first}"].value == LENGTH
    assert ws[f"Z{short}"].value in (None, "") and ws[f"AD{short}"].value in (None, "")
    for row in at.values():  # the columns the pack never fills stay truly empty
        for col in ("H", "X", "Y", "AC", "AF", "AG", "AH"):
            assert ws[f"{col}{row}"].value in (None, ""), (col, row)


# ── runs built for one property ──────────────────────────────────────────────

def _adhoc(tmp_path, case_id: str, *, month: int = 11, year: int = 2026, mock: dict | None = None,
           decisions: dict | None = None, patch=None):
    """One case of the golden, run on the fake engine; ``patch(rows)`` edits what the mock
    returns (applied to the mock's own answer, so the output schema still gates it)."""
    import tools.mcp_mock as mock_mod

    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = json.loads(lines[1])
    case["id"], case["mock"] = case_id, mock or {"fixtures": {}}
    case["trigger"]["inputs"].update(run_month=month, run_year=year)
    case["expect"]["decisions"] = decisions or {"run.status": "succeeded", "writes": 0}
    files = tmp_path / "files"  # the runner reads fixture_file beside the golden
    files.mkdir()
    for name in ("hr12-bhxh-mapping-synthetic.xlsx", TEMPLATE.name):
        (files / name).write_bytes((GOLDEN / "files" / name).read_bytes())
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text(f"{lines[0]}\n{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    original = mock_mod.run_call
    with pytest.MonkeyPatch.context() as mp:
        if patch:
            def wrapped(*args, **kwargs):
                result = original(*args, **kwargs)
                out = copy.deepcopy(result.output)
                patch(out["data"])
                return type(result)(**{**vars(result), "output": out}) if hasattr(
                    result, "__dict__") else result._replace(output=out)
            mp.setattr(mock_mod, "run_call", wrapped)
        _code, scores, _ = _run_12f(tmp_path, golden)
    assert scores["cases"][0]["failed_fields"] == [], scores["cases"][0]
    run = _records(tmp_path)[case_id]["run"]
    return run, {s["step_id"]: s["status"] for s in run["steps"]}


def test_a_twelve_digit_cccd_is_clean_and_any_other_length_is_flagged(tmp_path):
    """R-7 (B F-09). The mock PII test bans 9+ digit runs, so the 12-digit values are made at
    run time, on the mock's own answer: 0701 = 12 digits ⇒ clean; 0702 = 13 digits ⇒ flagged;
    0703 = 11 digits ⇒ flagged; 0708 = 12 characters, one not a digit ⇒ flagged; the card then
    counts 11 of 12 rows."""
    from services.runtime.specs.text_render import render_text

    def widen(rows):
        by = {r["employeeCode"]: r for r in rows}
        by["NV-MOCK-0701"]["idCardNumber"] = "0099070" + "12345"
        by["NV-MOCK-0702"]["idCardNumber"] = "0099070" + "123456"
        by["NV-MOCK-0703"]["idCardNumber"] = "0099070" + "1234"
        by["NV-MOCK-0708"]["idCardNumber"] = "0099070" + "1234A"

    run, steps = _adhoc(tmp_path, "hdl_twelve_digits", patch=widen)
    assert steps["s09_approval"] == "succeeded"
    rows = _rows({"c": {"run": run}}, "c")
    assert (rows["NV-MOCK-0701"]["cccd"], rows["NV-MOCK-0701"]["ghi_chu"]) == ("0099070" + "12345", "")
    assert rows["NV-MOCK-0702"]["ghi_chu"] == LENGTH and rows["NV-MOCK-0703"]["ghi_chu"].startswith(
        LENGTH)
    assert rows["NV-MOCK-0708"]["ghi_chu"] == LENGTH  # twelve characters are not twelve digits
    summary = _steps()["s09_approval"]["payload"]["summary"]
    text = render_text(summary, {**run["outputs"], "run_month": 11, "run_year": 2026})
    assert "12 người, 11 dòng" in text  # 0701 clean; 0702 / 0703 flagged; the rest short too


def test_inside_403_stops_the_run_at_the_source_never_an_empty_list(tmp_path):
    """R-11: a caller without the HR right on Inside gets 403 FORBIDDEN; the ONE canonical
    reader turns it into a step error, so s01 fails with the Inside message and nothing
    downstream runs (an empty list would be an empty D02-LT, silently wrong)."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert json.loads(tool["fixtures"]["__forbidden__"]["$tool_error"].split("response: ", 1)[1]
                      ) == {"error": "FORBIDDEN", "message": FORBIDDEN_MESSAGE}
    run, steps = _adhoc(
        tmp_path, "hdl_inside_forbidden",
        mock={"fixtures": {AEGIS: {f"{AEGIS}.{TOOL}": "__forbidden__"}}},
        decisions={f"calls.{AEGIS}.{TOOL}": 1, "run.status": "failed", "writes": 0})
    assert run["status"] == "failed" and steps[S01] == "failed"
    assert FORBIDDEN_MESSAGE in run["error"] and "status: 403" in run["error"]
    assert not {"s05_derive", "s06_check", "s07_select", "s08_fill", "s09_approval"} & set(steps)


def test_a_month_without_rows_fails_loud_at_the_fill_and_never_reaches_hr(tmp_path):
    """No row for the month (2/2026): the generic fill refuses an empty frame (no marker has a
    column) — the run FAILS at s08, no file, no approval card. Fail-loud, not a silent empty
    D02-LT; the message is the engine's (the same as every D02-LT fragment), not 12f's."""
    run, steps = _adhoc(tmp_path, "hdl_no_rows", month=2,
                        decisions={"run.status": "succeeded", "writes": 0})
    assert run["status"] == "failed" and steps[S01] == "succeeded" and steps["s08_fill"] == "failed"
    assert "s09_approval" not in steps and "Giảm BHXH" in run["error"]


def test_hr_rejecting_the_file_ends_the_run_without_a_delivered_file(golden_records):
    """R-10: the card is HR's gate — a rejection ends the run (outcome rejected); the file is
    never handed on, the pack has no write tool to hand anything to the BHXH software."""
    run = golden_records[2][REJECT]["run"]
    assert run["status"] == "succeeded" and run["outcome"] == "rejected"
    assert [(a["step_id"], a["status"]) for a in run["approvals"]] == [("s09_approval", "rejected")]
    assert run["steps"][-1]["step_id"] == "s09_approval"
