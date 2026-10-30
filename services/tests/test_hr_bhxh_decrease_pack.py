"""Hand-written worker pack ``hr-bhxh-decrease`` — báo giảm BHXH do nghỉ việc (D02-LT).

Spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` (T-4, T-5″, T-6). The pack is NOT a
factory pack (no workbook row ⇒ no ``drafts/`` / ``authoring/`` file, B 2026-10-30).

Pinned (red when the property breaks):
  * a v2 pack the loader accepts without a draft; lints clean but for the RAI item A signs;
  * the 12 steps, their library skills and versions; no model step anywhere;
  * the 4 reference tables line up with the mock contract (keys present / absent);
  * the 17 fields the pack selects ARE the ``{{…}}`` markers of the template fixture;
  * the schedule fills the R-2 window (M-2:EOM … D-2) on the 1st of the month;
  * the golden passes every R-8 gate in both tenants, the broken one exits 1, and every
    flagged row stays in the file with its reason in ``ghi_chu`` (AJ);
  * BO workplace: department first, region second, neither ⇒ a reason, never a dropped row;
  * the old ``wf_hr_12`` no longer claims "giảm do nghỉ việc" (authoring overlay intent);
  * PG: installs in both tenants as ``tested``; publish refuses until bound, then publishes.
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
    MODEL_KINDS, PACKS, ROOT, bind_owner_credentials, compile_workflows, compiled_definition,
    install_libraries, publish, realm_roles, run_golden, seed_cli, set_header_names,
    workflow_row,
)

PACK_ID = "hr-bhxh-decrease"
PACK_FILE = f"{PACK_ID}.json"
WF = "wf_hr_bhxh_decrease"
TENANTS = ("fptshop", "long_chau")
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TEMPLATE = GOLDEN / "files" / "d02lt-decrease-marked-template.xlsx"
SHEET = "Giảm - BHXH"
MARKER = re.compile(r"^\s*\{\{([a-z0-9_]+)\}\}\s*$")

STEPS = [  # (step id, skill_id, version) — approval last, after the file (OQ-8)
    ("s01_list_resigned", "mcp_inside_list_resigned_employees", "1.0.0"),
    ("s02a_job_title", "table_lookup", "1.0.0"),
    ("s02b_rate_code", "table_lookup", "1.0.0"),
    ("s03a_bo_by_department", "table_lookup", "1.0.0"),
    ("s03b_bo_by_region", "table_lookup", "1.0.0"),
    ("s04a_workplace", "column_derive", "1.0.1"),
    ("s04b_ward_region", "table_lookup", "1.0.0"),
    ("s05_derive", "column_derive", "1.0.1"),
    ("s06_check", "row_rule_check", "1.2.0"),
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
    assert pack["schema"] == 2 and pack["pack_version"] == "1.0.0"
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
    from tools.mcp_mock import load_fixture

    [server] = _pack()["mcp_servers"]
    assert (server["server_key"], server["allow_tools"], server["delegation_level"]) == (
        "inside", ["list_resigned_employees"], "L0")
    effects = {t["name"]: t["effects"] for t in load_fixture("inside")["tools"]}
    assert effects["list_resigned_employees"] == "read"
    calls = [s for s in compiled_definition(_pack(), WF)["steps"]
             if s.get("activity") == "mcp_call"]
    assert [(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"])
            for s in calls] == [("inside", "list_resigned_employees", "read")]


def test_the_reference_tables_line_up_with_the_mock_contract():
    pack = _pack()
    assert {t["name"] for t in pack["tables"]} == {
        "hr_bhxh_job_title_map", "hr_bhxh_insurance_rate_codes", "hr_bhxh_bo_workplace",
        "hr_bhxh_ward_region"}
    jobs = _table(pack, "hr_bhxh_job_title_map")
    assert len(jobs["rows"]) == 20  # the HR sheet: 20 data rows (OQ-10)
    names = [r["job_name"] for r in jobs["rows"]]
    assert "Bác Sĩ" in names and "Chức Danh Mock Ngoài Bảng" not in names
    for name in ("hr_bhxh_insurance_rate_codes", "hr_bhxh_bo_workplace", "hr_bhxh_ward_region"):
        assert "SYNTHETIC" in _table(pack, name)["description"], name
    rates = {r["rate_code"]: r["ty_le"] for r in _table(pack, "hr_bhxh_insurance_rate_codes")["rows"]}
    assert rates == {"32PT": 32, "05PT": 0.5}  # 99PT is the mock's unknown code
    wards = {r["ward_code"] for r in _table(pack, "hr_bhxh_ward_region")["rows"]}
    assert {"99901", "99902", "99903"} <= wards and "99999" not in wards
    # a duplicated lookup key would MULTIPLY rows (left join) — every key is unique
    for name, key in (("hr_bhxh_job_title_map", "job_name"), ("hr_bhxh_ward_region", "ward_code"),
                      ("hr_bhxh_insurance_rate_codes", "rate_code"),
                      ("hr_bhxh_bo_workplace", "workplace_key")):
        keys = [str(r[key]).strip() for r in _table(pack, name)["rows"]]
        assert len(keys) == len(set(keys)) and all(keys), name


def test_the_selected_fields_are_exactly_the_template_markers():
    steps = _steps()
    selected = [c["as"] for c in steps["s07_select"]["params"]["columns"]]
    assert selected == _template_markers()  # same set AND D02-LT column order
    fill = steps["s08_fill"]["params"]
    assert (fill["sheet"], fill["mode"], fill["template_input"]) == (SHEET, "marker",
                                                                    "bhxh_template")
    # the reason column is produced by the check BEFORE the selection keeps it (ghi_chu = AJ)
    assert steps["s06_check"]["params"]["reason_column"] == "ghi_chu"
    assert steps["s07_select"]["inputs"]["rows"] == "${s06_check.checked}"
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert inputs["bhxh_template"]["type"] == "file" and inputs["bhxh_template"]["required"]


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
    assert ws[f"AA{first}"].number_format == "mm/yyyy"  # month marker ⇒ a month (R-6c)
    assert filled.warnings == ()  # every date text was read by its marker's format
    assert ws[f"AJ{by_code['NV-MOCK-0214']}"].value == "Thiếu số sổ BHXH"
    assert ws[f"AB{by_code['NV-MOCK-0213']}"].value == "GL"  # 05PT ⇒ 0,5 ⇒ GL


def test_bo_workplace_falls_back_to_the_region_then_to_a_reason(tmp_path):
    pack = copy.deepcopy(_pack())
    bo = _table(pack, "hr_bhxh_bo_workplace")
    bo["rows"] = [r for r in bo["rows"] if r["key_kind"] == "region"]  # no department row
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "region", pack)}
    south = rows["NV-MOCK-0216"]  # BO, PB-MOCK-01 / RG-MOCK-02, its own wardCode is ""
    assert south["noi_lam_viec"].startswith("Văn phòng Mock Miền Nam")
    assert (south["ma_vung"], south["chuc_danh"], south["ghi_chu"]) == (
        "MQH-MOCK-04", "Nhân sự khám sàng lọc, Vùng III", "")
    bo["rows"] = [dict(bo["rows"][0], workplace_key="RG-MOCK-99")]  # matches no BO row
    # ⇒ neither department nor region: the row is kept, with a reason
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "none", pack)}
    assert len(rows) == 10
    assert "Nhân viên BO không tra được nơi làm việc" in rows["NV-MOCK-0217"]["ghi_chu"]
    assert rows["NV-MOCK-0211"]["ghi_chu"] == ""  # an FO row never needs the BO table


def test_a_mapped_rate_outside_32_and_0_5_is_a_reason_not_a_blank_plan(tmp_path):
    """R-5 is about the RATE (∉ {32; 0,5}), not only an unmapped code: HR adding a code for
    another rate to the table must not yield a row with an empty AB and no reason."""
    pack = copy.deepcopy(_pack())
    rates = _table(pack, "hr_bhxh_insurance_rate_codes")
    rates["rows"] = [*rates["rows"], {"rate_code": "99PT", "ty_le": 8}]
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, pack)}
    odd = next(r for r in rows.values() if r["ty_le"] == 8)
    assert odd["phuong_an"] == "" and "Tỷ lệ đóng không thuộc 32% hoặc 0,5%" in odd["ghi_chu"]


# ── PG: install → publish refused → bind → published (both tenants) ─────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-inside", "library-table", "library-rules", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["inside"])
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 1
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
