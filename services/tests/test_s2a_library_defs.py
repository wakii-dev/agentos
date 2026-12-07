"""Factory Stage 2 slice S2a (HR quick wins) — the shared definitions WF-HR-02/08/12 lacked.

Pilot (B): WF-HR-02 (H4 C&B file checks) · WF-HR-08 + WF-HR-12 (H6 BHXH). HR is an HO
shared service ⇒ every definition installs in BOTH tenants. Generic only (rules §3.2):

* **MCP** (4) — ``mcp_<family>_<tool>`` read definitions, trialled on the generic mock
  (``mcp_inside_list_resigned_employees`` of R-1 was replaced by the aegis definition
  ``mcp_lc_inside_hr_get_resigned_employees``, spec hr-12-bhxh-decrease-resigned R-14 —
  pinned in test_hr_bhxh_decrease_pack.py);
* **generic** (7) — uploaded file intake, row rule check, row duplicate flag, document
  field reading with a deterministic per-field confidence (< 0.95 on a required field ⇒
  a person), result file, template columns, template file a PERSON submits (R-11).
  Each is trialled on its shipped contract case through the binder + interpreter a
  workflow uses.

Lifecycle (PG): install as the maintainer → maintainer CLI ``trial`` → ``tested`` →
maintainer review publishes, in BOTH tenants, same ``definition_hash``.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import (
    LibraryError, library_row_id, resolve_step,
)

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFT_DIR = PACK_DIR / "drafts"
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-s2a"

#: pack → the S2a definitions it ships (extended packs keep their earlier entries).
S2A_DEFS = {
    "library-payroll": ("mcp_payroll_list_payroll_rows",),
    "library-inside": ("mcp_inside_list_leave_records", "mcp_inside_list_employee_changes"),
    "library-report": ("table_report_file", "template_report_fill", "template_docx_fill"),
    "library-rules": ("row_rule_check",),
    "library-reconcile": ("row_duplicate_flag",),
    "library-text": ("document_ocr_fields",),
    "library-table": ("uploaded_table_intake", "template_columns_select"),
}
S2A_IDS = tuple(i for ids in S2A_DEFS.values() for i in ids)
NEW_PACKS = ("library-payroll", "library-inside", "library-report")
GENERIC_KEYS = {
    "uploaded_table_intake": ["form_upload:file"],
    "row_rule_check": ["evaluator:kiểm tra lỗi thông", "evaluator:kiểm tra trường bắt"],
    "row_duplicate_flag": ["detect:phát hiện dòng trùng"],
    "document_ocr_fields": ["extractor:ocr chứng từ"],
    "table_report_file": ["report:báo cáo kết quả", "report:xuất file kết quả"],
    "template_report_fill": ["report:lập báo cáo theo"],
    "template_docx_fill": ["report:điền mẫu word theo ô"],
    "template_columns_select": ["transform:chuyển đổi sang template"],
}
#: the pilot: draft pack → its pilot workflows
PILOT = {"hr-h4-payroll-data-control": ("WF-HR-02",),
         "hr-h6-social-insurance": ("WF-HR-08", "WF-HR-12")}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def entry(skill_id: str) -> dict:
    for pack_id, ids in S2A_DEFS.items():
        if skill_id in ids:
            return next(e for e in load_pack(pack_id)["skills"]
                        if e["skill_id"] == skill_id and e["version"] == "1.0.0")
    raise KeyError(skill_id)


# ── offline: shape + keys ────────────────────────────────────────────────────


def test_every_s2a_definition_is_generic_and_declares_its_keys():
    for skill_id in S2A_IDS:
        e = entry(skill_id)
        prov = e["spec"]["provenance"]
        keys = prov.get("library_keys") or [prov["library_key"]]
        assert prov["library_key"] == keys[0]
        assert "owner" not in e and e["status"] == "published"
        if e.get("mcp_server"):
            assert keys == [f"mcp:{e['mcp_server']}.{e['tools'][0]}"]
            assert skill_id == f"mcp_{e['mcp_server']}_{e['tools'][0]}"
            assert e["credential"] == "required" and e["delegation_level"] == "L0"
        else:
            assert keys == GENERIC_KEYS[skill_id], skill_id
            assert e["credential"] == "none" and case_for(e) is not None
            assert "hr" not in skill_id.split("_") and "bhxh" not in skill_id


def test_new_packs_are_ho_shared_in_both_tenants():
    for pack_id in NEW_PACKS:
        assert load_pack(pack_id)["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}


@pytest.mark.parametrize("skill_id", [i for i in S2A_IDS if i.startswith("mcp_")])
def test_mcp_definition_contract_on_the_mock(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


@pytest.mark.parametrize("skill_id", sorted(GENERIC_KEYS))
def test_generic_definition_passes_its_contract_case(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


# ── offline: the case trial is a real gate (fail-loud) ──────────────────────


def test_a_duplicate_flag_that_keeps_only_one_row_per_key_fails():
    """Row-level, not key-level: both lines of a repeated key are listed."""
    e = copy.deepcopy(entry("row_duplicate_flag"))
    e["spec"]["operations"][3]["input_ref"] = "count_per_key"  # key view, no line column
    with pytest.raises(ContractTrialError, match="duplicates"):
        case_trial(e, case_for(entry("row_duplicate_flag")))


def test_a_template_without_the_column_fails_loud():
    """A column the BHXH template header does not have is never written elsewhere."""
    case = copy.deepcopy(case_for(entry("template_report_fill")))
    case["templates"]["bhxh_template"]["header"] = ["Mã NV", "Từ ngày"]
    with pytest.raises(Exception, match="Loại biến động"):
        case_trial(entry("template_report_fill"), case)


def test_a_report_case_compares_the_public_projection():
    case = copy.deepcopy(case_for(entry("table_report_file")))
    case["expect"]["report"]["row_count"] = 2
    with pytest.raises(ContractTrialError, match="report"):
        case_trial(entry("table_report_file"), case)


def test_the_ocr_threshold_is_part_of_the_definition_not_the_usage():
    e = entry("document_ocr_fields")
    review = e["spec"]["operations"][0]["params"]["review"]
    assert review == {"min_confidence": 0.95, "required": "${required_fields}"}
    assert {p["name"] for p in e["parameters"]} == {"fields", "required_fields"}


def test_a_human_submit_step_is_never_a_worker_write():
    """R-11: the BHXH file is prepared for a person; no S2a definition calls a write tool."""
    for skill_id in S2A_IDS:
        e = entry(skill_id)
        kinds = {op["kind"] for op in e["spec"]["operations"]}
        assert "tool_call" not in kinds and "workflow_call" not in kinds, skill_id


# ── hr-12 T-12: the two generic additions (row reasons, template mode) ──────


def _version(skill_id: str, version: str) -> dict:
    pack_id = next(p for p, ids in S2A_DEFS.items() if skill_id in ids)
    return next(e for e in load_pack(pack_id)["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


def _generator_library():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_from_template_library import _pick, load_library

    return _pick, load_library(PACK_DIR)


def test_row_rule_check_1_2_0_adds_row_reasons_and_keeps_earlier_versions():
    from services.runtime.skills.versioning import infer_bump

    old, new = _version("row_rule_check", "1.1.0"), _version("row_rule_check", "1.2.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    assert new["spec"]["provenance"] == old["spec"]["provenance"]
    assert new["spec"]["operations"][0] == old["spec"]["operations"][0]  # exceptions as-is
    assert [o["name"] for o in new["spec"]["outputs"]] == ["exceptions", "checked"]
    checked = new["spec"]["operations"][1]["params"]
    assert (checked["emit"], checked["reason_column"]) == ("rows", "${reason_column}")
    assert {p["name"]: p["required"] for p in new["parameters"]} == \
        {"checks": True, "reason_column": False}
    for e in (old, _version("row_rule_check", "1.0.0")):  # immutable earlier versions
        assert [op["id"] for op in e["spec"]["operations"]] == ["exceptions"]
        assert "reason_column" not in json.dumps(e)
    assert case_trial(new, case_for(new)) == gate_signature(new["spec"])


def test_row_rule_check_1_2_0_without_reason_column_matches_1_1_0():
    """Parameter absent ⇒ ``exceptions`` identical to 1.1.0 and ``checked`` = the input."""
    import asyncio

    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    case = case_for(_version("row_rule_check", "1.2.0"))
    params = {"checks": case["params"]["checks"]}

    def run(version: str) -> dict:
        spec = bind_usage(_version("row_rule_check", version), params)
        assert all("reason_column" not in op["params"] for op in spec["operations"])
        rows = pd.DataFrame(case["inputs"]["rows"])
        return asyncio.run(Interpreter().run_skill_spec(
            spec, {"rows": rows}, extra={"run_id": "t", "step_id": "t"})).outputs

    new, old = run("1.2.0"), run("1.1.0")
    pd.testing.assert_frame_equal(new["exceptions"], old["exceptions"])
    pd.testing.assert_frame_equal(new["checked"], pd.DataFrame(case["inputs"]["rows"]))


def test_template_report_fill_1_1_0_has_its_own_key_so_wf_hr_08_stays_on_1_0_0():
    old, new = _version("template_report_fill", "1.0.0"), _version("template_report_fill", "1.1.0")
    assert old["spec"]["provenance"] == {"library_key": "report:lập báo cáo theo"}
    assert new["spec"]["provenance"] == {"library_key": "report:điền mẫu theo ô"}
    template = new["spec"]["operations"][0]["params"]["deliverables"][0]["template"]
    assert template["mode"] == "${mode}"
    assert "mode" not in json.dumps(old["spec"]["operations"])
    pick, library = _generator_library()
    by_key = lambda k: pick([d for d in library if k in d.keys])  # noqa: E731
    # hr-12c OQ-5: 1.2.0 (= 1.1.0 + optional column_map, proved equal without it below)
    # answers the marker key now; WF-HR-08's key still resolves to 1.0.0. (Today the latest
    # minor, 1.4.0 = + optional_columns, hr-12c v10.)
    assert (by_key("report:lập báo cáo theo").version,
            by_key("report:điền mẫu theo ô").version) == ("1.0.0", "1.4.0")
    assert case_trial(new, case_for(new)) == gate_signature(new["spec"])


def test_template_report_fill_1_3_0_is_a_minor_of_1_2_0_and_word_is_its_own_skill():
    """hr-16 / #1930 (R-20): 1.3.0 keeps 1.2.0's input contract (``sheet`` required, xlsx only)
    and only adds the optional ``split_by``; the Word fill is the NEW skill ``template_docx_fill``."""
    from services.runtime.skills.versioning import infer_bump

    old, new = _version("template_report_fill", "1.2.0"), _version("template_report_fill", "1.3.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    contract = lambda e: {i["name"]: i["required"] for i in e["spec"]["inputs"]}  # noqa: E731
    assert contract(new) == {**contract(old), "split_by": False}
    assert "format" not in contract(new)
    word = _version("template_docx_fill", "1.0.0")
    assert word["spec"]["provenance"] == {"library_key": "report:điền mẫu word theo ô"}
    assert "sheet" not in contract(word) and contract(word)["template_input"] is True
    deliverable = word["spec"]["operations"][0]["params"]["deliverables"][0]
    assert deliverable["format"] == "docx" and deliverable["template"]["mode"] == "marker"
    pick, library = _generator_library()
    by_key = lambda k: pick([d for d in library if k in d.keys])  # noqa: E731
    assert by_key("report:điền mẫu word theo ô").skill_id == "template_docx_fill"
    assert case_trial(word, case_for(word)) == gate_signature(word["spec"])


def test_template_report_fill_1_4_0_is_a_minor_of_1_3_0_adding_optional_columns():
    """hr-12c v10 / #2633 (R-13): 1.4.0 = 1.3.0 + the optional ``optional_columns`` (a column
    the template may have no cell for); 1.3.0 and earlier are unchanged; its case passes."""
    from services.runtime.skills.versioning import infer_bump

    old, new = _version("template_report_fill", "1.3.0"), _version("template_report_fill", "1.4.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    contract = lambda e: {i["name"]: i["required"] for i in e["spec"]["inputs"]}  # noqa: E731
    assert contract(new) == {**contract(old), "optional_columns": False}
    template = new["spec"]["operations"][0]["params"]["deliverables"][0]["template"]
    assert template == {**old["spec"]["operations"][0]["params"]["deliverables"][0]["template"],
                        "optional_columns": "${optional_columns}"}
    assert case_trial(new, case_for(new)) == gate_signature(new["spec"])


def test_template_report_fill_1_1_0_without_mode_is_the_1_0_0_fill():
    from services.runtime.skills.contract_trial import bind_usage

    params = case_for(_version("template_report_fill", "1.0.0"))["params"]
    new = bind_usage(_version("template_report_fill", "1.1.0"), params)
    old = bind_usage(_version("template_report_fill", "1.0.0"), params)
    assert new["operations"][0]["params"] == old["operations"][0]["params"]


def test_the_marker_case_writes_at_the_marker_row():
    """The 1.1.0 case runs ``mode: marker`` for real: the ``{{field}}`` row becomes record 1
    (a fill run would keep the marker row as a header and write below it)."""
    import asyncio
    import io

    from openpyxl import load_workbook

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.skills.contract_trial_cases import _frame_inputs, _workbooks
    from services.runtime.specs.interpreter import Interpreter

    e = _version("template_report_fill", "1.1.0")
    case = case_for(e)

    def sheet(mode: str) -> list[tuple]:
        spec = bind_usage(e, {**case["params"], "mode": mode})
        extra = {"run_id": "t", "step_id": "t", "trial": True, "_llm_simulated": [],
                 "template_files": _workbooks(case["templates"]), "ref_objects": {}}
        report = asyncio.run(Interpreter().run_skill_spec(
            spec, _frame_inputs(case["inputs"]), extra=extra)).outputs["report"]
        book = load_workbook(io.BytesIO(report.deliveries[0].content))
        return list(book["Mau"].iter_rows(values_only=True))

    data = [("NV-MOCK-0001", None), ("NV-MOCK-0002", "Thiếu mã nhân viên")]
    assert sheet("marker") == data
    assert sheet("fill") == [("{{ma_nv}}", "{{ghi_chu}}"), *data]


# ── hr-12c OQ-5 (#1784): template_report_fill@1.2.0 = 1.1.0 + optional column_map ──

#: definition_hash of the WHOLE pack entries on origin/ci before 1.2.0 — immutable versions.
TEMPLATE_FILL_HASHES = {
    "1.0.0": "5378719599f441a09c5b786318d16a670764cab3460de2c6c8013397434022f4",
    "1.1.0": "9374b827c26d6d4799424231a03c24dbeb95ff36a9dad50ab758c4ce9eb95d16",
}


def _filled_sheet(version: str, params: dict, case: dict) -> list[tuple]:
    """Run ``template_report_fill@version`` through the real binder + interpreter on the
    case's synthetic template and rows; the values of sheet ``Mau`` of the delivered file."""
    import asyncio
    import io

    from openpyxl import load_workbook

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.skills.contract_trial_cases import _frame_inputs, _workbooks
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(_version("template_report_fill", version), params)
    extra = {"run_id": "t", "step_id": "t", "trial": True, "_llm_simulated": [],
             "template_files": _workbooks(case["templates"]), "ref_objects": {}}
    report = asyncio.run(Interpreter().run_skill_spec(
        spec, _frame_inputs(case["inputs"]), extra=extra)).outputs["report"]
    book = load_workbook(io.BytesIO(report.deliveries[0].content))
    return list(book["Mau"].iter_rows(values_only=True))


def test_template_report_fill_1_2_0_adds_column_map_and_keeps_earlier_versions():
    from services.runtime.skills.versioning import infer_bump

    old, new = _version("template_report_fill", "1.1.0"), _version("template_report_fill", "1.2.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    assert new["spec"]["provenance"] == old["spec"]["provenance"]
    assert new["spec"]["operations"][0]["params"] == \
        {"column_map": "${column_map}", **old["spec"]["operations"][0]["params"]}
    assert {p["name"]: p["required"] for p in new["parameters"]} == \
        {"template_input": True, "sheet": True, "filename": True, "mode": False,
         "column_map": False}
    decl = next(i for i in new["spec"]["inputs"] if i["name"] == "column_map")
    assert (decl["type"], decl["source"], decl["required"]) == ("array", "const", False)
    assert new["spec"]["inputs"][:-1] == old["spec"]["inputs"]
    for version, digest in TEMPLATE_FILL_HASHES.items():  # immutable earlier versions
        e = _version("template_report_fill", version)
        assert definition_hash(e) == digest, version  # whole entry: spec + parameters
        assert "column_map" not in json.dumps(e)
    assert case_trial(new, case_for(new)) == gate_signature(new["spec"])
    with pytest.raises(LibraryError, match="column_map"):  # a non-int start is refused
        case_trial(new, {**case_for(new), "refuse": [], "params": {
            **case_for(new)["params"], "column_map": [{"as": "so_qd", "row_number": "1"}]}})


@pytest.mark.parametrize("mode", [None, "fill", "marker"])
def test_template_report_fill_1_2_0_without_column_map_is_the_1_1_0_fill(mode):
    """Parameter absent ⇒ the key is dropped from the op params and the delivered sheet is
    the 1.1.0 one, on the same template and rows."""
    from services.runtime.skills.contract_trial import bind_usage

    case = case_for(_version("template_report_fill", "1.1.0"))
    params = {k: v for k, v in case["params"].items() if k != "mode"}
    if mode:
        params["mode"] = mode
    new = bind_usage(_version("template_report_fill", "1.2.0"), params)
    old = bind_usage(_version("template_report_fill", "1.1.0"), params)
    assert "column_map" not in new["operations"][0]["params"]
    assert new["operations"][0]["params"] == old["operations"][0]["params"]
    assert _filled_sheet("1.2.0", params, case) == _filled_sheet("1.1.0", params, case)


def test_column_map_row_number_numbers_the_marker_rows_in_order():
    """OQ-5: ``{as: so_qd, row_number: 1}`` fills the ``{{so_qd}}`` marker column with
    1…n in the order of the delivered rows; the other marker columns are untouched."""
    case = copy.deepcopy(case_for(_version("template_report_fill", "1.2.0")))
    case["inputs"]["rows"].append({"ma_nv": "NV-MOCK-0003", "ghi_chu": ""})
    rows = _filled_sheet("1.2.0", case["params"], case)
    assert rows == [(1, "NV-MOCK-0001", None), (2, "NV-MOCK-0002", "Thiếu mã nhân viên"),
                    (3, "NV-MOCK-0003", None)]
    start = {**case["params"], "column_map": [{"as": "so_qd", "row_number": 5}]}
    assert [r[0] for r in _filled_sheet("1.2.0", start, case)] == [5, 6, 7]


# ── pilot mapping (checked-in drafts, regenerated by scripts/pack_from_template.py) ──


def _pilot_steps():
    for pack_id, codes in PILOT.items():
        doc = json.loads((DRAFT_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
        assert doc["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
        for wf in doc["workflows"]:
            code = wf["source_ref"].rsplit(":", 1)[1]
            if code in codes:
                yield code, wf["definition"]["steps"]


def test_the_hr_pilot_workflows_need_no_new_definition():
    seen, new, kinds = set(), [], {}
    for code, steps in _pilot_steps():
        seen.add(code)
        for s in steps:
            if (s.get("params") or {}).get("TODO_NEW_SKILL"):
                new.append((code, s["id"]))
            kind = s["type"] if s["type"] != "ai_generated" else s["skill_ref"]["skill_id"]
            kinds.setdefault(code, []).append(kind)
    assert seen == {"WF-HR-02", "WF-HR-08", "WF-HR-12"} and new == []
    assert kinds["WF-HR-02"] == ["uploaded_table_intake", "row_rule_check", "row_duplicate_flag",
                                 "mcp_payroll_list_payroll_rows", "ref_table_read",
                                 "keyed_reconcile", "row_rule_check",  # S2c findings only
                                 "table_union", "table_union",  # S2-H4
                                 "table_report_file", "approval"]  # + S2b
    assert kinds["WF-HR-08"] == ["mcp_ssc_search_tickets", "mcp_ssc_get_ticket",
                                 "document_text_extract", "document_ocr_fields",  # + S2b
                                 "mcp_inside_list_leave_records", "interval_continuity",
                                 "table_lookup", "keyed_reconcile",  # S2c code map
                                 "table_report_file", "approval", "activity",
                                 "mcp_long_chill_send_employee_message",  # S2c CBNV message
                                 "template_report_fill", "approval"]
    assert kinds["WF-HR-12"] == ["mcp_inside_list_employee_changes", "template_columns_select",
                                 "row_rule_check", "approval"]


def test_the_bhxh_submission_stays_a_person_step():
    """HR submits on the external BHXH software: the generated step is an approval after
    the file the digital worker prepared — no MCP tool of that software is in the pack."""
    doc = json.loads((DRAFT_DIR / "hr-h6-social-insurance.json").read_text(encoding="utf-8"))
    assert "bhxh-software" not in {s["server_key"] for s in doc["mcp_servers"]}
    wf08 = next(w for w in doc["workflows"] if w["id"] == "wf_hr_08")
    last = wf08["definition"]["steps"][-1]
    assert last["type"] == "approval" and last["depends_on"] == ["s07_report"]
    # reads only, except the L2 message to the employee (S2c) — nothing submitted anywhere
    assert all(s["allow_tools"] and s["delegation_level"] == "L0" for s in doc["mcp_servers"]
               if s["server_key"] != "long-chill")
    assert {s["server_key"]: s["delegation_level"] for s in doc["mcp_servers"]}["long-chill"] == "L2"


# ── install → maintainer CLI trial → mark_tested → publish, both tenants (PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _rows(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT s.id, s.status, s.visibility, s.owner_sub, v.version, "
                  "v.definition_hash, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  "WHERE s.id = ANY(%s) ORDER BY s.id",
            ([library_row_id(i, t) for i in S2A_IDS for t in TENANTS],))]


def test_s2a_definitions_are_trialled_and_published_in_both_tenants(db):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in S2A_DEFS:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
    assert {r["status"] for r in _rows(db)} == {"draft"}
    for pack_id in S2A_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    for pack_id in S2A_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    # S2-H4: row_rule_check@1.1.0 (optional rule-table input) is the current version; the
    # S2a 1.0.0 rows are pinned unchanged.
    # Wave L (WL-gen, hr IR-1): alias patch versions 1.0.1 of four S2a definitions.
    # hr-12 T-12: row_rule_check@1.2.0 (reason_column) + template_report_fill@1.1.0 (mode).
    # hr-12c OQ-5 + hr-16 T-4: template_report_fill@1.3.0 (column_map, split_by) is now the
    # current version; hr-16 R-20 fix: template_docx_fill@1.0.0 is a NEW skill_id (1.0.0 row only).
    newer = {"row_rule_check": "1.2.0", "document_ocr_fields": "1.0.1",
             "row_duplicate_flag": "1.0.1", "table_report_file": "1.1.0",
             "template_columns_select": "1.0.1", "template_report_fill": "1.4.0",
             "uploaded_table_intake": "1.2.0"}
    later = {r["id"] for r in _rows(db) if r["version"] != "1.0.0"}
    assert later == {library_row_id(i, t) for i in newer for t in TENANTS}
    rows = [r for r in _rows(db) if r["version"] == "1.0.0"]
    assert len(rows) == len(S2A_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"], r["version"],
             "1.0.0" if r["id"] in later else r["current"])
            for r in rows} == {("published", "ho", MAINTAINER, "1.0.0", "1.0.0")}
    assert {(r["id"].rsplit(".", 1)[0], r["current"]) for r in _rows(db)
            if r["id"] in later} == set(newer.items())
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert by_id == {i: {definition_hash(entry(i)["spec"])} for i in S2A_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with db._conn() as conn:
        step, ref, status = resolve_step(db, conn, usage(
            "document_ocr_fields",
            {"fields": [{"name": "ho_ten", "type": "string", "instruction": "Họ tên"}],
             "required_fields": ["ho_ten"]}), "long_chau")
        mcp_step, _, _ = resolve_step(db, conn, usage(
            "mcp_payroll_list_payroll_rows",
            {"period": "${period}", "employee_ids": "${employee_ids}"}), "fptshop")
        with pytest.raises(LibraryError, match="review/required"):
            resolve_step(db, conn, usage("document_ocr_fields", {
                "fields": [{"name": "x", "type": "string", "instruction": "y"}],
                "required_fields": "x"}), "fptshop")
    assert status == "published" and ref["ref"] == "document_ocr_fields@1.0.0"
    assert step["config"]["skill_spec"]["operations"][0]["params"]["review"] == \
        {"min_confidence": 0.95, "required": ["ho_ten"]}
    op = mcp_step["config"]["skill_spec"]["operations"][0]
    assert (op["kind"], op["params"]["source"], op["params"]["tool"]) == \
        ("fetch", "mcp", "list_payroll_rows")


# ── hr-07a XLSX-LIST (#1997): table_report_file@1.1.0 = 1.0.1 + optional columns ──

#: definition_hash of the WHOLE pack entries on origin/ci before 1.1.0 — immutable versions.
TABLE_FILE_HASHES = {
    "1.0.0": "d99019dee49e54ee739e64211e5b168db8b81c0de858de9552288fb9dd540b24",
    "1.0.1": "24c674f81c2d0b692e2dcbcb65e7800d4c1faa8b9de363c4e2da5a3dbbbca6ce",
}
#: A table as a real run hands it over: Temporal's JSON converter sorts the record keys.
SORTED_ROWS = [{"Lý do": "Thiếu số CCCD", "Mã NV": "NV-MOCK-0001", "Mã mẫu": "HD12T",
                "Tên NV": "Nhân Viên Mock 01"}]


def _table_file_header(version: str, params: dict, rows: list[dict]) -> tuple:
    """Run ``table_report_file@version`` through the real binder + interpreter; the header
    row of the delivered xlsx."""
    import asyncio
    import io

    from openpyxl import load_workbook

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.skills.contract_trial_cases import _frame_inputs
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(_version("table_report_file", version), params)
    extra = {"run_id": "t", "step_id": "t", "trial": True, "_llm_simulated": [],
             "ref_objects": {}}
    report = asyncio.run(Interpreter().run_skill_spec(
        spec, _frame_inputs({"rows": rows}), extra=extra)).outputs["report"]
    book = load_workbook(io.BytesIO(report.deliveries[0].content))
    return next(book.active.iter_rows(values_only=True))


def test_table_report_file_1_1_0_adds_columns_and_keeps_earlier_versions():
    from services.runtime.skills.versioning import infer_bump

    old, new = _version("table_report_file", "1.0.1"), _version("table_report_file", "1.1.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    assert new["spec"]["provenance"] == old["spec"]["provenance"]
    assert new["spec"]["operations"][0]["params"] == \
        {"columns": "${columns}", **old["spec"]["operations"][0]["params"]}
    assert {p["name"]: p["required"] for p in new["parameters"]} == \
        {"filename": True, "columns": False}
    decl = next(i for i in new["spec"]["inputs"] if i["name"] == "columns")
    assert (decl["type"], decl["source"], decl["required"]) == ("array", "const", False)
    assert new["spec"]["inputs"][:-1] == old["spec"]["inputs"]
    for version, digest in TABLE_FILE_HASHES.items():  # immutable earlier versions
        e = _version("table_report_file", version)
        assert definition_hash(e) == digest, version
        assert '"columns"' not in json.dumps(e)
    assert case_trial(new, case_for(new)) == gate_signature(new["spec"])


def test_table_report_file_columns_restore_the_order_a_real_run_loses():
    """Red without ``columns``: the keys arrive sorted, so 1.0.1 writes them sorted; 1.1.0
    writes the declared order. Absent ⇒ the 1.0.1 file (key dropped from the op params)."""
    from services.runtime.skills.contract_trial import bind_usage

    order = ["Mã NV", "Tên NV", "Mã mẫu", "Lý do"]
    base = {"filename": "hr07a-rejected-list.xlsx"}
    assert _table_file_header("1.0.1", base, SORTED_ROWS) == tuple(sorted(order))
    assert _table_file_header("1.1.0", {**base, "columns": order}, SORTED_ROWS) == tuple(order)
    assert "columns" not in bind_usage(_version("table_report_file", "1.1.0"),
                                       base)["operations"][0]["params"]
    assert _table_file_header("1.1.0", base, SORTED_ROWS) == \
        _table_file_header("1.0.1", base, SORTED_ROWS)
    with pytest.raises(Exception, match="Ghi chú"):  # a declared column the table lacks stops
        _table_file_header("1.1.0", {**base, "columns": ["Mã NV", "Ghi chú"]}, SORTED_ROWS)
