"""Hand-written worker pack ``hr-bhxh-decrease`` — báo giảm BHXH do nghỉ việc (D02-LT).

Spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` (T-4, T-5″, T-6; v2.1 T-15). The pack
is NOT a factory pack (no workbook row ⇒ no ``drafts/`` / ``authoring/`` file, B 2026-10-30).

Pinned (red when the property breaks):
  * a v2 pack the loader accepts without a draft; lints clean but for the RAI item A signs;
  * the 11 steps, their library skills and versions; no model step anywhere;
  * the 4 reference tables (v2.1) line up with the mock contract (keys present / absent);
    the job-title map is keyed by job CODE (R-16), the store-region table holds SYNTHETIC
    rows only (OQ-12: the real one is a per-tenant table version), the address pairs are
    the HR "Mapping tỉnh" sheet (R-17);
  * the 17 fields the pack selects ARE the ``{{…}}`` markers of the template fixture
    (sheet "Giảm BHXH"; AC has no marker, R-18); the template input is ``stored`` (R-11);
  * the schedule fills the R-2 window (M-2:EOM … D-2) on the 1st of the month;
  * the golden passes every R-8 gate in both tenants, the broken one exits 1, and every
    flagged row stays in the file with its reason in ``ghi_chu`` (AJ);
  * a store code missing from the store-region table ⇒ a reason naming the code, never a
    dropped row (R-15); the title and the address follow their tables, not code;
  * the old ``wf_hr_12`` no longer claims "giảm do nghỉ việc" (authoring overlay intent);
  * s01 reads aegis ``lc-inside-hr.getResignedEmployees`` (R-14) with the requester's token;
  * PG: installs in both tenants as ``tested`` and publishes with no owner credential
    (``token_strategy: user``, as the aegis leave servers; scheduled runs = OQ-14).
"""
from __future__ import annotations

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
MARKER = re.compile(r"^\s*\{\{([a-z0-9_]+)\}\}\s*$")

STEPS = [  # (step id, skill_id, version) — approval last, after the file (OQ-8)
    ("s01_list_resigned", "mcp_lc_inside_hr_get_resigned_employees", "1.0.0"),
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
    assert pack["schema"] == 2 and pack["pack_version"] == "2.1.0"
    assert not (PACKS / "drafts" / PACK_FILE).exists()
    assert not (PACKS / "authoring" / PACK_FILE).exists()
    assert pack["intent_labels"] == [f"workflow:{WF}"]
    worker = pack["worker"]
    assert (worker["worker_id"], worker["delegation_level"]) == ("wk_hr_bhxh_decrease", 3)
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


def test_the_reference_tables_line_up_with_the_mock_contract():
    from tools.mcp_mock import load_fixture

    pack = _pack()
    assert {t["name"] for t in pack["tables"]} == {
        "hr_bhxh_job_title_map", "hr_bhxh_insurance_rate_codes", "hr_bhxh_store_region",
        "hr_bhxh_address_normalize"}  # v2.1: the BO-workplace and ward tables are gone
    provenance = {t["name"]: t["provenance"] for t in pack["tables"]}
    assert provenance == {"hr_bhxh_job_title_map": "real", "hr_bhxh_address_normalize": "real",
                          "hr_bhxh_insurance_rate_codes": "synthetic",
                          "hr_bhxh_store_region": "synthetic"}
    jobs = _table(pack, "hr_bhxh_job_title_map")
    assert [c["name"] for c in jobs["columns"]] == ["job_code", "job_name", "bhxh_title"]
    assert len(jobs["rows"]) == 20  # the HR sheet "Mapping chức danh": 20 data rows
    # job codes are TEXT with their leading zeros (Inside sends jobCode as text)
    assert all(re.fullmatch(r"\d{5}", r["job_code"]) for r in jobs["rows"])
    by_code = {r["job_code"]: r["bhxh_title"] for r in jobs["rows"]}
    assert by_code["00992"] == "Nhân sự khám sàng lọc"  # Bác Sĩ
    assert by_code["00791"] == "Nhân viên bán thuốc"
    for name in ("hr_bhxh_insurance_rate_codes", "hr_bhxh_store_region"):
        assert "SYNTHETIC" in _table(pack, name)["description"], name
    rates = {r["rate_code"]: r["ty_le"] for r in _table(pack, "hr_bhxh_insurance_rate_codes")["rows"]}
    assert rates == {"32PT": 32, "05PT": 0.5}  # 99PT is the mock's unknown code
    # the mock's keys: in / not in the tables (one data set drives every golden case)
    (tool,) = load_fixture(AEGIS)["tools"]
    mock_rows = [r for fx in tool["fixture_overrides"].values() for r in fx["data"]]
    stores = {r["store_code"] for r in _table(pack, "hr_bhxh_store_region")["rows"]}
    assert {r["shopOrganCode"] for r in mock_rows} - stores == {"SHOP-MOCK-19"}
    codes = {r["jobCode"] for r in mock_rows}
    assert codes & set(by_code) == {"00991", "00992"}
    assert codes - set(by_code) == {"JOB-MOCK-98", "JOB-MOCK-99"}
    # a duplicated lookup key would MULTIPLY rows (left join) — every key is unique
    for name, key in (("hr_bhxh_job_title_map", "job_code"),
                      ("hr_bhxh_store_region", "store_code"),
                      ("hr_bhxh_insurance_rate_codes", "rate_code"),
                      ("hr_bhxh_address_normalize", "from_text")):
        keys = [str(r[key]).strip() for r in _table(pack, name)["rows"]]
        assert len(keys) == len(set(keys)) and all(keys), name


def test_the_store_region_table_in_the_repo_is_synthetic_only():
    """OQ-12: the real 3,321-store table ("Mapping vùng bảo hiểm") never enters the repo;
    it is loaded per tenant as a table version (POST /admin/pack-tables/{name}/versions)."""
    table = _table(_pack(), "hr_bhxh_store_region")
    assert [c["name"] for c in table["columns"]] == ["store_code", "maqh", "vung_bhxh"]
    assert len(table["rows"]) <= 20
    for row in table["rows"]:
        assert "MOCK" in row["store_code"] and "MOCK" in row["maqh"], row
        assert re.fullmatch(r"Vùng [1-4]", row["vung_bhxh"]), row  # the sheet's own shape
    assert "/admin/pack-tables/" in table["description"]


def test_the_address_pairs_are_the_hr_sheet_and_every_pair_changes_text():
    rows = _table(_pack(), "hr_bhxh_address_normalize")["rows"]
    pairs = {r["from_text"]: r["to_text"] for r in rows}
    assert pairs["Cần Thơ"] == "Thành phố Cần Thơ"
    assert pairs["Phường Hoà Bình"] == "Phường Hòa Bình"
    assert len(pairs) == 18  # 5 provinces + 13 wards of "Mapping tỉnh"
    assert pairs["Hồ Chí Minh"] == "Thành phố Hồ Chí Minh"
    # a place, not a person: the pack-table person-name check must let every cell through
    from services.runtime.workforce_seed.pack_tables import person_like
    assert [t for r in rows for t in (r["from_text"], r["to_text"]) if person_like(t)] == []
    assert all(src != dst and src.strip() == src and dst for src, dst in pairs.items())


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
    assert [i["name"] for i in stored_inputs(definition)] == ["bhxh_template"]
    tpl = next(i for i in definition["inputs"] if i["name"] == "bhxh_template")
    assert (tpl["type"], tpl["required"], tpl["stored"]) == ("file", True, True)
    assert set(header_fingerprint(TEMPLATE.read_bytes())) == {SHEET}


@pytest.mark.parametrize(("fired", "window"), [
    (date(2026, 10, 1), ("2026-08-31", "2026-09-29")),  # kỳ 09 — lastDay 31/08 … 29/09
    (date(2026, 11, 1), ("2026-09-30", "2026-10-30")),  # lastDay 30/09 ⇒ kỳ 10 (R-2)
    (date(2027, 1, 1), ("2026-11-30", "2026-12-30")),
    (date(2027, 2, 1), ("2026-12-31", "2027-01-30")),   # year boundary
])
def test_the_monthly_schedule_fills_the_r2_window(fired, window):
    from services.runtime.relative_date import resolve_run_inputs

    triggers = {t["kind"]: t for t in _wf()["triggers"]}
    assert set(triggers) == {"chat", "schedule"}
    schedule = triggers["schedule"]
    assert (schedule["cron"], schedule["time_zone"]) == ("0 8 1 * *", "Asia/Ho_Chi_Minh")
    got = resolve_run_inputs(schedule["inputs"], fired)
    assert (got["from_date"], got["to_date"]) == window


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


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None):
    workflows = compile_workflows(pack or _pack(), tenant)
    return run_golden(golden, tmp_path, workflows, tenant=tenant,
                      extra={"template_files": {"bhxh_template": TEMPLATE.read_bytes()}})


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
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


def _month_rows(tmp_path: Path, pack: dict | None = None) -> list[dict]:
    _run(tmp_path, GOLDEN / f"{WF}.jsonl", "long_chau", pack)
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
            ws[f"AI{first}"].value) == (datetime(2026, 9, 1), datetime(2026, 9, 1), "GH", "MQH-MOCK-01")
    assert (ws[f"G{first}"].value, ws[f"L{first}"].value) == (
        "Nhân sự khám sàng lọc, Vùng 1",  # the shape of the HR file: "…, Vùng 3"
        "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ")
    assert ws[f"AC{first}"].value is None  # R-18
    assert ws[f"AA{first}"].number_format == "mm/yyyy"  # month marker ⇒ a month (R-6c)
    assert filled.warnings == ()  # every date text was read by its marker's format
    assert ws[f"AJ{by_code['NV-MOCK-0214']}"].value == "Thiếu số sổ BHXH"
    assert ws[f"AB{by_code['NV-MOCK-0213']}"].value == "GL"  # 05PT ⇒ 0,5 ⇒ GL
    lost = by_code["NV-MOCK-0219"]  # SHOP-MOCK-19 is not in the store table: kept, flagged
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


def test_a_store_missing_from_the_table_is_a_reason_for_fo_and_bo_alike(tmp_path):
    """R-15: FO and BO both go through the store table; a missing code names itself in AJ,
    the row stays, AI is empty and G gets no region (never a guessed one)."""
    pack = copy.deepcopy(_pack())
    stores = _table(pack, "hr_bhxh_store_region")
    stores["rows"] = [r for r in stores["rows"] if r["store_code"] != "PB-MOCK-01"]
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, pack)}
    assert len(rows) == 10
    bo = rows["NV-MOCK-0216"]  # BO, PB-MOCK-01
    assert (bo["ghi_chu"], bo["ma_vung"], bo["chuc_danh"]) == (
        "Không tra được mã kho PB-MOCK-01 trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")
    assert rows["NV-MOCK-0217"]["ghi_chu"].startswith("Không tra được mã kho PB-MOCK-01")
    assert rows["NV-MOCK-0211"]["ghi_chu"] == ""  # an FO row in the table is untouched


def test_the_address_follows_the_pairs_table_not_code(tmp_path):
    """R-17: L = shopOrganAddress rewritten by the HR pairs, whole phrases only, an already
    new name kept; HR adding a pair changes the file with no code change."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "shipped")}
    assert rows["NV-MOCK-0212"]["noi_lam_viec"] == "Số 12 Đường Mock, Phường Mock, Thành phố Đà Nẵng"
    assert rows["NV-MOCK-0213"]["noi_lam_viec"] == "Số 13 Đường Mock, Phường Mock, Thành phố Hải Phòng"
    assert rows["NV-MOCK-0216"]["noi_lam_viec"] == "Tầng 3 Toà Mock Một, Phường Mock, Thành phố Hà Nội"
    assert rows["NV-MOCK-0218"]["noi_lam_viec"] == "Số 18 Đường Mock, Xã Chiêm Hóa, Tỉnh Mock"
    assert rows["NV-MOCK-0214"]["noi_lam_viec"] == "Số 14 Đường Mock, Phường Mock, TP Mock"
    pack = copy.deepcopy(_pack())
    pairs = _table(pack, "hr_bhxh_address_normalize")
    pairs["rows"] = [*pairs["rows"], {"from_text": "TP Mock", "to_text": "Thành phố Mock"}]
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "edited", pack)}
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
