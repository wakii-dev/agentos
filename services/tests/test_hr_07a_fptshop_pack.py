"""WF-HR-07a FPT Shop ``wf_hr_07a_fptshop`` — file import HĐLĐ / phụ lục lên eContract (H5 worker).

Spec ``docs/specs/hr-07-fptshop.html`` (B duyệt 2026-11-30, AD-7; GitLab #2530): a workflow of
its own for FPT Shop, every rule DATA of the FPT Shop mapping file; Long Châu ``wf_hr_07a``
is a separate fragment (1.9.0 since 2026-12-01, HR LC form V3). A fragment of ``hr-h5-labor-contract-review`` 1.6.0. The fake-engine golden
run is HR-12a's ``_run`` (as ``test_hr_07a_econtract_import_pack``) with this workflow's five
intakes (contract list + 4 sheets of the stored mapping file) and seven marked templates (one per
eContract form layout of the BU's hidden FORM sheets).

Pinned (red when the property breaks):
  * R-1: fptshop only; wf_hr_07a still long_chau only and byte-equal to its own fragment
    (R-6); wf_hr_07b opened to both tenants without change (B 2026-11-30);
  * R-4: ONE read call of ``ict-hr-profile.getEmployeeProfilesByCodes`` (skill
    ``mcp_ict_hr_profile_get_employee_profiles_by_codes``), the server reached like hr-h6's;
  * R-11 / P1.2: the steps hold no contract code, legal-entity name, suffix or eContract
    form (scan), the next-contract rule and the contract table are read from the sheets;
  * D-5 / AD-15: each template's markers on one row = the select, in order (+ the form
    column), and = the marker rule of its header for the forms built from the BU's FORM sheets
    (the HĐTV - BO / FO forms carry the BU's own markers, AD-28); one file per eContract form
    (split on ``form_ec``, which is no marker: the filler drops it);
  * AD-28: HĐTV is two forms (Khối BO / Khối FO), chosen by sheet Hợp đồng's Khối column and
    the Khối of the job title (sheet Chức danh);
  * the golden passes every gate in fptshop and the broken one exits 1; every stop names
    what HR must fix and fills no file.
Row rules (bảng điểm lệch, both legal entities, appendices, fail-loud data) are in
``…_golden.py``.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    MODEL_KINDS, PACKS, ROOT, compiled_definition, load_pack_file,
)
from services.tests.test_hr_bhxh_decrease_pack import GOLDEN, MARKER, _records, _run

PACK_ID = "hr-h5-labor-contract-review"
PACK_FILE = f"{PACK_ID}.json"
WF = "wf_hr_07a_fptshop"
LC_WF = "wf_hr_07a"
NAME = "HR-07a FPT Shop - Chuẩn bị file import HĐLĐ lên eContract"
FRAGMENT = PACKS / "authoring" / "fragments" / f"{WF}.json"
AEGIS, TOOL = "ict-hr-profile", "getEmployeeProfilesByCodes"
QUALIFIED = f"{AEGIS}.{TOOL}"
TENANT = "fptshop"
FILES = GOLDEN / "files"
#: branch → (standard template of sheet Hợp đồng, template run input, marker count)
BRANCHES = {"hdtv": ("HDTV-BO", "tpl_hdtv", 48),
            "hdtv_fo": ("HDTV-FO", "tpl_hdtv_fo", 36),
            "hdld12t": ("HDLD12T", "tpl_hdld12t", 52),
            "hdld36t": ("HDLD36T", "tpl_hdld36t", 45),
            "hdkxd": ("HDKXD", "tpl_hdkxd", 40),
            "pl_chuc_danh": ("PL CHUC DANH", "tpl_pl_chuc_danh", 34),
            "pl_bo_nhiem": ("PL BO NHIEM", "tpl_pl_bo_nhiem", 47)}
#: AD-28 (BU 15-16/12): the two HĐTV forms carry the BU's own markers (not the slug of the
#: eContract variable above them); every other form follows the slug rule (AD-16)
BU_MARKED = {"hdtv", "hdtv_fo"}
#: run-form label of the HĐTV inputs as the BU named them (chat 15/12)
LABELS = {"hdtv": "Mẫu import eContract HĐ thử việc (HDTV) - BO",
          "hdtv_fo": "Mẫu import eContract HĐ thử việc (HDTV) - FO"}
#: the split column: the eContract form of the row (sheet Hợp đồng), not a template marker
SPLIT = "form_ec"
TEMPLATES = {tin: FILES / f"hr07a-fptshop-{b.replace('_', '-')}-marked-template.xlsx"
             for b, (_, tin, _) in BRANCHES.items()}
#: intake step → the run input it reads (one upload, one stored mapping file of 4 sheets)
INTAKES = {"s01_contract_list": "contract_list", "s04a_entity_table": "hdld_mapping",
           "s04e_contract_table": "hdld_mapping", "s04i_rule_table": "hdld_mapping",
           "s04k_job_title_table": "hdld_mapping"}
RUN_INPUTS: list[str] = []  # AD-17/AD-18: no typed run input left
STEPS = [  # (step id, skill_id, version) — the plan as built
    ("s00_run_inputs", "column_derive", "1.1.0"),
    ("s01_contract_list", "uploaded_table_intake", "1.2.0"),
    ("s02_rename", "template_columns_select", "1.0.1"),
    ("s02d_keys", "column_derive", "1.1.0"),
    ("s02f_with_code", "rule_partition", "1.0.0"),
    ("s03_inside", "mcp_ict_hr_profile_get_employee_profiles_by_codes", "1.1.0"),
    ("s03b_creator_inside", "mcp_ict_hr_profile_get_employee_profiles_by_codes", "1.1.0"),
    ("s03c_creator_join", "table_lookup", "1.0.0"),
    ("s03d_creator_cc", "column_derive", "1.1.0"),
    ("s03e_creator_cols", "template_columns_select", "1.0.1"),
    ("s04a_entity_table", "uploaded_table_intake", "1.2.0"),
    ("s04b_entity_cols", "template_columns_select", "1.0.1"),
    ("s04c_entity_key", "column_derive", "1.1.0"),
    ("s04d_entity_group", "table_group_summary", "1.1.0"),
    ("s04e_contract_table", "uploaded_table_intake", "1.2.0"),
    ("s04f_contract_cols", "template_columns_select", "1.0.1"),
    ("s04g_contract_key", "column_derive", "1.1.0"),
    ("s04h_contract_group", "table_group_summary", "1.1.0"),
    ("s04i_rule_table", "uploaded_table_intake", "1.2.0"),
    ("s04j_rule_cols", "template_columns_select", "1.0.1"),
    ("s04k_job_title_table", "uploaded_table_intake", "1.2.0"),
    ("s04l_job_title_cols", "template_columns_select", "1.0.1"),
    ("s04m_job_title_key", "column_derive", "1.1.0"),
    ("s04n_contract_khoi_list", "table_group_summary", "1.1.0"),
    ("s05a_join_inside", "table_lookup", "1.0.0"),
    ("s05b_join_entity", "table_lookup", "1.0.0"),
    # AD-28: the job title (its Khối) before the contract, so the contract key can hold it
    ("s05e_join_job_title", "table_lookup", "1.0.0"),
    ("s05g_join_contract_khoi", "table_lookup", "1.0.0"),
    ("s05h_contract_khoi_key", "column_derive", "1.1.0"),
    ("s05c_join_contract", "table_lookup", "1.0.0"),
    ("s05d_join_rule", "table_lookup", "1.0.0"),
    ("s05f_join_run_inputs", "table_lookup", "1.0.0"),
    ("s06a_dates", "column_derive", "1.1.0"),
    ("s06b_texts", "column_derive", "1.1.0"),
    ("s07_errors", "row_rule_check", "1.2.0"),
    ("s07w_warnings", "row_rule_check", "1.2.0"),
    ("s07r_reason_values", "column_derive", "1.1.0"),
    ("s08_split", "rule_partition", "1.0.0"),
    ("s08e_rejected", "template_columns_select", "1.0.1"),
    ("s08w1_warned", "rule_partition", "1.0.0"),
    ("s08w2_warnings", "template_columns_select", "1.0.1"),
    *((sid, skill, ver) for b in BRANCHES for sid, skill, ver in (
        (f"s09_{b}", "rule_partition", "1.0.0"),
        (f"s10_{b}", "template_columns_select", "1.0.1"),
        (f"s11_{b}", "template_report_fill", "1.3.0"))),
    ("s12a_rejected_sheet", "template_columns_select", "1.0.1"),
    ("s12b_rejected_file", "table_report_file", "1.1.0"),
    ("s13a_warning_sheet", "template_columns_select", "1.0.1"),
    ("s13b_warning_file", "table_report_file", "1.1.0"),
]

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _wf(pack: dict | None = None, wf_id: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def golden_run(tmp_path: Path, name: str = WF, pack: dict | None = None,
               golden: Path | None = None):
    """``(exit code, scores, engine)`` of the golden on the fake engine in fptshop."""
    return _run(tmp_path, golden or GOLDEN / f"{name}.jsonl", TENANT, pack or _pack(),
                intakes=INTAKES, templates=TEMPLATES)


def rows(value) -> list[dict]:
    """The records of a step output: a frame envelope or plain records."""
    return value["records"] if isinstance(value, dict) and "records" in value else value


def fold(text: str) -> str:
    """Accent-folded, lower case, no spaces (the workflow's legal-entity key, T-12)."""
    text = unicodedata.normalize("NFD", str(text).replace("Đ", "D").replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c)).lower().replace(" ", "")


# ── offline: shape ───────────────────────────────────────────────────────────


def test_the_workflow_is_fptshop_only_in_the_h5_pack():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == (
        "1.9.0", "published", WF)
    assert pack["pack_version"] == "1.7.0" and pack["worker"]["worker_id"] == "wk_hr_h5"
    assert pack["deployment"]["tenants"] == ["fptshop", "long_chau"]
    assert pack_v2.workflow_scope(pack, WF) == [TENANT]
    assert pack_v2.workflow_scope(pack, LC_WF) == ["long_chau"]  # R-1: LC never gets 07a FPT
    assert pack_v2.workflow_scope(pack, "wf_hr_07b") == ["fptshop", "long_chau"]
    assert [w["id"] for w in pack["workflows"]] == [LC_WF, "wf_hr_07b", WF]
    assert pack["intent_labels"] == [f"workflow:{w}" for w in (LC_WF, "wf_hr_07b", WF)]
    assert wf["triggers"] == [{"kind": "chat"}] and wf["definition"]["form"] == {"columns": 2}
    assert wf["source_ref"] == "docs/specs/hr-07-fptshop.html"
    fragment = json.loads(FRAGMENT.read_text("utf-8"))
    assert wf == fragment["workflow"] and fragment["tenants"] == [TENANT]  # verbatim


def _git_show(path: str) -> str | None:
    """``origin/ci:<path>`` when the checkout has it (a Job image may ship without .git)."""
    try:
        out = subprocess.run(["git", "show", f"origin/ci:{path}"], cwd=ROOT, capture_output=True,
                             check=False, encoding="utf-8")
    except OSError:
        return None
    return out.stdout if out.returncode == 0 else None


def test_long_chau_07a_is_its_own_fragment_and_07b_is_the_ci_version():
    """R-6 / AD-7: the Long Châu workflow is its own fragment verbatim, Long Châu only — FPT
    Shop never shares it (B 2026-12-01 moved it to 1.9.0 for HR LC's form V3, spec
    hr-07a-econtract-import-prep AD-38); where the checkout knows ``origin/ci``, wf_hr_07b's
    steps equal ci's (B 2026-11-30: same bot; test recipients per tenant since AD-24)."""
    pack = _pack()
    lc = json.loads((PACKS / "authoring" / "fragments" / f"{LC_WF}.json").read_text("utf-8"))
    assert _wf(pack, LC_WF) == lc["workflow"] and lc["workflow"]["version"] == "1.9.0"
    assert lc["tenants"] == ["long_chau"]
    assert _wf(pack, LC_WF)["definition"]["steps"] != _wf(pack, WF)["definition"]["steps"]
    ci_pack = _git_show(f"services/runtime/workforce_seed/packs/{PACK_FILE}")
    if ci_pack is None:
        pytest.skip("origin/ci not available in this checkout")
    ours, ci = _wf(pack, "wf_hr_07b"), _wf(json.loads(ci_pack), "wf_hr_07b")
    # AD-24 / AD-25 (2026-12-03): the send steps (bot, message, once-key) stay what ci runs.
    sends = lambda wf: [s for s in wf["definition"]["steps"] if s["id"].startswith("s08")]  # noqa: E731
    assert sends(ours) == sends(ci) and sends(ours)


def test_the_pack_lints_clean_but_for_the_rai_record_a_signs():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert {f.check for f in found} <= {"rai"}, [(f.check, f.message) for f in found]


def test_the_run_form_is_one_upload_and_eight_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert list(inputs) == ["contract_list", *RUN_INPUTS, "hdld_mapping",
                            *(tin for _, tin, _ in BRANCHES.values())]
    for name, spec in inputs.items():
        assert spec["required"] is True and len(spec["label"]) <= 48, name
        if name in RUN_INPUTS:  # OQ-15: typed on the run form
            assert spec["type"] == "string" and "stored" not in spec, name
            continue
        assert (spec["type"], spec["accept"]) == ("file", ".xlsx"), name
        assert spec.get("stored", False) is (name != "contract_list"), name
        assert spec.get("sample", False) is (name == "contract_list"), name
    assert inputs["contract_list"]["provenance"] == "real"
    for b, (tpl, tin, _) in BRANCHES.items():
        if b in LABELS:
            assert inputs[tin]["label"] == LABELS[b], b
        else:
            assert f"({tpl})" in inputs[tin]["label"], b


def test_the_steps_are_the_plan_with_their_library_skills():
    steps = _wf()["definition"]["steps"]
    assert [(s["id"], s["skill_ref"]["skill_id"], s["skill_ref"]["version"])
            for s in steps] == STEPS
    assert not any(s.get("type") == "approval" for s in steps)
    compiled = compiled_definition(_pack(), WF)
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS


def test_every_call_is_one_read_of_the_fpt_shop_inside_tool():
    """R-4: one call for the batch, the non-blank codes only, plus (1.7.0, AD-26) one for the
    run's creator — the CC 2 of the contract forms; server ict-hr-profile reached like hr-h6's
    lc-inside-hr (aegis, the requester's token, L0, the mock at /mcp/<server_key>)."""
    calls = [s for s in compiled_definition(_pack(), WF)["steps"] if s.get("activity") == "mcp_call"]
    assert [(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"])
            for s in calls] == [(AEGIS, TOOL, "read")] * 2
    assert [c["inputs"]["arguments"] for c in calls] == [
        {"employeeCodes": "${s02f_with_code.unmatched.*.ma_nv}"},
        {"employeeCodes": "${s00_run_inputs.rows_derived.*.nguoi_tao}"}]
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert set(servers) == {"lc-hr-profile", AEGIS, "lc-employee-file-write"}  # + #3297
    h6 = next(s for s in load_pack_file("hr-h6-social-insurance.json")["mcp_servers"]
              if s["server_key"] == "lc-inside-hr")
    same = ("transport", "token_strategy", "delegation_level", "timeout_s")
    assert {k: servers[AEGIS][k] for k in same} == {k: h6[k] for k in same}
    assert servers[AEGIS]["allow_tools"] == [TOOL]
    assert servers[AEGIS]["base_url"] == (
        f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}")


def _contract_values() -> dict[str, set[str]]:
    """Every contract code, symbol, suffix, legal-entity name, organisation name and form of
    the synthetic mapping file (the BU values)."""
    from openpyxl import load_workbook

    book = load_workbook(FILES / "hr07a-fptshop-mapping-synthetic.xlsx", read_only=True)
    out: dict[str, set[str]] = {}
    # sheet Hợp đồng: Pháp nhân, Mã, Khối (AD-28), Ký hiệu, form
    for sheet, columns in (("Pháp nhân", (0, 1, 2)), ("Hợp đồng", (0, 1, 2, 3, 6)),
                           ("Rule warning HĐ", (0, 1)), ("Chức danh", (0,))):
        values = list(book[sheet].iter_rows(min_row=2, values_only=True))
        out[sheet] = {str(r[c]) for r in values for c in columns if r[c] not in (None, "", "Mẫu")}
    return out


def test_the_steps_hold_no_contract_code_entity_suffix_or_form():
    """R-11 / P1.2: the contract table, the next-contract rule, the organisation, the suffix
    and the document-name style are data of the mapping file; the logic (steps) names none of
    the mapping file's values, nor Long Châu's suffix. Red when a ``map_value`` of codes or a
    hard-coded entity / suffix comes back."""
    text = json.dumps(_wf()["definition"]["steps"], ensure_ascii=False)
    text = text.replace(f"hr07a-{TENANT}-", "hr07a-")  # the download names carry the tenant
    assert not re.findall(r"(?<![0-9])0[0-9]{3}(?![0-9])", text)  # no contract code
    folded = fold(text)
    for sheet, values in _contract_values().items():
        for value in values:
            if len(value) <= 5:  # a code or a symbol (THV, PR4, FRT): as a whole token
                assert not re.search(rf"(?<![A-Za-z0-9_]){re.escape(value)}(?![A-Za-z0-9_])",
                                     text), (sheet, value)
            else:  # a name or a form: in any spelling
                assert fold(value) not in folded, (sheet, value)
    for literal in ("FLC", "Long Châu", "map_value"):
        assert literal not in text, literal


def _slug(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _numbered(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return out


@pytest.mark.parametrize("branch", list(BRANCHES))
def test_each_template_has_its_markers_on_one_row_and_matches_the_select(branch):
    """D-5: header row → marker (the rule; not for the BU-marked HĐTV forms, AD-28) → the
    select's columns, in order; the fill splits on the eContract form (AD-15), one file per
    form: the form is the select's last column and no marker of the template."""
    from openpyxl import load_workbook

    tpl, template_input, count = BRANCHES[branch]
    ws = load_workbook(TEMPLATES[template_input])["Import"]
    marked = {c.row for row in ws.iter_rows() for c in row
              if isinstance(c.value, str) and MARKER.match(c.value)}
    assert len(marked) == 1, marked
    [row] = marked
    cells = [c for c in ws[row] if c.value is not None]
    markers = [MARKER.match(c.value).group(1) for c in cells]
    expected = _numbered([_slug(ws.cell(row - 1, c.column).value) for c in cells])
    steps = _steps()
    selected = [c["as"] for c in steps[f"s10_{branch}"]["params"]["columns"]]
    assert selected[-1] == SPLIT and SPLIT not in markers
    assert markers == selected[:-1] and len(markers) == len(set(markers)) == count
    if branch not in BU_MARKED:
        assert markers == expected
    assert steps[f"s11_{branch}"]["params"] == {
        "template_input": template_input, "sheet": "Import", "mode": "marker",
        "filename": f"hr07a-fptshop-{branch.replace('_', '-')}-{{{SPLIT}}}.xlsx",
        "split_by": SPLIT}
    [part] = steps[f"s09_{branch}"]["params"]["checks"]
    assert part["conditions"] == [{"column": "mau_chuan", "op": "==", "value": tpl}]
    assert steps[f"s11_{branch}"]["guard"] == f"s09_{branch}.matched.0.check_id == '{part['id']}'"


def test_the_select_reads_only_columns_the_workflow_makes():
    """Every s10 field exists upstream: a renamed HR column, an Inside field of the tool
    contract, a working column of a mapping sheet, a run input or a derivation."""
    from tools.mcp_mock import load_fixture

    steps = _steps()
    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    made = set(tool["output_schema"]["properties"]["items"]["items"]["properties"])
    for sid, step in steps.items():
        params = step["params"]
        if not sid.startswith(("s10_", "s08", "s12", "s13")):
            made |= {c["as"] for c in params.get("columns") or []}
        made |= {d["as"] for d in params.get("derivations") or []}
        made |= {a["as"] for a in params.get("aggregations") or []}
    for branch in BRANCHES:
        fields = {c["field"] for c in steps[f"s10_{branch}"]["params"]["columns"]}
        assert fields <= made, (branch, sorted(fields - made))


def test_every_inside_field_read_by_name_is_declared_by_the_tool_contract():
    """T-18: ``col['x']`` reads an Inside field that may be absent. mcp_call drops every
    field the tool's output_schema does not declare (drop_undeclared), so an undeclared
    one is ALWAYS absent and its form column silently blank (Nơi Sinh, CI 02/12/2026)."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    declared = set(tool["output_schema"]["properties"]["items"]["items"]["properties"])
    read = set(re.findall(r"col\['([^'_][^']*)'\]", FRAGMENT.read_text(encoding="utf-8")))
    assert {"placeOfBirth", "contractNumber", "currentContractStartDate"} <= read
    assert read <= declared, sorted(read - declared)


def test_the_intents_are_apart_from_long_chau_and_hr_12():
    mine = _wf()["intent"]
    assert len(mine["examples"]) >= 8 and len(mine["negative_examples"]) >= 3
    others = [_wf(wf_id=LC_WF), *load_pack_file("hr-h6-social-insurance.json")["workflows"]]
    for other in others:
        assert not set(mine["examples"]) & set(other["intent"]["examples"]), other["id"]
    assert all("FPT Shop" in e or "Việt Hàn" in e or "FPT" in e for e in mine["examples"])
    assert not any("PPX" in e or "PeopleX" in e for e in mine["examples"])  # OQ-17: no PPX


# ── offline: the golden on the fake engine (real ops, real mock contract) ────


@pytest.fixture(scope="module")
def batch(tmp_path_factory):
    """One run of the golden, shared by the tests that read its records."""
    tmp = tmp_path_factory.mktemp("h07af")
    code, scores, _ = golden_run(tmp)
    return code, scores, _records(tmp)


def test_the_golden_names_synthetic_pii_clean_files():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        text = golden.path.read_text("utf-8")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        assert golden.config["pack_id"] == PACK_ID
        assert not any(p.search(text) for p in PII_PATTERNS)
        assert not re.search(r"[0-9]{9,}", text)
        for case in golden.cases:
            for spec in case["trigger"]["inputs"].values():
                if isinstance(spec, dict):
                    assert spec["fixture_file"].startswith("hr07a-fptshop-"), spec
                    assert (FILES / spec["fixture_file"]).is_file(), spec
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


def test_the_fixtures_name_no_real_person():
    """G9: every person in the synthetic mapping file is a 'Mock' / 'Mẫu' name with an
    example.com address (the BU file has real people; none is copied)."""
    from openpyxl import load_workbook

    for path in sorted(FILES.glob("hr07a-fptshop-*.xlsx")):
        for ws in load_workbook(path, read_only=True).worksheets:
            header = None
            for values in ws.iter_rows(values_only=True):
                if header is None:
                    header = [str(v or "") for v in values]
                    continue
                for col, value in zip(header, values):
                    if value is None or MARKER.match(str(value)):
                        continue
                    if "Email" in col or "email" in col:
                        assert str(value).endswith("@example.com"), (path.name, col, value)
                    if col.startswith(("Người ký", "Người đóng dấu", "Người CC", "Tên NV")):
                        assert "Mock" in str(value) or "Mẫu" in str(value), (path.name, col, value)


def test_the_golden_passes_every_gate_in_fptshop(batch):
    code, scores, _ = batch
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0
    assert len(scores["cases"]) == 4


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = golden_run(tmp_path, f"{WF}_broken")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize(("case", "step", "named"), [
    ("h07af_missing_column_stops", "s01_contract_list",
     ["thiếu cột bắt buộc: Mức lương PL"]),
    ("h07af_missing_entity_sheet_stops", "s04a_entity_table", ["sheet 'Pháp nhân' không tồn tại"]),
    ("h07af_inside_403_stops", "s03_inside",
     ["status: 403", "User không có quyền xem dữ liệu này."]),
])
def test_every_stop_names_what_hr_must_fix_and_fills_no_file(batch, case, step, named):
    run = batch[2][case]["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "failed" and steps[step] == "failed"
    assert run["error"].startswith(f"{step}:")
    for text in named:
        assert text in run["error"], (text, run["error"])
    assert not {f"s11_{b}" for b in BRANCHES} & set(steps)
    calls = batch[2][case]["mock"]["final"][AEGIS]["calls"].get(QUALIFIED, 0)
    # s01 stops before Inside; s03 is the batch read; s04a runs after the creator read (AD-26)
    assert calls == {"s01_contract_list": 0, "s03_inside": 1}.get(step, 2)


def test_each_list_file_and_fill_is_guarded_on_its_partition():
    steps = _steps()
    [rejected] = steps["s08_split"]["params"]["checks"]
    [warned] = steps["s08w1_warned"]["params"]["checks"]
    assert (steps["s12b_rejected_file"]["guard"], steps["s13b_warning_file"]["guard"]) == (
        f"s08_split.matched.0.check_id == '{rejected['id']}'",
        f"s08w1_warned.matched.0.check_id == '{warned['id']}'")
    for out, sel in (("s12b_rejected_file", "s12a_rejected_sheet"),
                     ("s13b_warning_file", "s13a_warning_sheet")):
        assert steps[out]["params"]["columns"] == [c["as"] for c in steps[sel]["params"]["columns"]]
