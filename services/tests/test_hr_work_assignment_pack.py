"""WF-HR-16 ``wf_hr_16`` — Quyết định phân công công việc TTTC (pack ``hr-h9-work-assignment-decision``).

Spec ``docs/specs/hr-16-work-assignment-decision.html`` (B duyệt 2026-11-07, GitLab #1930).
The fake engine runs the golden through the REAL runner, scorer and interpreter (tools answered
by the aegis mock catalog); the .docx files are rendered by the REAL ``template_docx_fill``.

Pinned (red when the property breaks):
  * R-1: s01 reads aegis ``lc-inside-hr.getCoreEmployeesByShopChange(date)`` (read, L0);
  * R-2 / R-9: one .docx per shop named ``QDPC_<shopCode>_<ddMMyyyy>.docx``, cells filled;
  * R-3 / R-4 / R-6 / R-7: scope lookup, shop name, Bác sĩ trưởng substitution, row order;
  * R-5 / R-8 / R-11: the "Cảnh báo theo shop" table; a shop missing from the mapping gets no file;
  * R-10 / R-13 and the owner decision of 2026-11-07: no approval step, L0 worker and workflow,
    stored inputs, chat + daily schedule, one worker for the pack.
  * R-21 (#1949): one Excel summary per run for the GPP team, same rows as the QĐPC files, the
    change date only on the changed employee, no file when no row qualifies.
"""
from __future__ import annotations

import asyncio
import io
import json
import unicodedata
import zipfile
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import PACKS, compile_workflows

ROOT = Path(__file__).resolve().parents[2]
PACK_FILE = "hr-h9-work-assignment-decision.json"
WF = "wf_hr_16"
WORKER = "wk_hr_h9"
TOOL = "getCoreEmployeesByShopChange"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TEMPLATE = GOLDEN / "files" / "qdpc-tttc-marked-template.docx"
MAPPING = GOLDEN / "files" / "hr16-qdpc-mapping.xlsx"
INTAKES = ("s02s_shop_table", "s02j_job_table")
RUN_DAY = "2026-11-06"
REPORT_COLUMNS = ["Vùng miền", "Mã shop", "Tên shop", "Mã nhân viên", "Họ tên", "Vị trí",
                  "Ngày thay đổi"]  # the HR template's header row, in order


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _run(tmp_path: Path, golden: Path, tenant: str = "long_chau", mapping: bytes | None = None):
    """The golden on the fake engine. The fake engine reads only CSV uploads into rows, so each
    intake step's ``file`` is bound to the REAL upload bridge over the uploaded mapping workbook
    (or ``mapping``, an edited copy); the marked template reaches the report op as ``template_files``."""
    from services.api import config
    from services.runtime.ai.eval import workflow_golden_run as runner
    from services.runtime.ai.eval import workflow_golden_score as scorer
    from services.runtime.ai.eval.workflow_golden_data import load_golden
    from services.runtime.specs.upload_data import materialize_upload_inputs
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    workflows = compile_workflows(_pack(), tenant)
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    held: dict[str, GoldenEngine] = {}

    def reader(spec: dict, sid: str):
        def read(vars_: dict):
            local = uploads / f"{vars_['run_id']}-{sid}.xlsx"
            local.write_bytes(mapping if mapping is not None
                              else held["engine"].uploads[vars_["qdpc_mapping"]])
            return materialize_upload_inputs(spec, {"file": str(local)}, run_id=vars_["run_id"],
                                             step_id=sid)["file"]
        return read

    bindings = {c.canonical: {s["id"]: {"file": reader(s["config"]["skill_spec"], s["id"])}
                              for s in c.definition["steps"] if s["id"] in INTAKES}
                for c in workflows.values()}
    mocks = GoldenMocks(load_golden(golden).config["mock_servers"])
    engine = held["engine"] = GoldenEngine(
        workflows, mocks, tenant=tenant, bindings=bindings,
        extra={"template_files": {"qdpc_template": TEMPLATE.read_bytes()}})
    http = engine.client()
    out = tmp_path / "out"
    argv = ["--golden", str(golden), "--out", str(out), "--poll-s", "0", "--password", "demo",
            "--tenant", tenant]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "UPLOAD_DIR", uploads)  # the bridge's local-file bound (LFI)
        try:
            assert runner.main(argv, mocks=mocks, http=http) == 0
        finally:
            asyncio.run(http.aclose())
    code = scorer.main(["--golden", str(golden), "--run", str(out)])
    return code, json.loads((out / "scores.json").read_text(encoding="utf-8")), engine


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "out" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in rows}


def _single_case_golden(tmp_path: Path, case_id: str, run_date: str, mock: dict | None = None) -> Path:
    """The golden's one case re-dated (and optionally with a mock mode), beside copies of the
    fixture files the runner reads next to the golden."""
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = json.loads(lines[1])
    case["id"] = case_id
    case["trigger"]["inputs"]["run_date"] = run_date
    if mock:
        case["mock"] = mock
    files = tmp_path / "files"
    files.mkdir(exist_ok=True)
    for path in (TEMPLATE, MAPPING):
        (files / path.name).write_bytes(path.read_bytes())
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text(f"{lines[0]}\n{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    return golden


def _outputs(tmp_path: Path, case_id: str) -> dict:
    return _records(tmp_path)[case_id]["run"]["outputs"]


def _table(value: dict) -> list[dict]:
    return (value.get("rows_templated") or value)["records"]


# ── pack shape ───────────────────────────────────────────────────────────────

def test_worker_pack_and_workflow_are_l0_read_only_without_approval():
    pack, wf = _pack(), _wf()
    assert pack["worker"]["worker_id"] == WORKER and pack["worker"]["delegation_level"] == 0
    assert pack["deployment"]["tenants"] == ["long_chau"]
    assert pack["intent_labels"] == [f"workflow:{WF}"] and len(pack["workflows"]) == 1
    steps = wf["definition"]["steps"]
    assert not [s for s in steps if s.get("type") == "approval"]  # R-10
    (server,) = pack["mcp_servers"]
    assert (server["server_key"], server["allow_tools"], server["delegation_level"]) == (
        "lc-inside-hr", [TOOL], "L0") and server["token_strategy"] == "user"
    first = steps[0]
    assert first["skill_ref"] == {"skill_id": "mcp_lc_inside_hr_get_core_employees_by_shop_change",
                                  "version": "1.0.0"}
    assert first["params"] == {"run_date": "${run_date}"}
    from services.tests._golden_fake_engine import MODEL_KINDS
    skills = {s["skill_ref"]["skill_id"] for s in steps}
    assert not skills & {"extract", "llm_generate"} and not MODEL_KINDS & skills  # no model step


def test_inputs_are_stored_files_and_a_date_with_chat_and_daily_schedule():
    wf = _wf()
    inputs = {i["name"]: i for i in wf["definition"]["inputs"]}
    assert (inputs["qdpc_template"]["stored"], inputs["qdpc_template"]["accept"]) == (True, ".docx")
    assert (inputs["qdpc_mapping"]["stored"], inputs["qdpc_mapping"]["accept"]) == (True, ".xlsx")
    assert inputs["run_date"]["type"] == "date" and inputs["run_date"]["default"] == {"relative": "D"}
    kinds = [t["kind"] for t in wf["triggers"]]
    assert kinds == ["chat", "schedule"]
    schedule = wf["triggers"][1]
    assert schedule["cron"] == "0 7 * * *" and schedule["time_zone"] == "Asia/Ho_Chi_Minh"
    assert schedule["inputs"]["run_date"] == {"relative": "D", "format": "yyyy-MM-dd"}


def test_fill_step_is_one_docx_per_shop_and_the_warning_table_is_shown_first():
    fill = _steps()["s14_fill"]
    # R-20 (#1930): the Word fill is its own skill (marker mode + docx are fixed by it).
    assert fill["skill_ref"] == {"skill_id": "template_docx_fill", "version": "1.0.0"}
    assert fill["params"] == {"template_input": "qdpc_template", "split_by": "shopCode",
                              "filename": "QDPC_{shopCode}_{ngay_file}.docx"}
    result_steps = _wf()["definition"]["result_steps"]
    assert result_steps[0]["step"] == "s11_warnings"
    select = _steps()["s14a_select"]["params"]["columns"]
    from services.runtime.report_delivery.template_docx_marker import docx_marker_names
    cells = set(docx_marker_names(TEMPLATE.read_bytes()))
    assert cells == set(select) - {"shopCode", "ngay_file"}  # the table feeds exactly the cells


def test_pack_is_in_the_sync_manifest_once():
    manifest = json.loads((PACKS / "sync" / "manifest.json").read_text("utf-8"))
    assert manifest["workers"].count("hr-h9-work-assignment-decision") == 1


def test_golden_is_synthetic_and_pii_clean():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        text = (GOLDEN / f"{name}.jsonl").read_text("utf-8")
        assert not [p for p in PII_PATTERNS if p.search(text)]
        assert "Mock" in text  # names are synthetic stand-ins


# ── the golden, on the fake engine ───────────────────────────────────────────

def test_the_golden_passes_every_gate(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}_broken.jsonl")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_one_file_per_shop_named_by_shop_and_run_date_and_none_for_a_shop_missing_from_mapping(tmp_path):
    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    out = _outputs(tmp_path, "hr16_shops_20261106")
    names = [d["filename"] for d in out["s14_fill"]["report"]["deliverables"]]
    assert names == ["QDPC_58008_06112026.docx", "QDPC_58211_06112026.docx",
                     "QDPC_58220_06112026.docx"]  # API first-seen order; 59999 has no file (R-5)
    errors = [w for w in _table(out["s11_warnings"]) if w["severity"] == "error"]
    assert [(w["shopCode"], w["reason"]) for w in errors] == [
        ("59999", "Shop không có trong file mapping (Mã số TTTC) — không tạo file QĐPC")]


def test_rows_follow_the_scenarios_of_the_mockup(tmp_path):
    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    rows = _table(_outputs(tmp_path, "hr16_shops_20261106")["s14a_select"])
    by_shop: dict[str, list[dict]] = {}
    for row in rows:
        by_shop.setdefault(row["shopCode"], []).append(row)
    # KB1: 58008 has a Bác sĩ trưởng; the 01025 doctor stays a specialist; "Cơ sở" (Q-03)
    assert [r["ho_ten"] for r in by_shop["58008"]] == [
        "Nguyễn Văn Mock BSTruong", "Trần Thị Mock BSCM 01", "Lê Thị Mock DD 01"]
    assert by_shop["58008"][0]["ten_dia_diem"] == "Cơ sở tiêm chủng Long Châu 09"
    assert not by_shop["58008"][0]["cong_viec"].endswith("phụ trách chuyên môn tại Trung tâm tiêm chủng")
    # KB2: province 56, no 01016 ⇒ the first doctor WITH a certificate takes the role (and the
    # province-56 job text); the substitute is not repeated among the specialists
    kb2 = by_shop["58211"]
    assert [r["ho_ten"] for r in kb2] == [
        "Phạm Văn Mock BS 02", "Hoàng Thị Mock BSCM 03", "Vũ Văn Mock DD 02"]
    assert kb2[0]["cong_viec"].endswith("phụ trách chuyên môn tại Trung tâm tiêm chủng")
    # the HR mapping stores some text decomposed (NFD); compare the text, not the byte form
    assert unicodedata.normalize("NFC", kb2[1]["cong_viec"]) == (
        "Khám sàng lọc, theo dõi và xử trí phản ứng sau tiêm")
    # KB3: no doctor ⇒ no doctor row (R-7), only the nurse and the pharmacist
    assert [r["ho_ten"] for r in by_shop["58220"]] == ["Đặng Thị Mock DD 03", "Bùi Văn Mock DS 01"]
    assert {r["nam"] for r in rows} == {"2026"} and {r["hieu_luc"] for r in rows} == {"06/11/2026"}
    assert {(r["ngay"], r["thang"]) for r in rows} == {("06", "11")}


def test_warning_table_lists_each_missing_group_and_the_substitution(tmp_path):
    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    warnings = _table(_outputs(tmp_path, "hr16_shops_20261106")["s11_warnings"])
    got = {(w["shopCode"], w["severity"], w["reason"]) for w in warnings}
    assert ("58220", "warn", "Thiếu Bác sĩ trưởng (khám sàng lọc)") in got
    assert ("58220", "warn", "Thiếu Bác sĩ chuyên môn (khám sàng lọc)") in got
    assert ("58008", "warn", "Thiếu Dược sĩ phụ trách kho vaccine") in got
    assert not [w for w in warnings if w["shopCode"] == "58008" and "Bác sĩ trưởng" in w["reason"]]
    sub = [w for w in warnings if w["severity"] == "info"]
    assert [(w["shopCode"], w["employeeCode"]) for w in sub] == [("58211", "NV-MOCK-0811")]
    assert len(warnings) == 9
    assert not [w for w in warnings if w["shopCode"] == "59999" and w["severity"] != "error"]


def test_each_file_fills_every_cell_and_leaves_no_marker(tmp_path):
    import pandas as pd

    from services.runtime.report_delivery.template_docx_marker import fill_docx_marker

    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    rows = _table(_outputs(tmp_path, "hr16_shops_20261106")["s14a_select"])
    frame = pd.DataFrame([r for r in rows if r["shopCode"] == "58211"]).drop(
        columns=["shopCode", "ngay_file"])
    out = fill_docx_marker(frame, TEMPLATE.read_bytes())
    with zipfile.ZipFile(io.BytesIO(out.content)) as z:
        body = z.read("word/document.xml").decode("utf-8")
        original = zipfile.ZipFile(TEMPLATE)
        same = [n for n in original.namelist() if n != "word/document.xml"]
        assert all(z.read(n) == original.read(n) for n in same)  # other parts: byte for byte
    assert "{{" not in body and out.rows == 3
    for text in ("Trung tâm tiêm chủng Long Châu 232", "Số 48 Đường Mock", "Phạm Văn Mock BS 02",
                 "Vũ Văn Mock DD 02", "06/11/2026"):
        assert text in body
    assert body.index("Phạm Văn Mock BS 02") < body.index("Hoàng Thị Mock BSCM 03") < body.index(
        "Vũ Văn Mock DD 02")


def test_one_person_with_several_job_codes_is_one_row_with_the_texts_on_separate_lines(tmp_path):
    """R-22 (#2343, the real case 67451 of shop 58204): the API lists a person once per job code.
    Same shop + employee code ⇒ ONE row; equal texts collapse, different texts go one per line
    in the same cell; the order of the rows is unchanged (thu_tu, then API order)."""
    golden = _single_case_golden(tmp_path, "hr16_multi_title", "2026-11-09")
    _run(tmp_path, golden)
    out = _outputs(tmp_path, "hr16_multi_title")
    rows = _table(out["s14a_select"])
    nfc = lambda text: unicodedata.normalize("NFC", text)  # noqa: E731 - mapping text may be NFD
    assert [r["ho_ten"] for r in rows] == [
        "Phạm Văn Mock BS 06", "Hoàng Thị Mock BSCM 05", "Đặng Thị Mock DD 03", "Bùi Văn Mock DS 02"]
    by_name = {r["ho_ten"]: r for r in rows}
    # 00992 + 01025 map to the same text ⇒ the text appears once, not twice
    assert nfc(by_name["Hoàng Thị Mock BSCM 05"]["chuc_vu"]) == "Nhân sự khám sàng lọc"
    assert nfc(by_name["Hoàng Thị Mock BSCM 05"]["cong_viec"]) == (
        "Khám sàng lọc, theo dõi và xử trí phản ứng sau tiêm")
    # 01053 + 00991 map to different texts ⇒ both, one per line, first-seen order
    ds = by_name["Bùi Văn Mock DS 02"]
    assert nfc(ds["chuc_vu"]) == "Dược sĩ phụ trách Kho vaccine\nNhân viên thực hành tiêm chủng"
    assert nfc(ds["cong_viec"]) == "Phụ trách bảo quản vaccine\nThực hành tiêm chủng"
    assert len(out["s14_fill"]["report"]["deliverables"]) == 1
    assert out["s15_report"]["report"]["row_count"] == 4  # the GPP summary sees the same 4 people


def test_inside_403_stops_the_run_at_the_source_never_an_empty_list(tmp_path):
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture("lc-inside-hr")["tools"] if t["name"] == TOOL)
    assert "FORBIDDEN" in tool["fixtures"]["__forbidden__"]["$tool_error"]
    golden = _single_case_golden(tmp_path, "hr16_inside_forbidden", RUN_DAY,
                                 {"fixtures": {"lc-inside-hr": {f"lc-inside-hr.{TOOL}": "__forbidden__"}}})
    _run(tmp_path, golden)
    run = _records(tmp_path)["hr16_inside_forbidden"]["run"]
    assert run["status"] == "failed" and "User không có quyền xem dữ liệu này." in run["error"]
    assert "s14_fill" not in (run.get("outputs") or {})


def test_a_day_with_no_change_does_not_produce_files(tmp_path):
    """Inside answers ``totalEmployee 0`` (``data []``): the run COMPLETES, no file appears and
    every result table is empty (the result screen says "Bảng không có dòng nào."). The generic
    rule (specs/empty_passthrough.py, AD-13) hands the untyped-empty table down the whole chain;
    the ``split_by`` fill step warns and renders nothing (``test_report_split_by``)."""
    golden = _single_case_golden(tmp_path, "hr16_empty_day", "2026-11-07")
    _run(tmp_path, golden)
    run = _records(tmp_path)["hr16_empty_day"]["run"]
    assert run["status"] == "succeeded" and run["outcome"] == "completed" and not run["error"]
    outputs = run["outputs"]
    assert outputs["s01_list"] == {"data": [], "totalEmployee": 0}
    assert outputs["s14_fill"]["report"]["deliverables"] == []
    assert outputs["s14_fill"]["report"]["row_count"] == 0
    for step, name in (("s03_scope", "rows_derived"), ("s05_shop", "rows_mapped"),
                       ("s11_warnings", "rows_templated"), ("s14a_select", "rows_templated")):
        assert outputs[step][name] == [], step


# ── R-21: the daily summary for the GPP team ─────────────────────────────────

def test_summary_step_exports_one_named_excel_file_with_the_template_columns():
    steps = _steps()
    assert steps["s15b_report_select"]["params"]["columns"] == REPORT_COLUMNS
    report = steps["s15_report"]
    assert report["skill_ref"] == {"skill_id": "table_report_file", "version": "1.0.1"}
    assert report["params"] == {"filename": "Report_QDPC.xlsx"}
    cols = steps["s15a_report_cols"]
    assert cols["inputs"] == {"rows": "${s13_order.rows_sorted}"}  # the decisions' rows and order
    assert {d["as"]: d["expr"] for d in cols["params"]["derivations"]} == {
        "Vùng miền": "regionName", "Mã shop": "shopCode", "Tên shop": "shopName",
        "Mã nhân viên": "employeeCode", "Họ tên": "ho_ten", "Vị trí": "chuc_vu",
        "Ngày thay đổi": "hieu_luc if hasChange == true else null"}


def test_summary_has_the_rows_of_the_decisions_and_dates_only_the_changed_employee(tmp_path):
    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    out = _outputs(tmp_path, "hr16_shops_20261106")
    rows = _table(out["s15b_report_select"])
    decisions = _table(out["s14a_select"])
    assert [r["Họ tên"] for r in rows] == [r["ho_ten"] for r in decisions]  # same set, same order
    assert [r["Vị trí"] for r in rows] == [r["chuc_vu"] for r in decisions]
    assert {r["Mã shop"] for r in rows} == {"58008", "58211", "58220"}  # 59999 is a warning only
    dated = {r["Mã nhân viên"]: r["Ngày thay đổi"] for r in rows if r["Ngày thay đổi"]}
    assert dated == {"NV-MOCK-0802": "06/11/2026", "NV-MOCK-0813": "06/11/2026"}
    assert {r["Mã shop"]: r["Vùng miền"] for r in rows} == {
        "58008": "Miền Đông", "58211": "Miền Trung", "58220": "Miền Trung"}
    assert [d["filename"] for d in out["s15_report"]["report"]["deliverables"]] == [
        "Report_QDPC.xlsx"]
    assert out["s15_report"]["report"]["row_count"] == len(rows)


def test_summary_workbook_keeps_the_header_order_shop_codes_as_text_and_blank_dates(tmp_path):
    import openpyxl
    import pandas as pd

    from services.runtime.operations import report
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    _run(tmp_path, GOLDEN / f"{WF}.jsonl")
    rows = _table(_outputs(tmp_path, "hr16_shops_20261106")["s15b_report_select"])
    artifact = asyncio.run(report.execute(
        {"deliverables": [{"channel": "download", "format": "xlsx", "filename": "Report_QDPC.xlsx"}]},
        pd.DataFrame(rows, columns=REPORT_COLUMNS), OpContext(expr=ExprEngine(), extra={})))
    (delivery,) = artifact.deliveries
    sheet = openpyxl.load_workbook(io.BytesIO(delivery.content)).worksheets[0]
    table = list(sheet.iter_rows(values_only=True))
    assert list(table[0]) == REPORT_COLUMNS and len(table) == len(rows) + 1
    assert table[1][1] == "58008" and table[1][6] in (None, "")
    assert table[2][6] == "06/11/2026"


@pytest.mark.parametrize(("case", "day", "warned"), [
    ("hr16_summary_empty_day", "2026-11-07", False),
    ("hr16_summary_only_unmapped", "2026-11-08", True),
])
def test_no_summary_file_when_no_row_qualifies_and_the_run_still_completes(tmp_path, case, day, warned):
    """A summary with a header and no row would tell the GPP team nothing: the step is skipped."""
    _run(tmp_path, _single_case_golden(tmp_path, case, day))
    run = _records(tmp_path)[case]["run"]
    assert run["status"] == "succeeded" and run["outcome"] == "completed" and not run["error"]
    assert "s15_report" not in run["outputs"] or not run["outputs"]["s15_report"]
    assert run["outputs"]["s14_fill"]["report"]["deliverables"] == []
    warnings = run["outputs"]["s11_warnings"]["rows_templated"]
    assert bool(warnings) is warned  # an empty table is a plain [], a table with rows an envelope
