"""Hand-written worker pack ``hr-bhxh-decrease`` — báo giảm BHXH do nghỉ việc (D02-LT).

Spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` (T-4, T-5″, T-6; v2.1 T-15; v2.2
T-20). The pack is NOT a factory pack (no workbook row ⇒ no ``drafts/`` / ``authoring/``
file, B 2026-10-30).

Pinned (red when the property breaks):
  * a v2 pack the loader accepts without a draft; lints clean but for the RAI item A signs;
  * the 14 steps, their library skills and versions; no model step anywhere;
  * v2.2 (R-19): the three mapping tables come from the sheets of the stored input
    ``bhxh_mapping`` (one ``uploaded_table_intake@1.1.0`` step per sheet: sheet, required
    columns, text columns, unique key); the pack keeps ONE table (rate codes, synthetic);
    the repo's mapping workbook is SYNTHETIC (same sheet + header names as the HR file);
    the job title is keyed by job CODE (R-16), the address pairs come from "Mapping tỉnh"
    (R-17); a number code of the sheet is read as text; a missing column / duplicated
    code stops the run naming the sheet and the column / value;
  * the 17 fields the pack selects ARE the ``{{…}}`` markers of the template fixture
    (sheet "Giảm BHXH"; AC has no marker, R-18); template + mapping inputs are ``stored``;
  * no schedule trigger (B 2026-10-31: manual runs only, OQ-14 deferred);
  * the golden passes every R-8 gate in both tenants, the broken one exits 1, and every
    flagged row stays in the file with its reason in ``ghi_chu`` (AJ);
  * a store code missing from the store sheet ⇒ a reason naming the code, never a
    dropped row (R-15); the title and the address follow the HR sheets, not code;
  * the old ``wf_hr_12`` no longer claims "giảm do nghỉ việc" (authoring overlay intent);
  * s01 reads aegis ``lc-inside-hr.getResignedEmployees`` (R-14) with the requester's token;
  * PG: installs in both tenants as ``tested`` and publishes with no owner credential
    (``token_strategy: user``, as the aegis leave servers; scheduled runs = OQ-14).
"""
from __future__ import annotations

import asyncio
import copy
import io
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    MODEL_KINDS, PACKS, ROOT, compile_workflows, compiled_definition, install_libraries,
    publish, realm_roles, run_golden, seed_cli, workflow_row,
)

PACK_ID = "hr-bhxh-decrease"
PACK_FILE = f"{PACK_ID}.json"
WF = "wf_hr_bhxh_decrease"
AEGIS, AEGIS_TOOL = "lc-inside-hr", "getResignedEmployees"  # R-14 (CI probe 2026-10-31)
TENANTS = ("fptshop", "long_chau")
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TEMPLATE = GOLDEN / "files" / "d02lt-decrease-marked-template.xlsx"
SHEET = "Giảm BHXH"  # the real HR sheet name (v2.1)
MAPPING = GOLDEN / "files" / "hr12-bhxh-mapping-synthetic.xlsx"  # SYNTHETIC (R-19)
STORE_SHEET, JOB_SHEET, ADDR_SHEET = "Mapping vùng bảo hiểm", "Mapping chức danh", "Mapping tỉnh"
VUNG = "Vùng BHXH"  # stable header (HR original carried a date + checker; renamed when splitting)
INTAKES = {  # step id → (sheet, required columns, text columns, unique key)
    "s02m_store_region_table": (STORE_SHEET, ["Mã kho", "Mã QH", VUNG], ["Mã kho", "Mã QH"],
                                "Mã kho"),
    "s02j_job_title_table": (JOB_SHEET, ["Mã chức danh", "Chức danh chuyển đổi"],
                             ["Mã chức danh"], "Mã chức danh"),
    "s02t_address_table": (ADDR_SHEET, ["Chữ trên Inside", "Chữ chuẩn BHXH"], None,
                           "Chữ trên Inside"),
}
MARKER = re.compile(r"^\s*\{\{([a-z0-9_]+)\}\}\s*$")

STEPS = [  # (step id, skill_id, version) — approval last, after the file (OQ-8)
    ("s01_list_resigned", "mcp_lc_inside_hr_get_resigned_employees", "1.0.0"),
    ("s02m_store_region_table", "uploaded_table_intake", "1.1.0"),  # the HR sheets (R-19)
    ("s02j_job_title_table", "uploaded_table_intake", "1.1.0"),
    ("s02t_address_table", "uploaded_table_intake", "1.1.0"),
    ("s02a_job_title", "table_lookup", "1.0.0"),
    ("s02b_rate_code", "table_lookup", "1.0.0"),
    ("s03_store_region", "table_lookup", "1.0.0"),
    ("s04_address", "column_derive", "1.1.0"),  # replace_by_table (R-17)
    ("s05_derive", "column_derive", "1.0.1"),
    ("s06_check", "row_rule_check", "1.2.0"),
    ("s06b_store_note", "column_derive", "1.0.1"),  # the store code into its reason
    ("s07_select", "template_columns_select", "1.0.1"),
    ("s08_fill", "template_report_fill", "1.1.0"),
    ("s09_approval", None, None),
]

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _table(pack: dict, name: str) -> dict:
    return next(t for t in pack["tables"] if t["name"] == name)


def _template_markers() -> list[str]:
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATE)[SHEET]
    rows = {c.row for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and MARKER.match(c.value)}
    assert len(rows) == 1, rows  # one marker row per sheet (engine rule)
    [row] = rows
    return [MARKER.match(c.value).group(1) for c in ws[row]
            if isinstance(c.value, str) and MARKER.match(c.value)]


# ── offline: shape ───────────────────────────────────────────────────────────


def test_a_hand_written_v2_pack_loads_without_a_draft():
    from services.runtime.workforce_seed.loader import available_packs, load_pack

    pack = load_pack(PACK_ID)  # every offline check of the loader (one entry point)
    assert PACK_ID in available_packs()
    assert pack["schema"] == 2 and pack["pack_version"] == "2.2.0"
    assert not (PACKS / "drafts" / PACK_FILE).exists()
    assert not (PACKS / "authoring" / PACK_FILE).exists()
    assert pack["intent_labels"] == [f"workflow:{WF}"]
    worker = pack["worker"]
    assert (worker["worker_id"], worker["delegation_level"]) == ("wk_hr_bhxh_decrease", 3)
    assert worker["version"] == _wf(pack)["version"] == "2.2.0"
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}


def test_the_pack_lints_clean_but_for_the_rai_record_a_signs():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert {f.check for f in found} <= {"rai"}, [(f.check, f.message) for f in found]


def test_the_steps_and_skill_versions_are_pinned_and_no_step_is_a_model():
    steps = _wf()["definition"]["steps"]
    assert [(s["id"], (s.get("skill_ref") or {}).get("skill_id"),
             (s.get("skill_ref") or {}).get("version")) for s in steps] == STEPS
    approval = steps[-1]
    assert approval["type"] == "approval" and approval["approver_role"] == "hr.approver"
    assert approval["depends_on"] == ["s08_fill"]
    assert "hr.approver" in set().union(*realm_roles().values())
    compiled = compiled_definition(_pack(), WF)
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS


def test_one_read_tool_and_nothing_is_submitted():
    """R-14: the one call is aegis ``lc-inside-hr.getResignedEmployees`` (read, L0), dialled
    at its own URL (the kind mock here; AGENTOS_MCP_AEGIS_BASE_URL on CI) with the
    requester's token, as the aegis leave servers (e3d2f0c9; a scheduled run = OQ-14)."""
    from tools.mcp_mock import load_fixture

    [server] = _pack()["mcp_servers"]
    assert {k: server[k] for k in ("server_key", "transport", "token_strategy",
                                   "delegation_level", "allow_tools", "base_url")} == {
        "server_key": AEGIS, "transport": "aegis", "token_strategy": "user",
        "delegation_level": "L0", "allow_tools": [AEGIS_TOOL],
        "base_url": f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}"}
    effects = {t["name"]: t["effects"] for t in load_fixture(AEGIS)["tools"]}
    assert effects == {AEGIS_TOOL: "read"}
    calls = [s for s in compiled_definition(_pack(), WF)["steps"]
             if s.get("activity") == "mcp_call"]
    assert [(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"])
            for s in calls] == [(AEGIS, AEGIS_TOOL, "read")]


def test_s01_maps_the_run_window_onto_the_aegis_argument_names():
    """``${from_date}`` / ``${to_date}`` reach aegis as ``fromDate`` / ``toDate`` — exactly
    the tool's arguments (a misspelt or missing one is refused by the mock, as aegis
    answers 400) — and the definition passes its contract trial on the mock."""
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    step = _steps()["s01_list_resigned"]
    assert step["params"] == {"from_date": "${from_date}", "to_date": "${to_date}"}
    [call] = [s for s in compiled_definition(_pack(), WF)["steps"]
              if s.get("activity") == "mcp_call"]
    assert call["inputs"]["arguments"] == {"fromDate": "${from_date}", "toDate": "${to_date}"}
    (tool,) = mock.load_fixture(AEGIS)["tools"]
    assert set(call["inputs"]["arguments"]) == set(tool["input_schema"]["properties"]) \
        == set(tool["input_schema"]["required"])
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if e["skill_id"] == STEPS[0][1] and e["version"] == STEPS[0][2])
    assert (entry["mcp_server"], entry["tools"]) == (AEGIS, [AEGIS_TOOL])
    assert trial(mock, entry) == gate_signature(entry["spec"])


def _sheet_rows(sheet: str, content: bytes | None = None) -> list[dict]:
    """The rows of one sheet of a mapping workbook (header row 1), cells as Excel stores them."""
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(content or MAPPING.read_bytes()), data_only=True)[sheet]
    header, *rows = list(ws.iter_rows(values_only=True))
    return [dict(zip(header, row)) for row in rows]


def _edited_mapping(sheet: str, edit) -> bytes:
    """The synthetic workbook with ``edit(worksheet)`` applied to one sheet."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(MAPPING.read_bytes()))
    edit(wb[sheet])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_the_pack_keeps_only_the_rate_table_and_reads_the_rest_from_the_mapping_file():
    """R-19: the v2.1 store / job-title / address tables are gone (3,190 stores exceed the
    pack-table cap); the steps bind the intake steps, never ``${table.*}`` of a gone table."""
    pack = _pack()
    assert [t["name"] for t in pack["tables"]] == ["hr_bhxh_insurance_rate_codes"]
    rate = _table(pack, "hr_bhxh_insurance_rate_codes")
    assert rate["provenance"] == "synthetic" and "SYNTHETIC" in rate["description"]
    assert {r["rate_code"]: r["ty_le"] for r in rate["rows"]} == {"32PT": 32, "05PT": 0.5}
    text = json.dumps(_wf(pack), ensure_ascii=False)
    assert set(re.findall(r"\$\{table\.([a-z0-9_]+)\}", text)) == {"hr_bhxh_insurance_rate_codes"}
    steps = _steps(pack)
    assert steps["s02a_job_title"]["inputs"]["reference"] == "${s02j_job_title_table.rows}"
    assert steps["s02a_job_title"]["params"] == {"left_on": ["jobCode"],
                                                 "right_on": ["Mã chức danh"]}
    assert steps["s03_store_region"]["inputs"]["reference"] == "${s02m_store_region_table.rows}"
    assert steps["s03_store_region"]["params"] == {"left_on": ["shopOrganCode"],
                                                   "right_on": ["Mã kho"]}
    assert steps["s04_address"]["inputs"]["replacements"] == "${s02t_address_table.rows}"
    [pairs] = steps["s04_address"]["params"]["derivations"]
    assert (pairs["op"], pairs["from"], pairs["to"]) == (
        "replace_by_table", "Chữ trên Inside", "Chữ chuẩn BHXH")
    for consumer, intake in (("s02a_job_title", "s02j_job_title_table"),
                             ("s03_store_region", "s02m_store_region_table"),
                             ("s04_address", "s02t_address_table")):
        assert intake in steps[consumer]["depends_on"], consumer
    # the dated HR header is consumed in ONE derivation (and required by its intake step)
    uses = [d for s in _wf(pack)["definition"]["steps"]
            for d in (s.get("params") or {}).get("derivations") or []
            if VUNG in json.dumps(d, ensure_ascii=False)]
    assert uses == [{"as": "vung_bhxh", "expr": f"col['{VUNG}']"}]


def test_one_intake_step_per_sheet_reads_the_stored_mapping_input():
    """Stage-1 contract: ``"${bhxh_mapping?}"`` (the ``?`` lets a run without a file reach
    the saved version), the sheet by its HR name, the checks declared per step."""
    steps = _steps()
    for sid, (sheet, required, text, key) in INTAKES.items():
        step = steps[sid]
        assert step["skill_ref"] == {"skill_id": "uploaded_table_intake", "version": "1.1.0"}
        assert step["inputs"] == {"file": "${bhxh_mapping?}"} and step["depends_on"] == []
        expected = {"sheet": sheet, "required_columns": required, "unique_key": key}
        if text:
            expected["text_columns"] = text
        assert step["params"] == expected, sid
    mapping = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "bhxh_mapping")
    assert {k: mapping[k] for k in ("type", "required", "stored", "accept")} == {
        "type": "file", "required": True, "stored": True, "accept": ".xlsx"}
    assert mapping["label"] == "File quy đổi BHXH (mã kho, chức danh, tỉnh/phường)"


def test_the_mapping_fixture_has_the_hr_sheets_and_headers_and_no_real_row():
    """The repo workbook is SYNTHETIC: the HR sheet + header names (so a step that works on
    it works on the HR file), store codes / Mã QH that are mock or 99xxx, no real store."""
    from openpyxl import load_workbook

    wb = load_workbook(MAPPING, read_only=True)
    assert wb.sheetnames == [STORE_SHEET, "Xã - vùng (HR xem lại)", JOB_SHEET, ADDR_SHEET]
    stores = _sheet_rows(STORE_SHEET)
    assert list(stores[0]) == ["Mã kho", "Tên kho", "Trạng thái", "Phường xã quốc gia",
                               "Tỉnh thành quốc gia", "Địa chỉ theo quốc gia", "MÃ CHECK", VUNG,
                               "Mã QH", "Mã phường Inside", "Tên phường Insde", "Mã tỉnh",
                               "Mã Bệnh viện", "Tên Bệnh viên"]
    for row in stores:
        code = row["Mã kho"]
        assert (isinstance(code, str) and "MOCK" in code) or (
            isinstance(code, int) and 99000 <= code <= 99999), row
        assert isinstance(row["Mã QH"], int) and 99000000 <= row["Mã QH"] <= 99999999, row
        assert re.fullmatch(r"Vùng [1-4]", row[VUNG]) and "Mock" in row["Tên kho"], row
    assert any(isinstance(r["Mã kho"], int) for r in stores)  # an Excel number code (R-19)
    assert list(_sheet_rows(JOB_SHEET)[0]) == ["Mã chức danh", "Chức danh", "Chức danh chuyển đổi"]
    assert list(_sheet_rows(ADDR_SHEET)[0]) == ["Chữ trên Inside", "Chữ chuẩn BHXH", "Loại"]
    # the mock's keys: in / not in the sheets (one data set drives every golden case)
    from tools.mcp_mock import load_fixture

    (tool,) = load_fixture(AEGIS)["tools"]
    mock_rows = [r for fx in tool["fixture_overrides"].values() for r in fx["data"]]
    codes = {str(r["Mã kho"]) for r in stores}
    assert {r["shopOrganCode"] for r in mock_rows} - codes == {"SHOP-MOCK-19"}
    jobs = {r["Mã chức danh"]: r["Chức danh chuyển đổi"] for r in _sheet_rows(JOB_SHEET)}
    assert all(isinstance(c, str) and re.fullmatch(r"\d{5}", c) for c in jobs)  # leading 0
    assert {r["jobCode"] for r in mock_rows} & set(jobs) == {"00991", "00992"}
    assert {r["jobCode"] for r in mock_rows} - set(jobs) == {"JOB-MOCK-98", "JOB-MOCK-99"}
    # a place, not a person: every address cell passes the person-name check
    from services.runtime.workforce_seed.pack_tables import person_like
    pairs = _sheet_rows(ADDR_SHEET)
    assert [v for r in pairs for v in (r["Chữ trên Inside"], r["Chữ chuẩn BHXH"])
            if person_like(v)] == []
    assert all(r["Chữ trên Inside"] != r["Chữ chuẩn BHXH"] for r in pairs)


def test_the_selected_fields_are_exactly_the_template_markers():
    steps = _steps()
    selected = [c["as"] for c in steps["s07_select"]["params"]["columns"]]
    assert selected == _template_markers()  # same set AND D02-LT column order
    fill = steps["s08_fill"]["params"]
    assert (fill["sheet"], fill["mode"], fill["template_input"]) == (SHEET, "marker",
                                                                    "bhxh_template")
    # the reason column is produced by the check BEFORE the selection keeps it (ghi_chu = AJ)
    assert steps["s06_check"]["params"]["reason_column"] == "ghi_chu"
    assert steps["s06b_store_note"]["inputs"]["rows"] == "${s06_check.checked}"
    assert steps["s07_select"]["inputs"]["rows"] == "${s06b_store_note.rows_derived}"
    assert "AC" not in _marker_columns()  # R-18: AC stays empty
    assert len(selected) == 17  # 16 yellow columns + AJ


def _marker_columns() -> list[str]:
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATE)[SHEET]
    return [c.column_letter for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and MARKER.match(c.value)]


def test_the_template_is_a_stored_input_with_a_header_on_the_real_sheet_name():
    """R-11 / 1c contract: the input is declared ``"stored": true`` (kept required — the run
    form drops the requirement only when a stored version exists); the fixture's marker
    sheet is the HR sheet name the report step names, so the header check applies."""
    from services.runtime.report_delivery.template_store import (
        header_fingerprint, stored_inputs)

    definition = _wf()["definition"]
    assert [i["name"] for i in stored_inputs(definition)] == ["bhxh_template", "bhxh_mapping"]
    tpl = next(i for i in definition["inputs"] if i["name"] == "bhxh_template")
    assert (tpl["type"], tpl["required"], tpl["stored"]) == ("file", True, True)
    assert set(header_fingerprint(TEMPLATE.read_bytes())) == {SHEET}


def test_no_schedule_trigger_manual_runs_only():
    """B 2026-10-31: no scheduled run for now (OQ-14 deferred) — chat / manual only."""
    wf = _wf()
    assert wf["triggers"] == [{"kind": "chat"}]
    assert "schedule" not in json.dumps(wf["triggers"])
    assert not any(t.get("kind") == "schedule" for t in wf["triggers"])


def test_intent_is_the_decrease_only_and_the_old_workflow_gave_it_up():
    intent = _wf()["intent"]
    assert len(intent["examples"]) >= 8 and len(intent["negative_examples"]) >= 3
    assert not any("tăng" in t for t in intent["examples"])
    assert any(t.startswith("báo tăng BHXH") for t in intent["negative_examples"])
    h6 = json.loads((PACKS / "hr-h6-social-insurance.json").read_text(encoding="utf-8"))
    old = next(w for w in h6["workflows"] if w["id"] == "wf_hr_12")["intent"]
    assert not any("nghỉ việc" in t for t in old["examples"])
    assert any("nghỉ việc" in t for t in old["negative_examples"])
    # the old phrasing about tăng is a negative of the new workflow (R-10)
    assert set(old["examples"]) & set(intent["negative_examples"])


# ── offline: the golden on the fake engine (real ops, real mock contract) ────


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None,
         mapping: bytes | None = None):
    """The golden on the fake engine. The fake engine reads only CSV uploads into rows, so
    each intake step's ``file`` is bound (``bindings``) to the REAL upload bridge
    (``materialize_upload_inputs``: sheet + text dtypes) over the uploaded mapping workbook —
    or ``mapping`` (an edited copy) — then the REAL interpreter runs the step."""
    from services.api import config
    from services.runtime.ai.eval import workflow_golden_run as runner
    from services.runtime.ai.eval import workflow_golden_score as scorer
    from services.runtime.ai.eval.workflow_golden_data import load_golden
    from services.runtime.specs.upload_data import materialize_upload_inputs
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    workflows = compile_workflows(pack or _pack(), tenant)
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    held: dict[str, GoldenEngine] = {}

    def reader(spec: dict, sid: str):
        def read(vars_: dict):
            key = vars_["bhxh_mapping"]
            local = uploads / f"{vars_['run_id']}-{sid}.xlsx"
            local.write_bytes(mapping if mapping is not None else held["engine"].uploads[key])
            return materialize_upload_inputs(spec, {"file": str(local)}, run_id=vars_["run_id"],
                                             step_id=sid)["file"]
        return read

    bindings = {c.canonical: {s["id"]: {"file": reader(s["config"]["skill_spec"], s["id"])}
                              for s in c.definition["steps"] if s["id"] in INTAKES}
                for c in workflows.values()}
    mocks = GoldenMocks(load_golden(golden).config["mock_servers"])
    engine = held["engine"] = GoldenEngine(
        workflows, mocks, tenant=tenant, bindings=bindings,
        extra={"template_files": {"bhxh_template": TEMPLATE.read_bytes()}})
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


def test_the_golden_names_synthetic_pii_clean_files():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


@pytest.mark.parametrize("tenant", TENANTS)
def test_the_golden_passes_every_r8_gate_in_both_tenants(tmp_path, tenant):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}_broken.jsonl", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def _month_rows(tmp_path: Path, pack: dict | None = None,
                mapping: bytes | None = None) -> list[dict]:
    _run(tmp_path, GOLDEN / f"{WF}.jsonl", "long_chau", pack, mapping)
    run = _records(tmp_path)["hbd_month_rules_and_error_rows"]["run"]
    return run["outputs"]["s07_select"]["rows_templated"]["records"]


def test_every_flagged_row_stays_in_the_filled_file_with_its_reason(tmp_path):
    """R-4/R-5: nothing is filtered; the reasons are in AJ; the marker file takes the rows."""
    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.report_delivery.template_marker import fill_marker_template

    rows = _month_rows(tmp_path)
    assert len(rows) == 10  # = totalEmployee of the mock window
    reasons = {r["ma_nv"]: r["ghi_chu"] for r in rows}
    assert reasons["NV-MOCK-0220"] == "Thiếu số CCCD; Thiếu hoặc sai ngày sinh"
    assert sum(1 for v in reasons.values() if v) == 5 and reasons["NV-MOCK-0212"] == ""
    filled = fill_marker_template(pd.DataFrame(rows), TEMPLATE.read_bytes(), sheet=SHEET)
    assert filled.rows == 10
    ws = load_workbook(io.BytesIO(filled.content))[SHEET]
    by_code = {ws.cell(r, 1).value: r for r in range(7, 17)}
    first = by_code["NV-MOCK-0211"]  # lastDay 31/08 ⇒ Z 01/09, kỳ 09 (R-2 month boundary)
    assert (ws[f"Z{first}"].value, ws[f"AA{first}"].value, ws[f"AB{first}"].value,
            ws[f"AI{first}"].value) == (datetime(2026, 9, 1), datetime(2026, 9, 1), "GH",
                                         "99000001")  # Excel number 99000001 ⇒ the text code
    assert (ws[f"G{first}"].value, ws[f"L{first}"].value) == (
        "Nhân sự khám sàng lọc, Vùng 1",  # the shape of the HR file: "…, Vùng 3"
        "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ")
    assert ws[f"AC{first}"].value is None  # R-18
    assert ws[f"AA{first}"].number_format == "mm/yyyy"  # month marker ⇒ a month (R-6c)
    assert filled.warnings == ()  # every date text was read by its marker's format
    assert ws[f"AJ{by_code['NV-MOCK-0214']}"].value == "Thiếu số sổ BHXH"
    assert ws[f"AB{by_code['NV-MOCK-0213']}"].value == "GL"  # 05PT ⇒ 0,5 ⇒ GL
    lost = by_code["NV-MOCK-0219"]  # SHOP-MOCK-19 is not in the store sheet: kept, flagged
    assert (ws[f"AJ{lost}"].value, ws[f"AI{lost}"].value, ws[f"G{lost}"].value) == (
        "Không tra được mã kho SHOP-MOCK-19 trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")


def test_the_job_title_is_keyed_by_code_and_an_unknown_code_keeps_the_inside_name(tmp_path):
    """R-16 / OQ-9: the code decides, the Inside name is kept (no reason) when the code is
    not in the map — even when that NAME is in it (0215 "Bác Sĩ" with JOB-MOCK-98)."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path)}
    assert rows["NV-MOCK-0213"]["chuc_danh"] == "Nhân viên thực hành tiêm chủng, Vùng 1"
    assert rows["NV-MOCK-0215"]["chuc_danh"] == "Bác Sĩ, Vùng 4"
    assert rows["NV-MOCK-0212"]["chuc_danh"] == "Chức Danh Mock Ngoài Bảng, Vùng 2"
    assert rows["NV-MOCK-0212"]["ghi_chu"] == ""


def _drop_store(code: str):
    def edit(ws) -> None:
        [row] = [r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value == code]
        ws.delete_rows(row)
    return edit


def test_a_store_missing_from_the_sheet_is_a_reason_for_fo_and_bo_alike(tmp_path):
    """R-15: FO and BO both go through the store sheet; a missing code names itself in AJ,
    the row stays, AI is empty and G gets no region (never a guessed one)."""
    mapping = _edited_mapping(STORE_SHEET, _drop_store("PB-MOCK-01"))
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, mapping=mapping)}
    assert len(rows) == 10
    bo = rows["NV-MOCK-0216"]  # BO, PB-MOCK-01
    assert (bo["ghi_chu"], bo["ma_vung"], bo["chuc_danh"]) == (
        "Không tra được mã kho PB-MOCK-01 trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")
    assert rows["NV-MOCK-0217"]["ghi_chu"].startswith("Không tra được mã kho PB-MOCK-01")
    assert rows["NV-MOCK-0211"]["ghi_chu"] == ""  # an FO row in the sheet is untouched


def test_the_address_follows_the_hr_sheet_not_code(tmp_path):
    """R-17: L = shopOrganAddress rewritten by the "Mapping tỉnh" pairs, whole phrases only,
    an already new name kept; HR adding a pair to the sheet changes the file, no code."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "shipped")}
    assert rows["NV-MOCK-0212"]["noi_lam_viec"] == "Số 12 Đường Mock, Phường Mock, Thành phố Đà Nẵng"
    assert rows["NV-MOCK-0213"]["noi_lam_viec"] == "Số 13 Đường Mock, Phường Mock, Thành phố Hải Phòng"
    assert rows["NV-MOCK-0216"]["noi_lam_viec"] == "Tầng 3 Toà Mock Một, Phường Mock, Thành phố Hà Nội"
    assert rows["NV-MOCK-0218"]["noi_lam_viec"] == "Số 18 Đường Mock, Xã Chiêm Hóa, Tỉnh Mock"
    assert rows["NV-MOCK-0214"]["noi_lam_viec"] == "Số 14 Đường Mock, Phường Mock, TP Mock"
    mapping = _edited_mapping(ADDR_SHEET, lambda ws: ws.append(
        ["TP Mock", "Thành phố Mock", "Tỉnh"]))
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "edited", mapping=mapping)}
    assert rows["NV-MOCK-0214"]["noi_lam_viec"] == "Số 14 Đường Mock, Phường Mock, Thành phố Mock"


def test_a_mapped_rate_outside_32_and_0_5_is_a_reason_not_a_blank_plan(tmp_path):
    """R-5 is about the RATE (∉ {32; 0,5}), not only an unmapped code: HR adding a code for
    another rate to the table must not yield a row with an empty AB and no reason."""
    pack = copy.deepcopy(_pack())
    rates = _table(pack, "hr_bhxh_insurance_rate_codes")
    rates["rows"] = [*rates["rows"], {"rate_code": "99PT", "ty_le": 8}]
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, pack)}
    odd = next(r for r in rows.values() if r["ty_le"] == 8)
    assert odd["phuong_an"] == "" and "Tỷ lệ đóng không thuộc 32% hoặc 0,5%" in odd["ghi_chu"]


def _intake(sid: str, content: bytes, tmp_path: Path):
    """One intake step on ``content`` through the REAL upload bridge + interpreter."""
    from services.api import config
    from services.runtime.specs.upload_data import materialize_upload_inputs
    from services.tests._golden_fake_engine import _interpret

    spec = next(s for s in compiled_definition(_pack(), WF)["steps"]
                if s["id"] == sid)["config"]["skill_spec"]
    local = tmp_path / f"{sid}.xlsx"
    local.write_bytes(content)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "UPLOAD_DIR", tmp_path)
        inputs = materialize_upload_inputs(spec, {"file": str(local)}, run_id="r", step_id=sid)
    return _interpret(spec, inputs, "r", sid)["rows"]


def test_number_codes_of_the_sheet_are_read_as_text_and_job_codes_keep_their_zeros(tmp_path):
    """R-19: Excel stores Mã kho / Mã QH as numbers ⇒ ``"99011"`` / ``"99000001"`` (never
    ``99011.0``) so a text key matches; a text job code keeps its leading zero."""
    stores = {r["Mã kho"]: r for r in _intake("s02m_store_region_table", MAPPING.read_bytes(),
                                              tmp_path)}
    assert stores["99011"]["Mã QH"] == "99000001" and stores["SHOP-MOCK-11"][VUNG] == "Vùng 1"
    assert all(isinstance(code, str) for code in stores)
    jobs = _intake("s02j_job_title_table", MAPPING.read_bytes(), tmp_path)
    assert [r["Mã chức danh"] for r in jobs] == ["00991", "00992", "09901"]
    pairs = _intake("s02t_address_table", MAPPING.read_bytes(), tmp_path)
    assert {r["Chữ trên Inside"]: r["Chữ chuẩn BHXH"] for r in pairs}["Cần Thơ"] == \
        "Thành phố Cần Thơ"


@pytest.mark.parametrize(("sid", "sheet", "column"), [
    ("s02m_store_region_table", STORE_SHEET, "Mã QH"),
    ("s02m_store_region_table", STORE_SHEET, VUNG),
    ("s02j_job_title_table", JOB_SHEET, "Chức danh chuyển đổi"),
    ("s02t_address_table", ADDR_SHEET, "Chữ chuẩn BHXH"),
])
def test_a_missing_column_stops_the_run_naming_the_sheet_and_the_column(
        tmp_path, sid, sheet, column):
    """R-19: a header HR renamed or deleted stops the run BEFORE any lookup, naming the
    sheet and the column — never a silently empty AI / G / L."""
    def drop(ws) -> None:
        [idx] = [c.column for c in ws[1] if c.value == column]
        ws.delete_cols(idx)
    mapping = _edited_mapping(sheet, drop)
    from services.runtime.operations.base import OperationError

    with pytest.raises(OperationError) as err:
        _intake(sid, mapping, tmp_path)
    assert f"sheet '{sheet}'" in str(err.value) and column in str(err.value)
    # the same file on the golden run: the run fails at that step, the file is not filled
    _run(tmp_path / "run", GOLDEN / f"{WF}.jsonl", "long_chau", mapping=mapping)
    run = _records(tmp_path / "run")["hbd_month_rules_and_error_rows"]["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "failed" and steps[sid] == "failed" and "s08_fill" not in steps
    assert column in run["error"] and sheet in run["error"]


def test_a_duplicated_store_code_stops_the_run_naming_the_value(tmp_path):
    """R-19: a left join on a duplicated key would MULTIPLY employee rows — the intake stops
    first, naming the code (after text coercion: the number 99011 = the text "99011")."""
    from services.runtime.operations.base import OperationError

    mapping = _edited_mapping(STORE_SHEET, lambda ws: ws.append(
        ["99011", "Kho Mock trùng", "Đang hoạt động", "Phường Mock", "Tỉnh Mock", "Mock",
         "MOCK-CHECK-99", "Vùng 2", 99000002, 99999, "Phường Mock", 99, None, None]))
    with pytest.raises(OperationError) as err:
        _intake("s02m_store_region_table", mapping, tmp_path)
    assert "'99011'" in str(err.value) and "Mã kho" in str(err.value)
    assert f"sheet '{STORE_SHEET}'" in str(err.value)


# ── PG: install → published, no owner credential (both tenants) ─────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store



@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_in_both_tenants_and_publishes_without_an_owner_credential(
        db, pg_conn, monkeypatch):
    """R-14: the aegis call carries the requester's token (``user``), so no owner PAT gates
    publish; the seeded server row is the aegis one at the kind mock URL."""
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    install_libraries(("library-inside", "library-table", "library-rules", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        with pg_conn.cursor() as cur:
            cur.execute("SELECT transport, token_strategy, base_url FROM mcp_servers "
                        "WHERE tenant_id = %s AND server_key = %s", (tenant, AEGIS))
            row = dict(cur.fetchone())
        assert row == {"transport": "aegis", "token_strategy": "user", "base_url":
                       f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}"}
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
