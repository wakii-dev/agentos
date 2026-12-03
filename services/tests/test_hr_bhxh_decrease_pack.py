"""WF-HR-12a — báo giảm BHXH do nghỉ việc (D02-LT), a workflow of the H6 BHXH worker.

Spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` (T-4, T-5″, T-6; v2.1 T-15; v2.2
T-20; v2.3 T-21). Since spec ``hr-bhxh-worker-consolidation`` (R-1/R-3/R-4) the workflow
is no longer a hand-written pack of its own: it is the authoring FRAGMENT
``packs/authoring/fragments/wf_hr_12a.json`` that the factory finish includes
into ``hr-h6-social-insurance`` (one worker "An Xử Lý BHXH", org unit ``hr-operations``),
installed into ``long_chau`` only; the old pack ``hr-bhxh-decrease`` is retired by the
pack sync (manifest ``retired``).

Pinned (red when the property breaks):
  * the H6 pack carries the fragment verbatim (2.4.0: + two-column run form, R-9), long_chau
    only; lints clean but for the RAI item A signs;
  * the 14 steps, their library skills and versions; no model step anywhere;
  * v2.2 (R-19): the three mapping tables come from the sheets of the stored input
    ``bhxh_mapping`` (one ``uploaded_table_intake@1.1.0`` step per sheet: sheet, required
    columns, text columns, unique key); the pack keeps ONE table (rate codes, REAL since
    v2.3: 32PT → 32, 05PT / 5PT → 0,5, R-22); the repo's mapping workbook is SYNTHETIC
    (same sheet + header names as the HR file "Mapping HR-12"); the job title is keyed by
    job CODE (R-16), the address pairs come from the TWO side-by-side tables of
    "Mapping tỉnh" (province, then ward — R-17); a number code of the sheet is read as
    text; a missing column / duplicated code stops the run naming the sheet and the
    column / value;
  * the 17 fields the pack selects ARE the ``{{…}}`` markers of the template fixture
    (sheet "Giảm BHXH"; AC has no marker, R-18); template + mapping inputs are ``stored``;
  * no schedule trigger (B 2026-10-31: manual runs only, OQ-14 deferred);
  * the golden passes every R-8 gate in long_chau, the broken one exits 1, and every
    flagged row stays in the file with its reason in ``ghi_chu`` (AJ);
  * v2.3 (R-21): the region + Mã Vùng BHXH are looked up by the Inside ward code
    ``wardCode`` (FO and BO alike); a ward code missing from the sheet (or empty) ⇒ a
    reason naming the code (``(trống)`` when empty), never a dropped row; a rate code
    that decodes outside {32; 0,5} ⇒ AB empty + "Tỷ lệ đóng chưa xác định được" (R-22);
    the name is "HR-12a - Giảm BHXH do nghỉ việc" (R-23), id ``wf_hr_12a`` since R-13;
  * the title and the address follow the HR sheets, not code;
  * the old generic ``wf_hr_12`` is not deployed any more (R-13, overlay ``deploy: false``);
  * s01 reads aegis ``lc-inside-hr.getResignedEmployees`` (R-14) with the requester's token;
  * PG: installs into long_chau as ``tested`` and publishes with no owner credential
    (``token_strategy: user``, as the aegis leave servers; scheduled runs = OQ-14); fptshop
    gets no instance — both PG cases live in ``test_hr_bhxh_worker_consolidation.py``.
"""
from __future__ import annotations

import asyncio
import copy
import io
import json
import re
import sys
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    MODEL_KINDS, PACKS, ROOT, compile_workflows, compiled_definition,
    realm_roles, run_golden,
)

PACK_ID = "hr-h6-social-insurance"  # the H6 BHXH worker (consolidation R-1)
PACK_FILE = f"{PACK_ID}.json"
WF = "wf_hr_12a"
FRAGMENT = PACKS / "authoring" / "fragments" / f"{WF}.json"
AEGIS, AEGIS_TOOL = "lc-inside-hr", "getResignedEmployees"  # R-14 (CI probe 2026-10-31)
MATERNITY_TOOL = "getMaternityLeaveEmployees"  # HR-12b, same server (spec hr-12b R-1)
INCREASE_WF = "wf_hr_12c"  # HR-12c, third fragment (spec hr-12c)
INCREASE_TOOL = "getFirstContractEmployees"  # HR-12c, same server (aegis 17f0dbd)
RETURN_WF = "wf_hr_12d"  # HR-12d, fourth fragment (spec hr-12d)
RETURN_TOOL = "getMaternityEndEmployees"  # HR-12d, same server (aegis a435a8a6)
SALARY_WF = "wf_hr_12e"  # HR-12e, fifth fragment (spec hr-12e)
SALARY_TOOL = "getSalaryChangeEmployees"  # HR-12e, same server (aegis working tree 2026-11-05)
LONG_LEAVE_WF = "wf_hr_12f"  # HR-12f, sixth fragment (spec hr-12f)
TENANTS = ("fptshop", "long_chau")  # the H6 pack's deployment
WF_TENANTS = TENANTS  # HR-12a..f: both tenants since hr-12-fptshop-tenant R-1 (was long_chau, consolidation R-3)
GOLDEN_TENANTS = ("long_chau",)  # the synthetic goldens mock the LC servers; FPT Shop: R-8 test
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
TEMPLATE = GOLDEN / "files" / "d02lt-decrease-marked-template.xlsx"
SHEET = "Giảm BHXH"  # the real HR sheet name (v2.1)
MAPPING = GOLDEN / "files" / "hr12-bhxh-mapping-synthetic.xlsx"  # SYNTHETIC (R-19)
WARD_SHEET, JOB_SHEET, ADDR_SHEET = "Mã Vùng BHXH", "Chức danh", "Mapping tỉnh"  # v2.3
VUNG, MA_VUNG = "Vùng BHXH", "Mã Vùng BHXH"  # headers of the ward sheet (R-21)
PROVINCE = ("Tỉnh trên Inside", "Tên Tỉnh mới")  # table A–B of "Mapping tỉnh"
WARD = ("Phường trên inside", "Phường mapping")  # table D–E, beside it (column C empty)
NAME = "HR-12a - Giảm BHXH do nghỉ việc"  # R-23 (the workflow name)
PERSONA = "An Xử Lý BHXH"  # the ONE H6 worker (consolidation R-1); persona_name.py
ORG_UNIT = "hr-operations"  # org_seed.ORG_TREE slug (consolidation R-1)
INTAKES = {  # step id → (sheet, required columns, text columns, unique key)
    "s02m_ward_region_table": (WARD_SHEET, ["wardCode", MA_VUNG, VUNG], ["wardCode", MA_VUNG],
                               "wardCode"),
    "s02j_job_title_table": (JOB_SHEET, ["Mã chức danh", "Chức danh chuyển đổi"],
                             ["Mã chức danh"], "Mã chức danh"),
    "s02t_address_table": (ADDR_SHEET, [*PROVINCE, *WARD], None, None),
}
MARKER = re.compile(r"^\s*\{\{([a-z0-9_]+)\}\}\s*$")

#: The source skill each tenant binds s01 to (hr-12-fptshop-tenant R-3); the golden runs LC.
SOURCE_LC = "mcp_lc_inside_hr_get_resigned_employees"
STEPS = [  # (step id, skill_id, version) — approval last, after the file (OQ-8)
    ("s01_list_resigned", "mcp_${tenant.hr_inside}_get_resigned_employees", "1.0.0"),  # #2540
    ("s02m_ward_region_table", "uploaded_table_intake", "1.1.0"),  # the HR sheets (R-19)
    ("s02j_job_title_table", "uploaded_table_intake", "1.1.0"),
    ("s02t_address_table", "uploaded_table_intake", "1.1.0"),
    ("s02a_job_title", "table_lookup", "1.0.0"),
    ("s02b_rate_code", "table_lookup", "1.0.0"),
    ("s03_ward_region", "table_lookup", "1.0.0"),  # by wardCode (R-21)
    ("s04_address", "column_derive", "1.1.0"),  # replace_by_table ×2 (R-17)
    ("s05_derive", "column_derive", "1.0.1"),
    ("s06_check", "row_rule_check", "1.2.0"),
    ("s06b_ward_note", "column_derive", "1.0.1"),  # the ward code into its reason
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


def test_the_h6_pack_carries_the_fragment_in_both_tenants():
    """Consolidation R-1/R-3/R-4/R-9: HR-12a is the authoring fragment the H6 finish
    includes VERBATIM (2.4.0 = 2.3.1 + the two-column run form — a changed definition needs
    a new version, the loader keeps a published one immutable); the H6 worker is the one
    BHXH worker, in ``hr-operations``; HR-12a..12f and WF-HR-08 install into both tenants
    (hr-12-fptshop-tenant R-1, R-8); the old pack file is gone and the generic WF-HR-12 is not
    deployed (R-13)."""
    from services.runtime.workforce_seed import pack_v2
    from services.runtime.workforce_seed.loader import available_packs, load_pack

    pack = load_pack(PACK_ID)  # every offline check of the loader (one entry point)
    assert PACK_ID in available_packs() and "hr-bhxh-decrease" not in available_packs()
    assert not (PACKS / "hr-bhxh-decrease.json").exists()
    assert pack["schema"] == 2 and pack["pack_version"] == "1.6.0"  # + FPT Shop servers (#2540)
    overlay = json.loads((PACKS / "authoring" / PACK_FILE).read_text(encoding="utf-8"))
    assert overlay["include_workflows"] == [WF, "wf_hr_12b", INCREASE_WF, RETURN_WF, SALARY_WF,
                                           LONG_LEAVE_WF]
    fragment = json.loads(FRAGMENT.read_text(encoding="utf-8"))
    assert _wf(pack) == fragment["workflow"]  # verbatim: the finish adds nothing
    assert fragment["tenants"] == list(WF_TENANTS)
    assert {f"workflow:{WF}", "workflow:wf_hr_12b"} <= set(pack["intent_labels"])
    worker = pack["worker"]
    assert (worker["worker_id"], worker["delegation_level"]) == ("wk_hr_h6", 3)
    assert (worker["display_name"], worker["org_unit"]) == (PERSONA, ORG_UNIT)
    assert _wf(pack)["version"] == "2.5.0"  # 2.4.0 (form.columns, R-9) + AA day-15 rule (#1981)
    assert _wf(pack)["definition"]["form"] == {"columns": 2}
    assert pack["deployment"]["tenants"] == list(TENANTS)
    assert "workflow_tenants" not in pack["deployment"]  # every workflow, every tenant
    assert [w["id"] for w in pack["workflows"]] == [
        "wf_hr_08", WF, "wf_hr_12b", INCREASE_WF, RETURN_WF, SALARY_WF, LONG_LEAVE_WF]
    assert "workflow:wf_hr_12" not in pack["intent_labels"]
    for wf_id in (WF, "wf_hr_12b", INCREASE_WF, RETURN_WF, SALARY_WF, LONG_LEAVE_WF):
        assert pack_v2.workflow_scope(pack, wf_id) == list(WF_TENANTS), wf_id
    assert pack_v2.workflow_scope(pack, "wf_hr_08") == list(TENANTS)



def test_the_name_is_hr_12a_and_the_technical_id_is_wf_hr_12a():
    """R-23: the workflow name a person reads is "HR-12a - …" ("(D02-LT)" left the name);
    the worker keeps a persona name (the shared rule ``persona_name.py``, B 2026-11-02) —
    since the consolidation the H6 worker's, whose description names every job it does;
    the workflow description and the approval summary start with the business name; the
    workflow id is ``wf_hr_12a`` (R-13, was ``wf_hr_bhxh_decrease``)."""
    from services.runtime.workers.persona_name import validate_persona_name

    pack = _pack()
    wf = _wf(pack)
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert pack["worker"]["display_name"] == validate_persona_name(PERSONA)
    assert "D02-LT" not in NAME
    assert (pack["pack_id"], pack["worker"]["worker_id"], wf["id"],
            wf["definition"]["workflow_id"]) == (PACK_ID, "wk_hr_h6", WF, WF)
    summary = _steps(pack)["s09_approval"]["payload"]["summary"]
    for text in (wf["description"], summary):
        assert text.startswith("Giảm BHXH do nghỉ việc"), text
    description = pack["worker"]["description"]
    for job in ("chế độ BHXH", "tăng/giảm BHXH", "nghỉ việc", "nghỉ thai sản"):
        assert job in description, job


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
    compiled = compiled_definition(_pack(), WF, "long_chau")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS


def test_one_read_tool_and_nothing_is_submitted():
    """R-14: the one call is aegis ``lc-inside-hr.getResignedEmployees`` (read, L0), dialled
    at its own URL (the kind mock here; AGENTOS_MCP_AEGIS_BASE_URL on CI) with the
    requester's token, as the aegis leave servers (e3d2f0c9; a scheduled run = OQ-14)."""
    from tools.mcp_mock import load_fixture

    server = next(s for s in _pack()["mcp_servers"] if s["server_key"] == AEGIS)
    assert {k: server[k] for k in ("server_key", "transport", "token_strategy",
                                   "delegation_level", "allow_tools", "base_url")} == {
        "server_key": AEGIS, "transport": "aegis", "token_strategy": "user",
        "delegation_level": "L0",
        "allow_tools": sorted([AEGIS_TOOL, MATERNITY_TOOL, INCREASE_TOOL, RETURN_TOOL, SALARY_TOOL]),
        "base_url": f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}"}
    effects = {t["name"]: t["effects"] for t in load_fixture(AEGIS)["tools"]}
    # the mock also serves HR-16's getCoreEmployeesByShopChange; this pack does not allow it
    # (HR-12f's getLongLeaveEmployees is on aegis lc-hr-long-leave, spec hr-12f, GitLab #2401)
    # (HR-07a's getEmployeeProfilesByCodes is on aegis lc-hr-profile, spec hr-07a AD-27)
    assert effects == dict.fromkeys(
        (AEGIS_TOOL, MATERNITY_TOOL, INCREASE_TOOL, RETURN_TOOL, SALARY_TOOL,
         "getCoreEmployeesByShopChange"), "read")
    calls = [s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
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
    [call] = [s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
              if s.get("activity") == "mcp_call"]
    assert call["inputs"]["arguments"] == {"fromDate": "${from_date}", "toDate": "${to_date}"}
    tool = next(t for t in mock.load_fixture(AEGIS)["tools"] if t["name"] == AEGIS_TOOL)
    assert set(call["inputs"]["arguments"]) == set(tool["input_schema"]["properties"]) \
        == set(tool["input_schema"]["required"])
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if e["skill_id"] == SOURCE_LC and e["version"] == STEPS[0][2])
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
    pack-table cap); the steps bind the intake steps, never ``${table.*}`` of a gone table.
    R-22: the rate table is REAL data (HR confirmed 2026-11-02). The fragment carries that
    ONE table (the H6 pack's other table is WF-HR-08's)."""
    pack = _pack()
    fragment = json.loads(FRAGMENT.read_text(encoding="utf-8"))
    assert [t["name"] for t in fragment["tables"]] == ["hr_bhxh_insurance_rate_codes"]
    assert _table(pack, "hr_bhxh_insurance_rate_codes") == fragment["tables"][0]
    rate = _table(pack, "hr_bhxh_insurance_rate_codes")
    assert (rate["provenance"], rate["version"]) == ("real", "1.1.0")
    assert "SYNTHETIC" not in rate["description"].upper()
    assert {r["rate_code"]: r["ty_le"] for r in rate["rows"]} == {
        "32PT": 32, "05PT": 0.5, "5PT": 0.5}
    text = json.dumps(_wf(pack), ensure_ascii=False)
    assert set(re.findall(r"\$\{table\.([a-z0-9_]+)\}", text)) == {"hr_bhxh_insurance_rate_codes"}
    steps = _steps(pack)
    assert steps["s02a_job_title"]["inputs"]["reference"] == "${s02j_job_title_table.rows}"
    assert steps["s02a_job_title"]["params"] == {"left_on": ["jobCode"],
                                                 "right_on": ["Mã chức danh"]}
    assert steps["s03_ward_region"]["inputs"]["reference"] == "${s02m_ward_region_table.rows}"
    assert steps["s03_ward_region"]["params"] == {"left_on": ["wardCode"],
                                                  "right_on": ["wardCode"]}
    assert steps["s04_address"]["inputs"]["replacements"] == "${s02t_address_table.rows}"
    assert [(d["op"], d["column"], d["as"], d["table"], d["from"], d["to"])
            for d in steps["s04_address"]["params"]["derivations"]] == [
        ("replace_by_table", "shopOrganAddress", "dia_chi_theo_tinh", "replacements", *PROVINCE),
        ("replace_by_table", "dia_chi_theo_tinh", "noi_lam_viec", "replacements", *WARD)]
    for consumer, intake in (("s02a_job_title", "s02j_job_title_table"),
                             ("s03_ward_region", "s02m_ward_region_table"),
                             ("s04_address", "s02t_address_table")):
        assert intake in steps[consumer]["depends_on"], consumer
    # the region header is consumed in ONE derivation (and required by its intake step)
    uses = [d for s in _wf(pack)["definition"]["steps"]
            for d in (s.get("params") or {}).get("derivations") or []
            if f"'{VUNG}'" in json.dumps(d, ensure_ascii=False)]
    assert uses == [{"as": "vung_bhxh", "expr": f"col['{VUNG}']"}]
    # no store-code lookup is left (R-21 replaces R-15)
    assert "Mã kho" not in text and "Mã QH" not in text
    ma_vung = next(c for c in steps["s07_select"]["params"]["columns"] if c["as"] == "ma_vung")
    assert ma_vung["field"] == MA_VUNG


def test_one_intake_step_per_sheet_reads_the_stored_mapping_input():
    """Stage-1 contract: ``"${bhxh_mapping?}"`` (the ``?`` lets a run without a file reach
    the saved version), the sheet by its HR name, the checks declared per step."""
    steps = _steps()
    for sid, (sheet, required, text, key) in INTAKES.items():
        step = steps[sid]
        assert step["skill_ref"] == {"skill_id": "uploaded_table_intake", "version": "1.1.0"}
        assert step["inputs"] == {"file": "${bhxh_mapping?}"} and step["depends_on"] == []
        expected = {"sheet": sheet, "required_columns": required}
        if text:
            expected["text_columns"] = text
        if key:
            expected["unique_key"] = key
        assert step["params"] == expected, sid
    mapping = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "bhxh_mapping")
    assert {k: mapping[k] for k in ("type", "required", "stored", "accept", "provenance")} == {
        "type": "file", "required": True, "stored": True, "accept": ".xlsx",
        "provenance": "synthetic"}  # real after HR saves the file on CI (T-17)
    assert mapping["label"] == "File quy đổi BHXH (vùng theo mã phường, chức danh, tỉnh/phường)"
    for sheet in (WARD_SHEET, JOB_SHEET, ADDR_SHEET, *PROVINCE, *WARD):
        assert sheet in mapping["note"], sheet


def test_the_mapping_fixture_has_the_hr_sheets_and_headers_and_no_real_row():
    """The repo workbook is SYNTHETIC: the sheet + header names of the HR file "Mapping
    HR-12" (so a step that works on it works on the HR file), ward codes / Mã Vùng BHXH that
    are 99xxx (or 0999x), place names that say Mock — no real ward."""
    from openpyxl import load_workbook

    wb = load_workbook(MAPPING, read_only=True)
    assert wb.sheetnames == [WARD_SHEET, JOB_SHEET, ADDR_SHEET]
    wards = _sheet_rows(WARD_SHEET)
    assert list(wards[0]) == ["wardCode", "Tên phường Insde", MA_VUNG,
                              "Tên Xã/phường/đặc khu BHXH", "Tên Tỉnh /TP", VUNG, "Mã tỉnh KCB",
                              "Mã nơi KCB", "Tên nơi KCB"]
    for row in wards:
        code, region = str(row["wardCode"]), str(row[MA_VUNG])
        assert re.fullmatch(r"99\d{3}|0999\d", code), row
        assert re.fullmatch(r"99\d{6}", region), row
        assert re.fullmatch(r"Vùng [1-4]", row[VUNG]) and "Mock" in row["Tên phường Insde"], row
    assert any(isinstance(r["wardCode"], int) for r in wards)  # an Excel number code
    assert any(isinstance(r["wardCode"], str) and r["wardCode"].startswith("0")
               for r in wards)  # a text code with its leading zero
    assert list(_sheet_rows(JOB_SHEET)[0]) == ["Mã chức danh", "Chức danh", "Chức danh chuyển đổi"]
    # "Mapping tỉnh": two tables side by side (A–B, C empty, D–E), the province one shorter
    pairs = _sheet_rows(ADDR_SHEET)
    assert list(pairs[0]) == [*PROVINCE, None, *WARD]
    provinces = [(r[PROVINCE[0]], r[PROVINCE[1]]) for r in pairs if r[PROVINCE[0]]]
    ward_pairs = [(r[WARD[0]], r[WARD[1]]) for r in pairs if r[WARD[0]]]
    assert len(provinces) < len(ward_pairs) == len(pairs)
    assert all(r[PROVINCE[0]] is None and r[PROVINCE[1]] is None
               for r in pairs[len(provinces):])  # blank on both sides below the short table
    # the mock's ward codes: in / not in the sheet (one data set drives every golden case)
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == AEGIS_TOOL)
    mock_rows = [r for fx in tool["fixture_overrides"].values() for r in fx["data"]]
    codes = {str(r["wardCode"]) for r in wards}
    assert {r["wardCode"] for r in mock_rows} - codes == {"99999", ""}
    assert {r["wardCode"] for r in mock_rows} & codes == {"99901", "99902", "99903"}
    jobs = {r["Mã chức danh"]: r["Chức danh chuyển đổi"] for r in _sheet_rows(JOB_SHEET)}
    assert all(isinstance(c, str) and re.fullmatch(r"\d{5}", c) for c in jobs)  # leading 0
    assert {r["jobCode"] for r in mock_rows} & set(jobs) == {"00991", "00992"}
    assert {r["jobCode"] for r in mock_rows} - set(jobs) == {"JOB-MOCK-98", "JOB-MOCK-99"}
    # a place, not a person: every address cell passes the person-name check
    from services.runtime.workforce_seed.pack_tables import person_like
    cells = [v for pair in (*provinces, *ward_pairs) for v in pair]
    assert [v for v in cells if person_like(v)] == []
    assert all(a != b for a, b in (*provinces, *ward_pairs))


def test_the_selected_fields_are_exactly_the_template_markers():
    steps = _steps()
    selected = [c["as"] for c in steps["s07_select"]["params"]["columns"]]
    assert selected == _template_markers()  # same set AND D02-LT column order
    fill = steps["s08_fill"]["params"]
    assert (fill["sheet"], fill["mode"], fill["template_input"]) == (SHEET, "marker",
                                                                    "bhxh_template")
    # the reason column is produced by the check BEFORE the selection keeps it (ghi_chu = AJ)
    assert steps["s06_check"]["params"]["reason_column"] == "ghi_chu"
    assert steps["s06b_ward_note"]["inputs"]["rows"] == "${s06_check.checked}"
    assert steps["s07_select"]["inputs"]["rows"] == "${s06b_ward_note.rows_derived}"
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


def test_intent_is_the_decrease_only():
    intent = _wf()["intent"]
    assert len(intent["examples"]) >= 8 and len(intent["negative_examples"]) >= 3
    assert not any("tăng" in t for t in intent["examples"])
    assert any(t.startswith("báo tăng BHXH") for t in intent["negative_examples"])


# ── offline: the golden on the fake engine (real ops, real mock contract) ────


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None,
         mapping: bytes | None = None, template: Path = TEMPLATE, template_input: str = "bhxh_template",
         *, intakes: Mapping[str, str] | None = None, templates: Mapping[str, Path] | None = None):
    """The golden on the fake engine, ``template`` = that workflow's marked D02-LT (run input
    ``template_input``; HR-12e names its own). The fake
    engine reads only CSV uploads into rows, so each intake step's ``file`` is bound
    (``bindings``) to the REAL upload bridge (``materialize_upload_inputs``: sheet + text dtypes) over the uploaded mapping workbook —
    or ``mapping`` (an edited copy) — then the REAL interpreter runs the step.
    ``intakes`` = intake step id → the run input it reads (default: :data:`INTAKES` on
    ``bhxh_mapping``); ``templates`` = run input → marked template (default:
    ``{template_input: template}``) — HR-07a has 3 intakes on 2 inputs and 5 templates."""
    from services.api import config
    from services.runtime.ai.eval import workflow_golden_run as runner
    from services.runtime.ai.eval import workflow_golden_score as scorer
    from services.runtime.ai.eval.workflow_golden_data import load_golden
    from services.runtime.specs.upload_data import materialize_upload_inputs
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    workflows = compile_workflows(pack or _pack(), tenant)
    intakes = intakes or dict.fromkeys(INTAKES, "bhxh_mapping")
    templates = templates or {template_input: template}
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    held: dict[str, GoldenEngine] = {}

    def reader(spec: dict, sid: str):
        def read(vars_: dict):
            key = vars_[intakes[sid]]
            local = uploads / f"{vars_['run_id']}-{sid}.xlsx"
            local.write_bytes(mapping if mapping is not None else held["engine"].uploads[key])
            return materialize_upload_inputs(spec, {"file": str(local)}, run_id=vars_["run_id"],
                                             step_id=sid)["file"]
        return read

    bindings = {c.canonical: {s["id"]: {"file": reader(s["config"]["skill_spec"], s["id"])}
                              for s in c.definition["steps"] if s["id"] in intakes}
                for c in workflows.values()}
    mocks = GoldenMocks(load_golden(golden).config["mock_servers"])
    engine = held["engine"] = GoldenEngine(
        workflows, mocks, tenant=tenant, bindings=bindings,
        extra={"template_files": {name: path.read_bytes() for name, path in templates.items()}})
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


@pytest.mark.parametrize("tenant", GOLDEN_TENANTS)
def test_the_golden_passes_every_r8_gate_in_its_tenant(tmp_path, tenant):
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
    assert sum(1 for v in reasons.values() if v) == 6 and reasons["NV-MOCK-0212"] == ""
    filled = fill_marker_template(pd.DataFrame(rows), TEMPLATE.read_bytes(), sheet=SHEET)
    assert filled.rows == 10
    ws = load_workbook(io.BytesIO(filled.content))[SHEET]
    by_code = {ws.cell(r, 1).value: r for r in range(7, 17)}
    first = by_code["NV-MOCK-0211"]  # lastDay 31/08 ⇒ Z 01/09, kỳ 09 (R-2 month boundary)
    assert (ws[f"Z{first}"].value, ws[f"AA{first}"].value, ws[f"AB{first}"].value,
            ws[f"AI{first}"].value) == (datetime(2026, 9, 1), datetime(2026, 9, 1), "GH",
                                         "99000001")  # Excel number 99000001 ⇒ the text code
    # (ward 99901 is an Excel NUMBER in the sheet: read as text, it matches Inside "99901")
    assert (ws[f"G{first}"].value, ws[f"L{first}"].value) == (
        "Nhân sự khám sàng lọc, Vùng 1",  # the shape of the HR file: "…, Vùng 3"
        "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ")
    assert ws[f"AC{first}"].value is None  # R-18
    assert ws[f"AA{first}"].number_format == "mm/yyyy"  # month marker ⇒ a month (R-6c)
    assert filled.warnings == ()  # every date text was read by its marker's format
    assert ws[f"AJ{by_code['NV-MOCK-0214']}"].value == "Thiếu số sổ BHXH"
    assert ws[f"AB{by_code['NV-MOCK-0213']}"].value == "GL"  # 05PT ⇒ 0,5 ⇒ GL
    odd = by_code["NV-MOCK-0218"]  # 99PT is not in the rate table (R-22)
    assert (ws[f"AB{odd}"].value, ws[f"AJ{odd}"].value) == (None, "Tỷ lệ đóng chưa xác định được")
    lost = by_code["NV-MOCK-0219"]  # ward 99999 is not in the ward sheet: kept, flagged
    assert (ws[f"AJ{lost}"].value, ws[f"AI{lost}"].value, ws[f"G{lost}"].value) == (
        "Không tra được mã phường 99999 trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")
    empty = by_code["NV-MOCK-0216"]  # BO, Inside sent an empty wardCode
    assert (ws[f"AJ{empty}"].value, ws[f"AI{empty}"].value, ws[f"G{empty}"].value) == (
        "Không tra được mã phường (trống) trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")


def test_the_job_title_is_keyed_by_code_and_an_unknown_code_keeps_the_inside_name(tmp_path):
    """R-16 / OQ-9: the code decides, the Inside name is kept (no reason) when the code is
    not in the map — even when that NAME is in it (0215 "Bác Sĩ" with JOB-MOCK-98)."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path)}
    assert rows["NV-MOCK-0213"]["chuc_danh"] == "Nhân viên thực hành tiêm chủng, Vùng 1"
    assert rows["NV-MOCK-0215"]["chuc_danh"] == "Bác Sĩ, Vùng 1"
    assert rows["NV-MOCK-0212"]["chuc_danh"] == "Chức Danh Mock Ngoài Bảng, Vùng 2"
    assert rows["NV-MOCK-0212"]["ghi_chu"] == ""


def _drop_ward(code: str):
    def edit(ws) -> None:
        [row] = [r for r in range(2, ws.max_row + 1) if str(ws.cell(r, 1).value) == code]
        ws.delete_rows(row)
    return edit


def test_a_ward_missing_from_the_sheet_is_a_reason_for_fo_and_bo_alike(tmp_path):
    """R-21: FO and BO both go through the ward sheet by ``wardCode``; a missing code names
    itself in AJ, the row stays, AI is empty and G gets no region (never a guessed one)."""
    mapping = _edited_mapping(WARD_SHEET, _drop_ward("99903"))
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, mapping=mapping)}
    assert len(rows) == 10
    bo = rows["NV-MOCK-0217"]  # BO (PB-MOCK-01), ward 99903
    assert (bo["ghi_chu"], bo["ma_vung"], bo["chuc_danh"]) == (
        "Không tra được mã phường 99903 trong bảng vùng bảo hiểm", None,
        "Nhân sự khám sàng lọc")
    assert rows["NV-MOCK-0211"]["ghi_chu"] == ""  # an FO row in the sheet is untouched
    assert rows["NV-MOCK-0211"]["ma_vung"] == "99000001"
    fo = rows["NV-MOCK-0219"]  # FO, ward 99999 (never in the sheet)
    assert fo["ghi_chu"] == "Không tra được mã phường 99999 trong bảng vùng bảo hiểm"


def test_the_region_follows_the_ward_code_not_the_store(tmp_path):
    """R-21 replaces R-15: two employees of ONE store (PB-MOCK-01) with different ward codes
    get the region of their own ward; HR editing a region in the sheet changes the file."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "shipped")}
    assert rows["NV-MOCK-0217"]["chuc_danh"].endswith(", Vùng 3")  # ward 99903
    assert rows["NV-MOCK-0216"]["ma_vung"] is None  # same store, empty ward code

    def edit(ws) -> None:
        [row] = [r for r in range(2, ws.max_row + 1) if str(ws.cell(r, 1).value) == "99903"]
        ws.cell(row, 6).value = "Vùng 2"
    mapping = _edited_mapping(WARD_SHEET, edit)
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "edited", mapping=mapping)}
    assert rows["NV-MOCK-0217"]["chuc_danh"] == "Nhân sự khám sàng lọc, Vùng 2"


def test_the_address_follows_the_hr_sheet_not_code(tmp_path):
    """R-17: L = shopOrganAddress rewritten by the province table (A–B) then the ward table
    (D–E) of "Mapping tỉnh", whole phrases only, an already new name kept; HR adding a pair
    to either table changes the file, no code."""
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "shipped")}
    assert rows["NV-MOCK-0211"]["noi_lam_viec"] == \
        "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ"  # ward AND province
    assert rows["NV-MOCK-0212"]["noi_lam_viec"] == "Số 12 Đường Mock, Phường Mock, Thành phố Đà Nẵng"
    assert rows["NV-MOCK-0213"]["noi_lam_viec"] == "Số 13 Đường Mock, Phường Mock, Thành phố Hải Phòng"
    assert rows["NV-MOCK-0216"]["noi_lam_viec"] == "Tầng 3 Toà Mock Một, Phường Mock, Thành phố Hà Nội"
    assert rows["NV-MOCK-0218"]["noi_lam_viec"] == "Số 18 Đường Mock, Xã Chiêm Hóa, Tỉnh Mock"
    assert rows["NV-MOCK-0214"]["noi_lam_viec"] == "Số 14 Đường Mock, Phường Mock, TP Mock"

    def edit(ws) -> None:  # a province in the first free row of A–B, a ward pair at the end
        free = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value is None)
        ws.cell(free, 1).value, ws.cell(free, 2).value = "TP Mock", "Thành phố Mock"
        ws.append([None, None, None, "Phường Mock", "Phường Mock Mới Lập"])
    mapping = _edited_mapping(ADDR_SHEET, edit)
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "edited", mapping=mapping)}
    assert rows["NV-MOCK-0214"]["noi_lam_viec"] == \
        "Số 14 Đường Mock, Phường Mock Mới Lập, Thành phố Mock"


def test_a_mapped_rate_outside_32_and_0_5_is_a_reason_not_a_blank_plan(tmp_path):
    """R-5 / R-22 are about the RATE (∉ {32; 0,5}), not only an unmapped code: HR adding a
    code for another rate to the table must not yield a row with an empty AB and no reason;
    the real 5PT code decodes to 0,5 ⇒ GL."""
    pack = copy.deepcopy(_pack())
    rates = _table(pack, "hr_bhxh_insurance_rate_codes")
    rates["rows"] = [*rates["rows"], {"rate_code": "99PT", "ty_le": 8}]
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path, pack)}
    odd = next(r for r in rows.values() if r["ty_le"] == 8)
    assert odd["phuong_an"] == "" and odd["ghi_chu"] == "Tỷ lệ đóng chưa xác định được"
    pack = copy.deepcopy(_pack())
    for row in _table(pack, "hr_bhxh_insurance_rate_codes")["rows"]:
        if row["rate_code"] == "05PT":
            row["rate_code"] = "5PT-ALIAS"  # 0213 (05PT) now unmapped
    rows = {r["ma_nv"]: r for r in _month_rows(tmp_path / "unmapped", pack)}
    assert (rows["NV-MOCK-0213"]["phuong_an"], rows["NV-MOCK-0213"]["ghi_chu"]) == (
        "", "Tỷ lệ đóng chưa xác định được")
    rate = {r["rate_code"]: r["ty_le"] for r in _table(_pack(), "hr_bhxh_insurance_rate_codes")
            ["rows"]}
    assert rate["5PT"] == rate["05PT"] == 0.5


def _intake(sid: str, content: bytes, tmp_path: Path):
    """One intake step on ``content`` through the REAL upload bridge + interpreter."""
    from services.api import config
    from services.runtime.specs.upload_data import materialize_upload_inputs
    from services.tests._golden_fake_engine import _interpret

    spec = next(s for s in compiled_definition(_pack(), WF, "long_chau")["steps"]
                if s["id"] == sid)["config"]["skill_spec"]
    local = tmp_path / f"{sid}.xlsx"
    local.write_bytes(content)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "UPLOAD_DIR", tmp_path)
        inputs = materialize_upload_inputs(spec, {"file": str(local)}, run_id="r", step_id=sid)
    return _interpret(spec, inputs, "r", sid)["rows"]


def test_number_codes_of_the_sheet_are_read_as_text_and_codes_keep_their_zeros(tmp_path):
    """R-19 / R-21: Excel stores some wardCode / Mã Vùng BHXH cells as numbers ⇒ ``"99901"``
    / ``"99000001"`` (never ``99901.0``) so a text key matches Inside; a text ward code
    and a text job code keep their leading zero."""
    wards = {r["wardCode"]: r for r in _intake("s02m_ward_region_table", MAPPING.read_bytes(),
                                               tmp_path)}
    assert wards["99901"][MA_VUNG] == "99000001" and wards["99901"][VUNG] == "Vùng 1"
    assert wards["09990"][MA_VUNG] == "99000004"  # the leading zero is kept
    assert all(isinstance(code, str) for code in wards)
    assert all(isinstance(r[MA_VUNG], str) for r in wards.values())
    jobs = _intake("s02j_job_title_table", MAPPING.read_bytes(), tmp_path)
    assert [r["Mã chức danh"] for r in jobs] == ["00991", "00992", "09901"]
    pairs = _intake("s02t_address_table", MAPPING.read_bytes(), tmp_path)
    assert {r[PROVINCE[0]]: r[PROVINCE[1]] for r in pairs if r[PROVINCE[0]]}["Cần Thơ"] == \
        "Thành phố Cần Thơ"
    assert {r[WARD[0]]: r[WARD[1]] for r in pairs}["Phường Hoà Bình"] == "Phường Hòa Bình"


@pytest.mark.parametrize(("sid", "sheet", "column"), [
    ("s02m_ward_region_table", WARD_SHEET, "wardCode"),
    ("s02m_ward_region_table", WARD_SHEET, MA_VUNG),
    ("s02m_ward_region_table", WARD_SHEET, VUNG),
    ("s02j_job_title_table", JOB_SHEET, "Chức danh chuyển đổi"),
    ("s02t_address_table", ADDR_SHEET, PROVINCE[1]),
    ("s02t_address_table", ADDR_SHEET, WARD[1]),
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


def test_a_duplicated_ward_code_stops_the_run_naming_the_value(tmp_path):
    """R-19 / R-21: a left join on a duplicated key would MULTIPLY employee rows — the intake
    stops first, naming the code (after text coercion: the number 99901 = the text "99901")."""
    from services.runtime.operations.base import OperationError

    mapping = _edited_mapping(WARD_SHEET, lambda ws: ws.append(
        ["99901", "Phường Mock trùng", 99000002, "Phường Mock trùng", "Tỉnh Mock", "Vùng 2", 99,
         None, None]))
    with pytest.raises(OperationError) as err:
        _intake("s02m_ward_region_table", mapping, tmp_path)
    assert "'99901'" in str(err.value) and "wardCode" in str(err.value)
    assert f"sheet '{WARD_SHEET}'" in str(err.value)


def test_a_pair_blank_on_one_side_of_the_province_sheet_stops_the_address_step(tmp_path):
    """R-17: a row of "Mapping tỉnh" blank on BOTH sides of one table is not a pair (the
    shorter table); a pair with only one side filled stops the run naming the column."""
    def edit(ws) -> None:
        free = next(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value is None)
        ws.cell(free, 1).value = "TP Mock"  # no "Tên Tỉnh mới"
    _run(tmp_path, GOLDEN / f"{WF}.jsonl", "long_chau", mapping=_edited_mapping(ADDR_SHEET, edit))
    run = _records(tmp_path)["hbd_month_rules_and_error_rows"]["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "failed" and steps["s04_address"] == "failed"
    assert PROVINCE[1] in run["error"] and "s08_fill" not in steps
