"""WF-HR-12e ``wf_hr_12e`` — điều chỉnh lương BHXH.

Spec ``docs/specs/hr-12e-bhxh-salary-adjustment.html``. The fifth fragment of the H6 BHXH worker
``hr-h6-social-insurance``; HR-12a (``test_hr_bhxh_decrease_pack.py``) owns the fake-engine run
and the shared mapping / lookup steps.

Pinned (red when the property breaks):
  * R-1: s01 reads aegis ``lc-inside-hr.getSalaryChangeEmployees(currentDate)`` (read, L0) with
    the form's run date untouched; the 403 FORBIDDEN stops the run at the source;
  * R-2 (B OQ-4): every row the tool returns is in the file, N1 = N2 and N2 null included;
  * R-3 / R-4: Y = AE = the 1st of month N, Z = month N, month N = the month before the run
    date (16/11/2026 ⇒ 10/2026, 16/01/2027 ⇒ 12/2026, 01/03/2026 ⇒ 02/2026) — the run date
    reaches every row through the canonical one-row-table lookup (s05k + s05r), no engine change;
  * R-5 / R-6: AC "DC", M = N1, N = N2, AF / AG from the rate (32 ⇒ 1, 0,5 ⇒ 6);
  * R-8: one reason per missing field in BO, "; " joined, the row kept;
  * R-11: the approval card names month N, the people and the rows with a reason in BO;
  * the shared steps are HR-12a's byte for byte (s02a only reads the other source);
  * name, tenant, chat-only trigger, form, intents disjoint from the other BHXH workflows.
"""
from __future__ import annotations

import copy
import io
import json
from datetime import datetime

import pytest

from services.tests._golden_fake_engine import MODEL_KINDS, PACKS, compiled_definition
from services.tests.test_hr_bhxh_decrease_pack import (
    AEGIS, GOLDEN, MARKER, WF as WF_A, _pack, _records, _run,
)
from services.tests.test_hr_bhxh_increase_pack import FORBIDDEN_MESSAGE, ISO_DAY

WF = "wf_hr_12e"
NAME = "HR-12e - Điều chỉnh lương BHXH"
TOOL = "getSalaryChangeEmployees"
SKILL = ("mcp_lc_inside_hr_get_salary_change_employees", "1.0.0")
#: s01 as written: the tenant picks its Inside server (hr-12-fptshop-tenant R-3); SKILL
#: is what long_chau binds it to.
SOURCE = "mcp_${tenant.hr_inside}_get_salary_change_employees"
S01 = "s01_list_salary_change"
TEMPLATE = GOLDEN / "files" / "d02lt-salary-adjust-marked-template.xlsx"
TEMPLATE_INPUT = "bhxh_salary_template"
SHEET = "Điều chỉnh lương - BHXH"
#: Steps HR-12e shares with HR-12a unchanged (s02a differs only by its source step).
SHARED = ("s02m_ward_region_table", "s02j_job_title_table", "s02t_address_table",
          "s02b_rate_code", "s03_ward_region", "s04_address", "s06b_ward_note")
STEPS = [S01, *SHARED[:3], "s02a_job_title", *SHARED[3:6], "s05k_run_key", "s05r_run_date",
         "s05_derive", "s06_check", "s06b_ward_note", "s06c_error_count", "s06d_month_n",
         "s07_select", "s08_fill", "s09_approval"]
MONTH, JANUARY, MARCH = ("hsa_month_10_every_row_kept",
                         "hsa_run_in_january_month_12_of_previous_year",
                         "hsa_run_on_first_of_march_month_02")
REASONS = {
    "thieu_so_so_bhxh": "Thiếu số sổ BHXH", "thieu_ngay_sinh": "Thiếu hoặc sai ngày sinh",
    "thieu_cccd": "Thiếu số CCCD", "thieu_muc_luong_thang_n": "Thiếu mức lương tháng N",
    "ty_le_ngoai_danh_muc": "Tỷ lệ đóng không thuộc 32% hoặc 0,5%",
    "khong_tra_duoc_ma_phuong": "Không tra được mã phường trong bảng vùng bảo hiểm"}


def _wf(wf_id: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _rows(records: dict, case: str) -> dict[str, dict]:
    out = records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]
    return {r["ma_nv"]: r for r in out}


def _run_12e(tmp_path, golden):
    return _run(tmp_path, golden, "long_chau", template=TEMPLATE, template_input=TEMPLATE_INPUT)


@pytest.fixture(scope="module")
def golden_records(tmp_path_factory):
    path = tmp_path_factory.mktemp("hr12e")
    code, scores, _ = _run_12e(path, GOLDEN / f"{WF}.jsonl")
    return code, scores, _records(path)


# ── shape ────────────────────────────────────────────────────────────────────

def test_the_workflow_is_hr_12e_of_the_bhxh_worker_in_both_tenants_chat_only():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == (
        "1.0.1", "published", WF)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}
    assert wf["source_ref"] == "docs/specs/hr-12e-bhxh-salary-adjustment.html"
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert wf["data_classes"] == ["employee_personal_data", "social_insurance"]
    assert pack["worker"]["worker_id"] == "wk_hr_h6" and pack["pack_version"] == "1.6.0"
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop", "long_chau"]  # #2540 R-1
    assert f"workflow:{WF}" in pack["intent_labels"]
    assert wf["description"].startswith("Điều chỉnh lương BHXH")
    assert _steps()["s09_approval"]["payload"]["summary"].startswith("Điều chỉnh lương BHXH")


def test_the_run_form_is_one_iso_run_date_and_two_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    # #1847: the two stored files side by side on the 2-column form, the run date last,
    # prefilled with today (the form resolves the ``D`` default; the run sends a real date).
    assert list(inputs) == [TEMPLATE_INPUT, "bhxh_mapping", "run_date"]
    run_date = inputs["run_date"]
    assert (run_date["type"], run_date["required"], run_date["pattern"]) == ("date", True, ISO_DAY)
    assert run_date["default"] == {"relative": "D"}
    assert run_date["label"] == "Ngày chạy" and "tháng N = 10/2026" in run_date["note"]
    for name in (TEMPLATE_INPUT, "bhxh_mapping"):
        assert inputs[name]["type"] == "file" and inputs[name]["stored"] is True
    a_mapping = next(i for i in _wf(WF_A)["definition"]["inputs"] if i["name"] == "bhxh_mapping")
    assert inputs["bhxh_mapping"] == a_mapping  # the same saved mapping workbook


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
    assert all("điều chỉnh" in t or "lương" in t for t in e["examples"])
    assert not any("báo tăng" in t or "báo giảm" in t for t in e["examples"])
    for other in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_08"):
        theirs = _wf(other)["intent"]
        assert not set(e["examples"]) & set(theirs["examples"]), other
        assert not set(e["examples"]) & set(theirs["negative_examples"]), other
    for other in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d"):  # each is a 12e negative
        assert set(e["negative_examples"]) & set(_wf(other)["intent"]["examples"]), other


# ── the source (R-1) ─────────────────────────────────────────────────────────

def test_s01_sends_the_run_date_untouched_as_current_date():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    step = _steps()[S01]
    assert step["skill_ref"] == {"skill_id": SOURCE, "version": SKILL[1]}  # bound per tenant
    assert step["params"] == {"run_date": "${run_date}"}
    [call] = [s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
              if s.get("activity") == "mcp_call"]
    assert (call["inputs"]["server"], call["inputs"]["tool"]) == (AEGIS, TOOL)
    assert call["inputs"]["arguments"] == {"currentDate": "${run_date}"}
    tool = next(t for t in mock.load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert set(call["inputs"]["arguments"]) == set(tool["input_schema"]["required"])
    assert tool["fixture_by_argument"] == "currentDate"
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    assert (entry["mcp_server"], entry["tools"], entry["delegation_level"]) == (AEGIS, [TOOL], "L0")
    assert trial(mock, entry) == gate_signature(entry["spec"])


def test_the_mock_publishes_the_aegis_tool_on_the_wire_with_one_current_date():
    """aegis tools.yaml (working tree 2026-11-05): one required ``currentDate``; the mock adds
    only ``additionalProperties: false``; the description carries Inside's 403 sentence."""
    from tools import mcp_mock

    wire = next(t for t in mcp_mock.wire_tools(AEGIS) if t["name"] == TOOL)
    assert wire["inputSchema"] == {
        "type": "object", "required": ["currentDate"], "additionalProperties": False,
        "properties": {"currentDate": {
            "type": "string", "description": "Ngày tham chiếu, YYYY-MM-DD, ví dụ 2026-11-16"}}}
    assert wire["description"].startswith("Liệt kê nhân viên Long Châu thay đổi lương vị trí")
    assert FORBIDDEN_MESSAGE in wire["description"] and "positionSalaryN2" in wire["description"]

def test_the_lc_inside_hr_server_and_rate_table_are_declared_identically_by_every_fragment():
    """The finisher refuses two different declarations of one server or table."""
    frags = [json.loads((PACKS / "authoring" / "fragments" / f"{w}.json").read_text("utf-8"))
             for w in (WF_A, "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", WF)]
    assert all(f["mcp_servers"] == frags[0]["mcp_servers"] for f in frags)
    assert all(f.get("tables", frags[0]["tables"]) == frags[0]["tables"] for f in frags)
    assert "tables" in frags[-1]  # 12e reads the rate table s02b uses
    assert TOOL in frags[-1]["mcp_servers"][0]["allow_tools"]


# ── the boundary with 12a ───────────────────────────────────────────────────

def test_the_shared_steps_are_12as_byte_for_byte():
    a, e = _steps(WF_A), _steps()
    for sid in SHARED:
        assert e[sid] == a[sid], sid
    a_job = json.loads(json.dumps(a["s02a_job_title"]).replace("s01_list_resigned", S01))
    assert e["s02a_job_title"] == a_job
    a_derive, e_derive = (copy.deepcopy(s["s05_derive"]["params"]["derivations"]) for s in (a, e))
    by_as = {d["as"]: d["expr"] for d in e_derive}
    for d in a_derive:  # the HR rules both files share are written once, the same way
        if d["as"] in ("vung_bhxh", "ngay_sinh", "nu", "chuc_danh", "quoc_tich", "dan_toc"):
            assert by_as[d["as"]] == d["expr"], d["as"]


def test_the_run_date_reaches_every_row_through_a_one_row_table_lookup():
    """R-3: no engine change — a constant key column + ``table_lookup`` against the literal
    one-row table ``[{khoa_ky: "1", run_date: ${run_date}}]`` puts the form's date on each row."""
    steps = _steps()
    key, lookup = steps["s05k_run_key"], steps["s05r_run_date"]
    assert key["skill_ref"] == {"skill_id": "column_derive", "version": "1.0.1"}
    assert key["params"]["derivations"] == [{"as": "khoa_ky", "expr": "'1'"}]
    assert lookup["skill_ref"] == {"skill_id": "table_lookup", "version": "1.0.0"}
    assert lookup["inputs"]["reference"] == [{"khoa_ky": "1", "run_date": "${run_date}"}]
    assert lookup["params"] == {"left_on": ["khoa_ky"], "right_on": ["khoa_ky"]}
    derive = steps["s05_derive"]
    assert derive["inputs"]["rows"] == "${s05r_run_date.rows_mapped}"
    assert derive["params"]["column_formats"]["run_date"] == "yyyy-MM-dd"


def test_the_checks_name_every_r8_reason_into_column_bo():
    params = _steps()["s06_check"]["params"]
    assert params["reason_column"] == "ghi_chu"
    assert {c["id"]: c["reason"] for c in params["checks"]} == REASONS
    assert all(c["severity"] == "error" for c in params["checks"])


def test_the_selected_fields_are_exactly_the_template_markers():
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATE)[SHEET]
    markers = {c.column_letter: MARKER.match(str(c.value)).group(1)
               for c in ws[7] if c.value and MARKER.match(str(c.value))}
    fields = [c["as"] for c in _steps()["s07_select"]["params"]["columns"]]
    assert sorted(fields) == sorted(markers.values()) and len(fields) == 24
    assert (markers["Y"], markers["Z"], markers["AE"], markers["BO"]) == (
        "hieu_luc_tu_ngay", "hieu_luc_tu_thang", "ngay_ky_qd", "ghi_chu")
    assert (markers["M"], markers["N"]) == ("tien_luong_n", "tien_luong_n1")
    assert ws["BO2"].value == "Ghi chú lỗi"
    assert all(ws.cell(r, c).value in (None, "") for r in range(8, 12) for c in range(1, 68))


# ── the golden on the fake engine (real ops, real mock contract) ─────────────

def test_the_golden_names_synthetic_pii_clean_files():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


def test_the_golden_passes_every_r8_gate_in_long_chau(golden_records):
    code, scores, _ = golden_records
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run_12e(tmp_path, GOLDEN / f"{WF}_broken.jsonl")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_month_n_is_the_month_before_the_run_date(golden_records):
    """R-3 / R-4: Y = AE = 01 of month N, Z = month N; across a year and on the 1st."""
    records = golden_records[2]
    expected = {MONTH: ("01/10/2026", "10/2026"), JANUARY: ("01/12/2026", "12/2026"),
                MARCH: ("01/02/2026", "02/2026")}
    for case, (day, month) in expected.items():
        rows = _rows(records, case)
        assert rows, case
        for r in rows.values():
            assert (r["hieu_luc_tu_ngay"], r["ngay_ky_qd"], r["hieu_luc_tu_thang"]) == (
                day, day, month), (case, r["ma_nv"])
            assert r["phuong_an"] == "DC"


def test_every_row_the_tool_returns_is_in_the_file(golden_records):
    """R-2 (B OQ-4): rows in = rows out; N1 = N2 (0613) and N2 null (0619) carry no reason."""
    records = golden_records[2]
    for case in (MONTH, JANUARY, MARCH):
        out = records[case]["run"]["outputs"]
        assert out[S01]["totalEmployee"] == len(_rows(records, case))
        assert out["s08_fill"]["report"]["row_count"] == len(_rows(records, case))
    rows = _rows(records, MONTH)
    assert len(rows) == 14
    assert (rows["NV-MOCK-0613"]["tien_luong_n"], rows["NV-MOCK-0613"]["tien_luong_n1"]) == (
        7000000, 7000000)
    assert rows["NV-MOCK-0613"]["ghi_chu"] == rows["NV-MOCK-0619"]["ghi_chu"] == ""
    assert rows["NV-MOCK-0619"]["tien_luong_n1"] is None


def test_salary_rate_and_object_follow_the_inside_row(golden_records):
    """R-5 / R-6: M = N1, N = N2; 32PT ⇒ 32 / 1; 05PT and 5PT ⇒ 0,5 / 6."""
    rows = _rows(golden_records[2], MONTH)
    assert [(rows[c]["tien_luong_n"], rows[c]["tien_luong_n1"]) for c in (
        "NV-MOCK-0611", "NV-MOCK-0612")] == [(5330000, 4330000), (6000000, 5500000)]
    assert [(rows[c]["ty_le"], rows[c]["doi_tuong"]) for c in (
        "NV-MOCK-0611", "NV-MOCK-0612", "NV-MOCK-0619")] == [(32, 1), (0.5, 6), (0.5, 6)]
    assert rows["NV-MOCK-0611"]["nu"] == "X" and rows["NV-MOCK-0612"]["nu"] == ""
    assert (rows["NV-MOCK-0611"]["quoc_tich"], rows["NV-MOCK-0611"]["dan_toc"]) == ("VN", "01")


def test_each_r8_reason_lands_in_bo_and_the_row_stays(golden_records):
    rows = _rows(golden_records[2], MONTH)
    ward = "Không tra được mã phường {} trong bảng vùng bảo hiểm"
    expected = {
        "NV-MOCK-0614": REASONS["thieu_so_so_bhxh"], "NV-MOCK-0615": REASONS["thieu_so_so_bhxh"],
        "NV-MOCK-0616": REASONS["thieu_ngay_sinh"], "NV-MOCK-0617": REASONS["thieu_cccd"],
        "NV-MOCK-0618": REASONS["thieu_muc_luong_thang_n"],
        "NV-MOCK-0620": REASONS["ty_le_ngoai_danh_muc"],
        "NV-MOCK-0621": REASONS["ty_le_ngoai_danh_muc"],
        "NV-MOCK-0622": ward.format("99999"), "NV-MOCK-0623": ward.format("(trống)")}
    for code, reason in expected.items():
        assert rows[code]["ghi_chu"] == reason, code
    assert rows["NV-MOCK-0624"]["ghi_chu"] == "; ".join([
        REASONS["thieu_so_so_bhxh"], REASONS["thieu_ngay_sinh"], REASONS["thieu_cccd"],
        REASONS["thieu_muc_luong_thang_n"], REASONS["ty_le_ngoai_danh_muc"], ward.format("99999")])
    assert (rows["NV-MOCK-0620"]["ty_le"], rows["NV-MOCK-0620"]["doi_tuong"]) == (None, None)
    assert rows["NV-MOCK-0622"]["ma_vung"] is None
    assert rows["NV-MOCK-0611"]["ghi_chu"] == ""


def test_the_approval_card_names_month_n_people_and_error_rows(golden_records):
    """R-11: the card HR reads names month N, the number of people and of rows with a reason
    in BO — counted by the library ``rule_check_summary`` / ``table_totals``, never by hand."""
    from services.runtime.specs.text_render import render_text

    summary = _steps()["s09_approval"]["payload"]["summary"]
    expected = {MONTH: ("tháng 10/2026", "14 người, 10 dòng"),
                JANUARY: ("tháng 12/2026", "1 người, 0 dòng"),
                MARCH: ("tháng 02/2026", "1 người, 0 dòng")}
    for case, (month, counts) in expected.items():
        text = render_text(summary, {"run_date": "d", **golden_records[2][case]["run"]["outputs"]})
        assert month in text and counts in text, (case, text)

def test_the_filled_sheet_has_real_dates_text_ids_and_numbers(golden_records):
    """The frame s08 delivers fills the marked template: Y and AE real Excel dates, Z the
    month, C / F / AI text, M / N numbers, reasons in BO, every flagged row kept."""
    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.report_delivery.template_marker import fill_marker_template

    report = golden_records[2][MONTH]["run"]["outputs"]["s08_fill"]["report"]
    assert report["deliverables"][0]["filename"] == "d02-lt-salary-adjustment.xlsx"
    filled = fill_marker_template(pd.DataFrame(report["frame"]), TEMPLATE.read_bytes(),
                                  sheet=SHEET)
    assert filled.rows == 14
    ws = load_workbook(io.BytesIO(filled.content))[SHEET]
    at = {ws.cell(r, 1).value: r for r in range(7, 21)}
    assert len(at) == 14
    first = at["NV-MOCK-0611"]
    assert (ws[f"Y{first}"].value, ws[f"AE{first}"].value) == (datetime(2026, 10, 1),) * 2
    assert ws[f"Z{first}"].value in ("10/2026", datetime(2026, 10, 1))
    assert (ws[f"C{first}"].value, ws[f"F{first}"].value) == ("BHXH-MOCK-0611", "00990611")
    assert isinstance(ws[f"AI{first}"].value, str) and ws[f"AI{first}"].value.startswith("99")
    assert (ws[f"M{first}"].value, ws[f"N{first}"].value) == (5330000, 4330000)
    assert (ws[f"AC{first}"].value, ws[f"AF{first}"].value, ws[f"AG{first}"].value) == (
        "DC", 32, 1)
    assert ws[f"BO{first}"].value in (None, "")
    assert ws[f"BO{at['NV-MOCK-0617']}"].value == REASONS["thieu_cccd"]
    assert ws[f"C{at['NV-MOCK-0614']}"].value in (None, "")


# ── a run that stops: the 403 (a failed run has no conclusion to evidence) ───

def _adhoc(tmp_path, case_id: str, mock: dict, decisions: dict):
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = json.loads(lines[1])
    case["id"], case["mock"] = case_id, mock
    case["expect"]["decisions"] = decisions
    files = tmp_path / "files"  # the runner reads fixture_file beside the golden
    files.mkdir()
    for name in ("hr12-bhxh-mapping-synthetic.xlsx", TEMPLATE.name):
        (files / name).write_bytes((GOLDEN / "files" / name).read_bytes())
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text(f"{lines[0]}\n{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    _code, scores, _ = _run_12e(tmp_path, golden)
    assert scores["cases"][0]["failed_fields"] == [], scores["cases"][0]
    run = _records(tmp_path)[case_id]["run"]
    return run, {s["step_id"]: s["status"] for s in run["steps"]}


def test_inside_403_stops_the_run_at_the_source_never_an_empty_list(tmp_path):
    """R-1: a caller without the HR right on Inside gets 403 FORBIDDEN; the ONE canonical
    reader turns it into a step error, so s01 fails with the Inside message and nothing
    downstream runs (an empty list would be an empty D02-LT, silently wrong)."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert json.loads(tool["fixtures"]["__forbidden__"]["$tool_error"].split("response: ", 1)[1]
                      ) == {"error": "FORBIDDEN", "message": FORBIDDEN_MESSAGE}
    run, steps = _adhoc(
        tmp_path, "hsa_inside_forbidden",
        {"fixtures": {AEGIS: {f"{AEGIS}.{TOOL}": "__forbidden__"}}},
        {f"calls.{AEGIS}.{TOOL}": 1, "run.status": "failed", "writes": 0})
    assert run["status"] == "failed" and steps[S01] == "failed"
    assert FORBIDDEN_MESSAGE in run["error"] and "status: 403" in run["error"]
    assert not {"s05_derive", "s06_check", "s07_select", "s08_fill", "s09_approval"} & set(steps)
