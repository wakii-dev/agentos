"""WF-HR-12d ``wf_hr_12d`` — tăng BHXH do nghỉ thai sản đi làm lại.

Spec ``docs/specs/hr-12d-bhxh-increase-maternity-return.html`` (B duyệt 2026-11-03). The fourth
fragment of the H6 BHXH worker ``hr-h6-social-insurance``; HR-12c (``test_hr_bhxh_increase_pack.py``)
owns the shared steps and the helper that compares them, HR-12a the fake-engine run.

Pinned (red when the property breaks):
  * R-1 / R-12: s01 reads aegis ``lc-inside-hr.getMaternityEndEmployees(fromDate, toDate)`` (read,
    L0), the mock answers the 21-field ``EmployeeMaternityEndDto`` and the 403 stops the run;
  * R-2: the form dates reach the tool untouched (no day shift), the window is the mock key;
  * R-3 / R-4: X = AD = ``maternityEndDate`` + 1 (dd/MM/yyyy, real Excel dates), Y its month;
  * R-5: AB TL ⇔ ``dualInsuranceFlag`` true, else ON (v9 #2002; null ⇒ ON + warn note);
  * R-6: unreadable date ⇒ X, AD empty + reason, row kept; a column with no readable date at
    all fails the run loud;
  * R-11: no sổ BHXH ⇒ C empty, "Thiếu số sổ BHXH" (12c: no reason); AC and AG always
    empty in both (#1842);
  * R-10: every step but s01 and s05x is 12c's (``assert_shared_steps_equal``);
  * R-7 / R-8 / R-9: worker, tenant, trigger, form, intents, ``health_data``, no model step.
"""
from __future__ import annotations

import io
import json
from datetime import datetime

import pytest

from services.tests._golden_fake_engine import MODEL_KINDS, PACKS, compiled_definition
from services.tests.test_hr_bhxh_decrease_pack import AEGIS, GOLDEN, WF as WF_A, _pack, _records, _run
from services.tests.test_hr_bhxh_increase_pack import (
    FORBIDDEN_MESSAGE, ISO_DAY, PRIVATE_STEPS, SHEET, STEP_ORDER, TEMPLATE,
    VARIANT_COLUMNS, WF as WF_C, assert_shared_steps_equal,
)

WF = "wf_hr_12d"
NAME = "HR-12d - Tăng BHXH do nghỉ thai sản đi làm lại"
TOOL = "getMaternityEndEmployees"
SKILL = ("mcp_lc_inside_hr_get_maternity_end_employees", "1.0.0")
#: s01 as written: the tenant picks its Inside server (hr-12-fptshop-tenant R-3); SKILL
#: is what long_chau binds it to.
SOURCE = "mcp_${tenant.hr_maternity}_get_maternity_end_employees"
S01 = "s01_list_maternity_return"
PLUS_ONE = "dt_text(dt_add_days(maternityEndDate, 1), 'dd/MM/yyyy')"
#: aegis tools.yaml @ a435a8a6 ``getMaternityEndEmployees`` — description verbatim (folded).
DESCRIPTION = (
    "Liệt kê nhân viên Long Châu hết nghỉ thai sản (maternityEndDate, dd/MM/yyyy) trong khoảng "
    "fromDate..toDate. Mỗi dòng: mã nhân viên, tên, ngày hết thai sản, ngày sinh, giới tính, số "
    "CCCD, mã và mức BHXH, dualInsuranceFlag, mã và tên chức danh, mã và địa chỉ cửa hàng "
    "(không có tên cửa hàng), vùng, lương vị trí, địa chỉ và phường thường trú, số điện thoại. "
    "Trả totalEmployee và data. Truyền cả hai ngày; dùng khoảng ngắn (một vài tháng). Dữ liệu "
    "cá nhân nhạy cảm: chỉ đưa vào câu trả lời đúng trường người dùng hỏi, không liệt kê CCCD, "
    "số điện thoại hay lương khi không được yêu cầu. Lỗi 403 "
    '{"error":"FORBIDDEN","message":"User không có quyền xem dữ liệu này."}: người đang hỏi '
    "không có quyền HR trên Inside. Báo lại đúng như vậy cho người dùng; không gọi lại với "
    "khoảng ngày khác.")
#: ``EmployeeMaternityEndDto`` (aegis a435a8a6): 21 nullable fields, no shopOrganName.
FIELDS = {
    "employeeCode", "employeeName", "maternityEndDate", "socialInsuranceCode", "dateOfBirth",
    "gender", "idCardNumber", "jobCode", "jobName", "shopOrganCode", "shopOrganAddress",
    "wardCode", "boFoFlag", "regionCode", "regionName", "positionSalary", "socialInsuranceRate",
    "dualInsuranceFlag", "permanentAddress", "permanentWard", "phoneNumber1"}
WINDOWS = {"2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"}
MONTH, NOVEMBER, DECEMBER = ("hbi_mr_month_10_error_rows",
                             "hbi_mr_end_of_november_is_first_of_december",
                             "hbi_mr_31_12_goes_to_january_bo_dual")
JAN_2027, EDGES = "hbi_mr_window_starting_2027_01_01", "hbi_mr_date_edges_leap_and_month_swap"


def _wf(wf_id: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _rows(records: dict, case: str) -> dict[str, dict]:
    out = records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]
    return {r["ma_nv"]: r for r in out}


@pytest.fixture(scope="module")
def golden_records(tmp_path_factory):
    path = tmp_path_factory.mktemp("hr12d")
    code, scores, _ = _run(path, GOLDEN / f"{WF}.jsonl", "long_chau", template=TEMPLATE)
    return code, scores, _records(path)


# ── shape (R-7, R-8, R-9) ────────────────────────────────────────────────────

def test_the_workflow_is_hr_12d_of_the_bhxh_worker_in_both_tenants_chat_only():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == (
        "1.1.0", "published", WF)  # 1.1.0: AB TL / ON like 12c v8 (#2002)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}
    assert wf["source_ref"] == "docs/specs/hr-12d-bhxh-increase-maternity-return.html"
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert pack["worker"]["worker_id"] == "wk_hr_h6" and pack["pack_version"] == "1.6.0"
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop", "long_chau"]  # #2540 R-1
    assert f"workflow:{WF}" in pack["intent_labels"]


def test_the_run_form_is_two_iso_date_pickers_and_two_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert list(inputs) == ["from_date", "to_date", "bhxh_template", "bhxh_mapping"]
    for name in ("from_date", "to_date"):
        assert inputs[name]["type"] == "date" and inputs[name]["required"] is True
        assert inputs[name]["pattern"] == ISO_DAY
        assert "hết nghỉ thai sản" in inputs[name]["label"]
    for name in ("bhxh_template", "bhxh_mapping"):
        assert inputs[name]["type"] == "file" and inputs[name]["stored"] is True


def test_health_data_is_declared_and_no_step_is_a_model_and_nothing_is_written():
    wf = _wf()
    assert "health_data" in wf["data_classes"]  # R-9: maternity status (Nghị định 13/2023)
    compiled = compiled_definition(_pack(), WF, "long_chau")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert {s["inputs"]["compiled_effects"] for s in calls} == {"read"}
    assert compiled["steps"][-1]["type"] == "approval"


def test_the_intents_do_not_overlap_with_the_other_bhxh_workflows():
    c = _wf()["intent"]
    assert len(c["examples"]) >= 8 and len(c["negative_examples"]) >= 3
    assert all("tăng" in t and ("thai sản" in t or "đi làm lại" in t) for t in c["examples"])
    assert not any("giảm" in t or "ký hợp đồng" in t or "nghỉ việc" in t for t in c["examples"])
    for other in (WF_A, "wf_hr_12b", WF_C, "wf_hr_08"):
        assert not set(c["examples"]) & set(_wf(other)["intent"]["examples"]), other
    for other in ("wf_hr_12b", WF_C):  # R-8: the 12b / 12c side too
        assert set(c["examples"]) & set(_wf(other)["intent"]["negative_examples"]), other
    assert set(c["negative_examples"]) & set(_wf("wf_hr_12b")["intent"]["examples"])
    assert set(c["negative_examples"]) & set(_wf(WF_C)["intent"]["examples"])


# ── the source (R-1, R-2, R-12) ─────────────────────────────────────────────

def test_s01_reads_the_maternity_end_tool_with_the_form_dates_untouched():
    """R-1 / R-2: ``${from_date}`` / ``${to_date}`` reach aegis as ``fromDate`` / ``toDate``
    with no arithmetic on the way (a one-day shift would change the mock key and the rows)."""
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    step = _steps()[S01]
    assert step["skill_ref"] == {"skill_id": SOURCE, "version": SKILL[1]}  # bound per tenant
    assert step["params"] == {"from_date": "${from_date}", "to_date": "${to_date}"}
    [call] = [s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
              if s.get("activity") == "mcp_call"]
    assert (call["inputs"]["server"], call["inputs"]["tool"], call["inputs"]["compiled_effects"]) \
        == (AEGIS, TOOL, "read")
    assert call["inputs"]["arguments"] == {"fromDate": "${from_date}", "toDate": "${to_date}"}
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    assert (entry["mcp_server"], entry["tools"], entry["delegation_level"]) == (AEGIS, [TOOL], "L0")
    assert trial(mock, entry) == gate_signature(entry["spec"])


def test_the_lc_inside_hr_server_is_declared_identically_by_every_fragment():
    """The finisher refuses two different declarations of one server (fragment rule)."""
    blocks = [json.loads((PACKS / "authoring" / "fragments" / f"{w}.json").read_text("utf-8"))
              ["mcp_servers"] for w in (WF_A, "wf_hr_12b", WF_C, WF, "wf_hr_12e")]
    assert all(b == blocks[0] for b in blocks)
    assert {"getResignedEmployees", "getMaternityLeaveEmployees", "getFirstContractEmployees",
            TOOL, "getSalaryChangeEmployees"} == set(blocks[3][0]["allow_tools"])


def test_the_mock_publishes_the_aegis_tool_verbatim_on_the_wire():
    """aegis tools.yaml @ a435a8a6: name, description, args; the mock adds only
    ``additionalProperties: false`` (a misspelt argument fails on the mock)."""
    from tools import mcp_mock

    wire = next(t for t in mcp_mock.wire_tools("lc-inside-hr") if t["name"] == TOOL)
    assert wire == {"name": TOOL, "description": DESCRIPTION, "inputSchema": {
        "type": "object", "required": ["fromDate", "toDate"], "additionalProperties": False,
        "properties": {
            "fromDate": {"type": "string",
                         "description": "Ngày đầu khoảng, YYYY-MM-DD, ví dụ 2026-10-01"},
            "toDate": {"type": "string",
                       "description": "Ngày cuối khoảng, YYYY-MM-DD, ví dụ 2026-10-31"}}}}


def test_the_mock_answers_the_21_field_dto_for_every_window():
    """Every canned answer valid against the platform contract, keyed by ``fromDate``; the
    rows carry exactly the 21 keys (no ``contractSignDate``, no ``shopOrganName``); no toDate ⇒
    refused; the PII-shaped values are the fake ``*-MOCK-*`` / 009905xx / 090****5xx ones."""
    import jsonschema

    from tools import mcp_mock

    tool = next(t for t in mcp_mock.load_fixture("lc-inside-hr")["tools"] if t["name"] == TOOL)
    assert (tool["effects"], tool["delegation_level"], tool["idempotency"]) == ("read", "L0", "none")
    assert set(tool["output_schema"]["properties"]["data"]["items"]["required"]) == FIELDS
    assert (tool["fixture_by_argument"], set(tool["fixture_overrides"])) == ("fromDate", WINDOWS)
    for day in ("2026-08-15", *WINDOWS):
        answer = mcp_mock.resolve_output("lc-inside-hr", TOOL,
                                         {"fromDate": day, "toDate": "2027-12-31"})
        jsonschema.validate(answer, tool["output_schema"])
        assert answer["totalEmployee"] == len(answer["data"]) > 0, day
        assert all(set(r) == FIELDS for r in answer["data"]), day
        assert all(r["employeeCode"].startswith("NV-MOCK-05") for r in answer["data"])
    with pytest.raises(jsonschema.ValidationError):
        mcp_mock.validate_arguments("lc-inside-hr", TOOL, {"fromDate": "2026-10-01"})
    assert "dualInsuranceFlag" in json.dumps(tool["fixture_overrides"]["2026-10-01"])


# ── the boundary with 12c (R-10) ─────────────────────────────────────────────

def test_the_shared_steps_are_12cs_byte_for_byte_and_the_two_private_ones_differ():
    definition = _wf()["definition"]
    assert_shared_steps_equal(definition, S01)
    ids = [s["id"] for s in definition["steps"]]
    assert ids == [S01, *STEP_ORDER[1:]]
    assert _steps(WF_C)[PRIVATE_STEPS[0]] != _steps()[S01]
    for sid in PRIVATE_STEPS[1:]:  # s05x; s07 / s08 since 12c v10 (ma_shop, #2633)
        assert _steps(WF_C)[sid] != _steps()[sid], sid


def test_the_variant_step_makes_the_boundary_columns_from_maternity_end_date():
    """R-3 / R-4 / R-11: X = AD = end + 1 (parsed date, not text), AC and AG null (#1842),
    the book-number check switched on."""
    variant = _steps()["s05x_variant"]
    assert variant["depends_on"] == ["s04_address"]
    assert variant["params"]["column_formats"] == {"maternityEndDate": "dd/MM/yyyy"}
    by_as = {d["as"]: d["expr"] for d in variant["params"]["derivations"]}
    assert list(by_as) == list(VARIANT_COLUMNS)
    assert by_as == {
        "hieu_luc_tu_ngay": PLUS_ONE, "ngay_ky_qd": PLUS_ONE, "so_qd": "null",
        "chua_co_so": "null",
        "phuong_an": "'TL' if dualInsuranceFlag == true else 'ON'",
        "bat_buoc_so_so_bhxh": "true"}
    assert "contractSignDate" not in json.dumps(_wf()["definition"], ensure_ascii=False)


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
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}_broken.jsonl", "long_chau", template=TEMPLATE)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_x_and_ad_are_the_end_date_plus_one_and_y_is_the_month_of_x(golden_records):
    """R-2 / R-3 / R-4: the day after the end date — 31/10 ⇒ 01/11 (Y 11/2026), 30/11 ⇒ 01/12,
    31/12 ⇒ 01/01/2027, 28/02/2027 ⇒ 01/03, leap 28/02/2028 ⇒ 29/02, 03/04 ⇒ 04/04 (a
    day/month swap would give 03/05)."""
    records = golden_records[2]
    expected = {
        MONTH: {"NV-MOCK-0511": "02/10/2026", "NV-MOCK-0512": "01/11/2026",
                "NV-MOCK-0513": "06/10/2026"},
        NOVEMBER: {"NV-MOCK-0531": "01/12/2026", "NV-MOCK-0532": "02/11/2026"},
        DECEMBER: {"NV-MOCK-0541": "01/01/2027"},
        JAN_2027: {"NV-MOCK-0551": "02/01/2027"},
        EDGES: {"NV-MOCK-0561": "01/03/2027", "NV-MOCK-0562": "29/02/2028",
                "NV-MOCK-0563": "04/04/2026"}}
    for case, days in expected.items():
        rows = _rows(records, case)
        for code, day in days.items():
            assert rows[code]["hieu_luc_tu_ngay"] == rows[code]["ngay_ky_qd"] == day, code
            assert rows[code]["hieu_luc_tu_thang"] == day[3:], code


def test_the_window_is_the_form_window_nobody_is_in_two_windows(golden_records):
    """R-2: an employee whose leave ends on 31/10 is in the October file and not in November's;
    the window that starts on 01/01/2027 is asked as 2027-01-01 (not shifted back a day)."""
    records = golden_records[2]
    october, november = set(_rows(records, MONTH)), set(_rows(records, NOVEMBER))
    assert "NV-MOCK-0512" in october and "NV-MOCK-0512" not in november  # ends 31/10
    assert "NV-MOCK-0531" in november and "NV-MOCK-0531" not in october  # ends 30/11
    assert set(_rows(records, JAN_2027)) == {"NV-MOCK-0551"}  # a shifted key gives NV-MOCK-0501
    for case in (MONTH, NOVEMBER, DECEMBER, JAN_2027, EDGES):
        assert records[case]["run"]["outputs"]["s01_list_maternity_return"]["totalEmployee"] \
            == len(_rows(records, case))


def test_ab_follows_the_dual_flag_and_ae_af_follow_ab(golden_records):
    """R-5 (v9): TL (0,5 / 6) only for a true flag; false ⇒ ON (32 / 1); null ⇒ ON + a warn note."""
    rows = _rows(golden_records[2], MONTH)
    assert [(rows[c]["phuong_an"], rows[c]["ty_le"], rows[c]["doi_tuong"]) for c in (
        "NV-MOCK-0511", "NV-MOCK-0512", "NV-MOCK-0514", "NV-MOCK-0516")] == [
        ("ON", 32, 1), ("TL", 0.5, 6), ("ON", 32, 1), ("TL", 0.5, 6)]
    assert rows["NV-MOCK-0514"]["ghi_chu"].split("; ")[1] == "Chưa có cờ đóng BHXH 2 nơi, tạm để ON"
    assert {r["phuong_an"] for case in (MONTH, NOVEMBER, DECEMBER, EDGES)
            for r in _rows(golden_records[2], case).values()} == {"ON", "TL"}  # never TM (v9)


def test_a_missing_book_number_is_a_reason_and_ag_stays_empty(golden_records):
    """R-11 (12d differs from 12c): empty or null sổ ⇒ C empty, AG empty, the row stays, BN
    leads with "Thiếu số sổ BHXH"; a row with a sổ has neither the reason nor AG."""
    rows = _rows(golden_records[2], MONTH)
    assert rows["NV-MOCK-0514"]["so_so_bhxh"] == "" and rows["NV-MOCK-0515"]["so_so_bhxh"] is None
    assert rows["NV-MOCK-0515"]["ghi_chu"] == "Thiếu số sổ BHXH; Thiếu mức lương"  # "; " joined
    assert rows["NV-MOCK-0514"]["ghi_chu"].startswith("Thiếu số sổ BHXH; ")
    for code in ("NV-MOCK-0514", "NV-MOCK-0515"):
        assert rows[code]["chua_co_so"] is None
    assert all(r["chua_co_so"] is None for case in (MONTH, NOVEMBER, DECEMBER, JAN_2027, EDGES)
               for r in _rows(golden_records[2], case).values())
    assert all(r["ghi_chu"] == "" for c, r in rows.items() if c in (
        "NV-MOCK-0511", "NV-MOCK-0512", "NV-MOCK-0513"))  # the clean rows


def test_an_unreadable_date_leaves_x_and_ad_empty_with_a_reason_and_keeps_the_row(golden_records):
    """R-6: null, "" and "2026-10-31" (wrong format) in an otherwise readable column ⇒ X, AD, Y
    empty, the reason names column X, the row is still in the file; rows in = rows out."""
    rows = _rows(golden_records[2], MONTH)
    assert len(rows) == 12
    for code in ("NV-MOCK-0520", "NV-MOCK-0521", "NV-MOCK-0522"):
        r = rows[code]
        assert (r["hieu_luc_tu_ngay"], r["ngay_ky_qd"], r["hieu_luc_tu_thang"]) == ("", "", "")
        assert r["ghi_chu"].startswith("Không đọc được ngày hiệu lực (cột X)")
    #: B 2026-11-03: AD = X, so the shared check of 12c adds its own sentence; it is the ONE
    #: neutral sentence of the shared step, identical for 12c and 12d (no "ngày ký HĐLĐ").
    assert rows["NV-MOCK-0520"]["ghi_chu"] == (
        "Không đọc được ngày hiệu lực (cột X); Không đọc được ngày hiệu lực")
    assert not any("HĐLĐ đầu tiên" in r["ghi_chu"] for r in rows.values())


def test_the_filled_sheet_leaves_ac_ag_empty_and_keeps_every_flagged_row(golden_records):
    """R-4 / R-11 / #1842: the frame s08 delivers fills the marked template — X and AD real
    Excel dates, Y text, AC and AG empty on every row, C empty for a missing sổ, reasons in BN."""
    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.report_delivery.template_marker import fill_marker_template

    report = golden_records[2][MONTH]["run"]["outputs"]["s08_fill"]["report"]
    frame = report["frame"]
    assert report["deliverables"][0]["filename"] == "d02-lt-increase-maternity-return.xlsx"
    assert len(frame) == 12
    assert all(r["so_qd"] is None and r["chua_co_so"] is None for r in frame)
    filled = fill_marker_template(pd.DataFrame(frame), TEMPLATE.read_bytes(), sheet=SHEET)
    assert filled.rows == 12 and filled.warnings == ()
    ws = load_workbook(io.BytesIO(filled.content))[SHEET]
    at = {ws.cell(r, 1).value: r for r in range(7, 19)}
    first, second = at["NV-MOCK-0511"], at["NV-MOCK-0512"]
    assert (ws[f"X{first}"].value, ws[f"AD{first}"].value) == (datetime(2026, 10, 2),) * 2
    assert (ws[f"X{second}"].value, ws[f"AD{second}"].value) == (datetime(2026, 11, 1),) * 2
    assert (ws[f"Y{second}"].value, ws[f"AB{second}"].value, ws[f"AE{second}"].value,
            ws[f"AC{second}"].value) == ("11/2026", "TL", 0.5, None)
    assert (ws[f"AM{first}"].value, ws[f"AN{first}"].value, ws[f"AK{first}"].value) == (
        "VN", "01", "99")
    assert ws[f"L{first}"].value == "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ"
    assert (ws[f"F{first}"].value, ws[f"AU{first}"].value) == ("00990511", "090****511")
    assert (ws[f"AQ{second}"].value, ws[f"AS{second}"].value) == ("09102", "09102")
    assert ws[f"C{at['NV-MOCK-0514']}"].value in (None, "")
    assert ws[f"AG{at['NV-MOCK-0514']}"].value is None
    assert ws[f"BN{at['NV-MOCK-0514']}"].value.startswith("Thiếu số sổ BHXH; ")
    assert ws[f"BN{at['NV-MOCK-0519']}"].value == "Thiếu số điện thoại"
    assert ws[f"X{at['NV-MOCK-0520']}"].value in (None, "")
    assert ws[f"BN{first}"].value in (None, "")
    assert all(ws[f"AC{r}"].value is None and ws[f"AG{r}"].value is None for r in at.values())


# ── runs that stop (R-6, R-12): the golden case, changed ─────────────────────

def _adhoc(tmp_path, case_id: str, from_date: str, mock: dict, decisions: dict):
    """The first golden case with another window / mock / expectation, run on the fake engine."""
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = json.loads(lines[1])
    case["id"], case["mock"] = case_id, mock
    case["trigger"]["inputs"]["from_date"] = from_date
    case["expect"]["decisions"] = decisions
    files = tmp_path / "files"  # the runner reads fixture_file beside the golden
    files.mkdir()
    for name in ("hr12-bhxh-mapping-synthetic.xlsx", TEMPLATE.name):
        (files / name).write_bytes((GOLDEN / "files" / name).read_bytes())
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text(f"{lines[0]}\n{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    code, scores, _ = _run(tmp_path, golden, "long_chau", template=TEMPLATE)
    assert scores["cases"][0]["failed_fields"] == [], scores["cases"][0]
    run = _records(tmp_path)[case_id]["run"]
    return run, {s["step_id"]: s["status"] for s in run["steps"]}


def test_a_column_with_no_readable_date_at_all_fails_the_run_loud(tmp_path):
    """R-6 fail-loud: the window whose only non-blank value is a wrongly formatted date stops at
    s05x with the date format named — no guess, no empty D02-LT. This is the engine's shared
    wrong-format guard (``column_derive``, R-7 of derive-date-format); blank/null-only columns
    and mixed columns do NOT stop (rows kept, X/AD empty). B 2026-11-03 asked to degrade this
    case too, which needs a generic engine change: not done (spec Pass 5)."""
    run, steps = _adhoc(tmp_path, "hbi_mr_no_readable_date", "2026-09-01", {"fixtures": {}},
                        {f"calls.{AEGIS}.{TOOL}": 1, "run.status": "failed", "writes": 0})
    assert steps["s05x_variant"] == "failed" and "dd/MM/yyyy" in run["error"]
    assert "maternityEndDate" in run["error"]
    assert not {"s05_derive", "s07_select", "s08_fill", "s09_approval"} & set(steps)


def test_inside_403_stops_the_run_at_the_source_never_an_empty_list(tmp_path):
    """R-12 (aegis a435a8a6): a caller without the HR right on Inside gets 403 FORBIDDEN. The
    ONE canonical reader (``mcp_aegis_result.tool_error_hook``: not_permitted /
    upstream_forbidden) turns it into a step error, so s01 fails with the Inside message and
    nothing downstream runs; an empty list would mean an empty D02-LT, silently wrong."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert json.loads(tool["fixtures"]["__forbidden__"]["$tool_error"].split("response: ", 1)[1]
                      ) == {"error": "FORBIDDEN", "message": FORBIDDEN_MESSAGE}
    assert not tool["output_schema"].get("x-agentos-absent-on")  # a 403 is never "no rows"
    run, steps = _adhoc(
        tmp_path, "hbi_mr_inside_forbidden", "2026-10-01",
        {"fixtures": {AEGIS: {f"{AEGIS}.{TOOL}": "__forbidden__"}}},
        {f"calls.{AEGIS}.{TOOL}": 1, "run.status": "failed", "writes": 0})
    assert run["status"] == "failed" and steps[S01] == "failed"
    assert FORBIDDEN_MESSAGE in run["error"] and "status: 403" in run["error"]
    assert not {"s05_derive", "s06_check", "s07_select", "s08_fill", "s09_approval"} & set(steps)
    assert "s07_select" not in (run.get("outputs") or {})
