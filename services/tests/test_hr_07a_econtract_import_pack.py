"""WF-HR-07a ``wf_hr_07a`` — chuẩn bị file import HĐLĐ lên eContract và PPX (H5 worker).

Spec ``docs/specs/hr-07a-econtract-import-prep.html`` (B duyệt 2026-11-11, v12 2026-11-13,
GitLab #1997). A fragment of ``hr-h5-labor-contract-review`` (1.3.0), Long Châu only; WF-HR-07
is held. The fake-engine golden run is HR-12a's ``_run`` (``test_hr_bhxh_decrease_pack``) with
this workflow's three intake steps and five marked templates.

Pinned (red when the property breaks):
  * R-1 / R-12: the H5 worker, ``long_chau`` only, chat trigger, two-column form, one
    workflow deployed; the run form is one upload + six stored files;
  * the 39 steps of the plan with their library skills (1.5.0, AD-34: sheet HĐ code trimmed
    by s04j, symbol by code grouped by ``table_group_summary`` s04k, joined s05c; no pair
    steps; 1.8.0: the two lists exported as Excel files); no approval, no model step;
  * R-3: ONE read call of ``lc-hr-profile.getEmployeeProfilesByCodes`` with the non-blank
    codes; the server block (AD-27: aegis server of its own) is reached like hr-h6's
    ``lc-inside-hr`` (aegis, the requester's token, L0, the mock at /mcp/<server_key>);
  * R-8 / R-9: the two result tables ("Bị loại", "Cảnh báo"); each template's markers sit
    on one row, follow the header (the marker rule) and ARE the select's columns, in order;
    every selected field is made by the workflow;
  * R-13: intents do not overlap with HR-12a … 12e;
  * the golden passes every R-8 gate in long_chau and the broken one exits 1.
Row-level rules (R-2 … R-11, Review Focus 1–5) are in ``…_pack_golden.py``.
"""
from __future__ import annotations

import json
import re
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
WF = "wf_hr_07a"
NAME = "HR-07a - Chuẩn bị file import HĐLĐ lên eContract và PPX"
FRAGMENT = PACKS / "authoring" / "fragments" / f"{WF}.json"
AEGIS, TOOL = "lc-hr-profile", "getEmployeeProfilesByCodes"
QUALIFIED = f"{AEGIS}.{TOOL}"
FILES = GOLDEN / "files"
#: run input → marked template fixture (AD-11: sheet "Import")
TEMPLATES = {"tpl_hdtv": FILES / "hr07a-hdtv-marked-template.xlsx",
             "tpl_hd12t": FILES / "hr07a-hd12t-marked-template.xlsx",
             "tpl_hd24t": FILES / "hr07a-hd24t-marked-template.xlsx",
             "tpl_hd24t_plbn": FILES / "hr07a-hd24t-plbn-marked-template.xlsx",
             "tpl_ppx": FILES / "hr07a-ppx-marked-template.xlsx"}
#: intake step → the run input it reads (AD-8: two file inputs, three intakes)
INTAKES = {"s01_contract_list": "contract_list", "s04c_job_title_table": "hdld_mapping",
           "s04h_contract_type_table": "hdld_mapping"}
#: branch → (template input, marker count, output file) — AD-11, Ruling PPX = 27
BRANCHES = {"hdtv": ("tpl_hdtv", 55, "hr07a-econtract-hdtv.xlsx"),
            # 1.9.0 (AD-38): HR LC's form V3 — kí mới (có thử việc) 45, tái kí (ko PLBN) 33,
            # tái kí (có PLBN) 66 markers; HD TV unchanged
            "hd12t": ("tpl_hd12t", 45, "hr07a-econtract-hd12t.xlsx"),
            "hd24t": ("tpl_hd24t", 33, "hr07a-econtract-hd24t.xlsx"),
            "hd24t_plbn": ("tpl_hd24t_plbn", 66, "hr07a-econtract-hd24t-plbn.xlsx"),
            "ppx": ("tpl_ppx", 27, "hr07a-ppx-import.xlsx")}
#: the Mã mẫu codes of the contract list (the first four templates, in order)
BRANCH_CODES = ["HDTV", "HD12T", "HD24T", "HD24T_PLBN"]
#: 1.9.0 (AD-39): the mapping sheet is "Phân loại HĐ" of HR LC's file V3 (replaces sheet HĐ);
#: the workflow reads A code, B symbol and E the contract type name written on the contract
#: (Loai_HD — data, no longer a fixed table)
SHEET_HD = "Phân loại HĐ"
SHEET_HD_COLUMNS = ["Mã loại Hợp đồng hiện tại", "Ký hiệu Hợp đồng hiện tại", "Tên loại Hợp đồng"]
#: the sheet's columns the workflow does not read: C internal name, D eContract form name, F note
SHEET_HD_UNREAD = ["Tên Hợp đồng hiện tại", "Tên Hợp đồng Econtract", "Ghi chú"]
STEPS = [  # (step id, skill_id, version) — the plan's table as built (1.8.0: 39)
    ("s01_contract_list", "uploaded_table_intake", "1.2.0"),
    ("s02_rename", "template_columns_select", "1.0.1"),
    ("s02f_with_code", "rule_partition", "1.0.0"),
    ("s03_inside", "mcp_lc_hr_profile_get_employee_profiles_by_codes", "1.1.0"),
    ("s04c_job_title_table", "uploaded_table_intake", "1.1.0"),
    ("s04h_contract_type_table", "uploaded_table_intake", "1.2.0"),
    ("s04j_contract_key", "column_derive", "1.1.0"),
    ("s04k_contract_symbol", "table_group_summary", "1.0.1"),
    ("s05a_join_inside", "table_lookup", "1.0.0"),
    ("s05b_join_job_title", "table_lookup", "1.0.0"),
    ("s05c_join_contract_type", "table_lookup", "1.0.0"),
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
        (f"s11_{b}", "template_report_fill", "1.2.0"))),
    # 1.8.0: the "Bị loại" / "Cảnh báo" lists as Excel files (Vietnamese headers)
    ("s12a_rejected_sheet", "template_columns_select", "1.0.1"),
    ("s12b_rejected_file", "table_report_file", "1.1.0"),
    ("s13a_warning_sheet", "template_columns_select", "1.0.1"),
    ("s13b_warning_file", "table_report_file", "1.1.0"),
]
RESULT_STEPS = [  # T-5 "result_steps" as built
    {"columns": ["ma_nv", "ten_nv", "ma_mau", "ly_do_loi"], "step": "s08e_rejected",
     "labels": {"ly_do_loi": "Lý do", "ma_mau": "Mã mẫu", "ma_nv": "Mã NV", "ten_nv": "Tên NV"}},
    {"columns": ["ma_nv", "ten_nv", "canh_bao"], "step": "s08w2_warnings",
     "labels": {"canh_bao": "Cảnh báo", "ma_nv": "Mã NV", "ten_nv": "Tên NV"}},
]

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def golden_run(tmp_path: Path, name: str = WF, pack: dict | None = None):
    """``(exit code, scores, engine)`` of ``<name>.jsonl`` on the fake engine (HR-12a's
    ``_run``: real upload bridge for the three intakes, the five marked templates)."""
    return _run(tmp_path, GOLDEN / f"{name}.jsonl", "long_chau", pack or _pack(),
                intakes=INTAKES, templates=TEMPLATES)


def rows(value) -> list[dict]:
    """The records of a step output: a frame envelope or plain records."""
    return value["records"] if isinstance(value, dict) and "records" in value else value


# ── offline: shape ───────────────────────────────────────────────────────────


def test_the_workflow_is_hr_07a_of_the_h5_worker_long_chau_only():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == (
        "1.9.0", "published", WF)
    assert pack["pack_version"] == "1.7.0" and pack["worker"]["worker_id"] == "wk_hr_h5"
    assert pack_v2.workflow_scope(pack, WF) == ["long_chau"]  # FPT Shop has its own (AD-7)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}
    # + HR-07b (T-9), + HR-07a FPT Shop (spec hr-07-fptshop)
    deployed = [WF, "wf_hr_07b", "wf_hr_07a_fptshop"]
    assert [w["id"] for w in pack["workflows"]] == deployed
    assert pack["intent_labels"] == [f"workflow:{w}" for w in deployed]
    assert pack["deployment"]["tenants"] == ["fptshop", "long_chau"]
    assert wf["source_ref"] == "docs/specs/hr-07a-econtract-import-prep.html"
    assert wf == json.loads(FRAGMENT.read_text("utf-8"))["workflow"]  # verbatim


def test_the_run_form_is_one_upload_and_six_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert list(inputs) == ["contract_list", "hdld_mapping", *TEMPLATES]
    for name, spec in inputs.items():
        assert (spec["type"], spec["required"], spec["accept"]) == ("file", True, ".xlsx"), name
        assert spec.get("stored", False) is (name != "contract_list"), name
        # run-input-sample-file R-7: only HR's own list offers "Tải file mẫu"
        assert spec.get("sample", False) is (name == "contract_list"), name
        assert len(spec["label"]) <= 48, name
    assert inputs["contract_list"]["provenance"] == "real"  # HR's own list, every run
    assert {inputs[n]["provenance"] for n in list(inputs)[1:]} == {"synthetic"}
    note = inputs["contract_list"]["note"]  # the person filling the file sees the 4 codes
    assert "Tải file mẫu" in note and all(c in note for c in BRANCH_CODES), note
    assert all(f"({c})" in inputs[i]["label"] for i, c in zip(TEMPLATES, BRANCH_CODES))


def test_sheet_hd_requires_only_the_three_columns_the_workflow_reads():
    """1.9.0 (AD-39): sheet "Phân loại HĐ" of HR LC's file V3 — of its 6 columns the workflow
    reads A code, B symbol and E contract type name; the code is read as text. C, D and F are
    never read, so a sheet without them must not stop the run, and no step names them (red
    when a pair on the form column comes back)."""
    params = _steps()["s04h_contract_type_table"]["params"]
    assert params["sheet"] == SHEET_HD
    assert params["required_columns"] == SHEET_HD_COLUMNS
    assert params["text_columns"] == ["Mã loại Hợp đồng hiện tại"]
    assert all(c == c.strip() for c in SHEET_HD_COLUMNS)
    text = json.dumps(_wf()["definition"]["steps"], ensure_ascii=False)
    assert not [c for c in SHEET_HD_UNREAD if c in text]
    assert "khoa_ma_mau" not in text


def test_column_c_of_the_contract_list_is_the_contract_to_sign():
    """v12 (OQ-B24): the header of column C is "Mã loại HĐ mới" in the step and in every
    contract-list fixture; the run form note names neither a conversion nor a pair (AD-34)."""
    from openpyxl import load_workbook

    params = _steps()["s01_contract_list"]["params"]
    assert params["required_columns"][2] == "Mã loại HĐ mới" in params["text_columns"]
    for path in sorted(FILES.glob("hr07a-contract-list-*.xlsx")):
        assert load_workbook(path, read_only=True).active.cell(1, 3).value == "Mã loại HĐ mới"
    note = {i["name"]: i for i in _wf()["definition"]["inputs"]}["contract_list"]["note"]
    assert "mũi tên" not in note and "quy đổi theo" not in note
    assert "mã HĐ sẽ ký" in note and "cặp" not in note


def test_the_steps_are_the_39_of_the_plan_with_their_skills():
    steps = _wf()["definition"]["steps"]
    assert [(s["id"], s["skill_ref"]["skill_id"], s["skill_ref"]["version"])
            for s in steps] == STEPS
    assert len(steps) == 39 and not any(s.get("type") == "approval" for s in steps)
    compiled = compiled_definition(_pack(), WF)
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS
    assert not any(s["type"] == "approval" for s in compiled["steps"])


def test_every_call_is_a_read_of_the_one_inside_tool():
    """R-3: one call for the whole batch, only codes HR filled (``s02f_with_code``)."""
    calls = [s for s in compiled_definition(_pack(), WF)["steps"]
             if s.get("activity") == "mcp_call"]
    assert [(s["inputs"]["server"], s["inputs"]["tool"], s["inputs"]["compiled_effects"])
            for s in calls] == [(AEGIS, TOOL, "read")]
    assert calls[0]["inputs"]["arguments"] == {"employeeCodes": "${s02f_with_code.unmatched.*.ma_nv}"}
    blank = _steps()["s02f_with_code"]["params"]["checks"]
    assert [c["conditions"] for c in blank] == [[{"column": "ma_nv", "op": "==", "value": ""}]]


def test_the_inside_server_block_is_its_own_aegis_server_reached_like_hr_h6():
    """AD-27 (aegis MR !165 review, K5): ``getEmployeeProfilesByCodes`` is served by its own
    aegis server ``lc-hr-profile`` — no other pack declares it — and
    is reached exactly like hr-h6's ``lc-inside-hr`` (aegis, the requester's token, L0,
    timeout, the mock at ``/mcp/<server_key>``); ``lc-inside-hr`` no longer serves it."""
    from tools.mcp_mock import load_fixture

    # the FPT Shop workflow brings its own server ict-hr-profile (spec hr-07-fptshop R-4)
    [mine] = [s for s in _pack()["mcp_servers"] if s["server_key"] == AEGIS]
    h6 = next(s for s in load_pack_file("hr-h6-social-insurance.json")["mcp_servers"]
              if s["server_key"] == "lc-inside-hr")
    assert (mine["server_key"], mine["allow_tools"]) == (AEGIS, [TOOL])
    same = ("transport", "token_strategy", "delegation_level", "timeout_s")
    assert {k: mine[k] for k in same} == {k: h6[k] for k in same}
    assert (mine["transport"], mine["token_strategy"], mine["delegation_level"]) == (
        "aegis", "user", "L0")
    assert mine["base_url"] == h6["base_url"].replace("lc-inside-hr", AEGIS) == (
        f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}")
    assert "aegis_server" not in mine  # the aegis key IS the server_key
    others = [p.name for p in PACKS.glob("*.json") if p.name != PACK_FILE
              and AEGIS in {s.get("server_key") for s in
                            json.loads(p.read_text("utf-8")).get("mcp_servers") or []}]
    assert others == []
    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert (tool["effects"], tool["delegation_level"]) == ("read", "L0")
    assert TOOL not in {t["name"] for t in load_fixture("lc-inside-hr")["tools"]}


def test_result_steps_show_the_two_tables_with_titles_and_labels():
    steps = _steps()
    assert (steps["s08e_rejected"]["title"], steps["s08w2_warnings"]["title"]) == (
        "Bị loại", "Cảnh báo")
    assert _wf()["definition"]["result_steps"] == RESULT_STEPS
    for table in RESULT_STEPS:
        selected = [c["as"] for c in steps[table["step"]]["params"]["columns"]]
        assert selected == table["columns"]


def _slug(text: str) -> str:
    """The marker rule of the run form note: lower case, no diacritics, non-alnum → ``_``."""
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


def _template(branch: str) -> tuple[list[str], list[str]]:
    """``(markers, markers the header row gives by the marker rule)`` of one template."""
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATES[BRANCHES[branch][0]])["Import"]
    marked = {c.row for row in ws.iter_rows() for c in row
              if isinstance(c.value, str) and MARKER.match(c.value)}
    assert len(marked) == 1, marked  # one marker row per sheet (engine rule)
    [row] = marked
    cells = [c for c in ws[row] if c.value is not None]
    assert all(isinstance(c.value, str) and MARKER.match(c.value) for c in cells)
    markers = [MARKER.match(c.value).group(1) for c in cells]
    if branch == "ppx":  # row 3 = field code; column B (Action) has none: row 2 "Action: …"
        expected = [_slug(ws.cell(3, c.column).value or
                          str(ws.cell(2, c.column).value).split(":")[0]) for c in cells]
    else:  # row 1 = BU "Tên dữ liệu"
        expected = _numbered([_slug(ws.cell(row - 1, c.column).value) for c in cells])
    return markers, expected


@pytest.mark.parametrize("branch", list(BRANCHES))
def test_each_template_has_its_markers_on_one_row_and_matches_the_select(branch):
    """R-9 three-way: header row → marker (the rule) → the select's columns, in order."""
    template_input, count, filename = BRANCHES[branch]
    markers, from_header = _template(branch)
    steps = _steps()
    selected = [c["as"] for c in steps[f"s10_{branch}"]["params"]["columns"]]
    assert markers == from_header == selected
    assert len(markers) == len(set(markers)) == count
    fill = steps[f"s11_{branch}"]["params"]
    assert fill == {"filename": filename, "mode": "marker", "sheet": "Import",
                    "template_input": template_input}
    assert steps[f"s11_{branch}"]["inputs"] == {"rows": f"${{s10_{branch}.rows_templated}}"}


def test_the_select_reads_only_columns_the_workflow_makes():
    """Every s10 ``field`` exists upstream: a renamed HR column, an Inside field of the tool
    contract, a REQUIRED column of sheet Chức danh / HĐ (a missing one stops the run), or a
    derivation of s06 — so no marker is filled from a column that may not be there."""
    from tools.mcp_mock import load_fixture

    steps = _steps()
    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    made = {c["as"] for c in steps["s02_rename"]["params"]["columns"]}
    made |= set(tool["output_schema"]["properties"]["items"]["items"]["properties"])
    for sid in ("s04c_job_title_table", "s04h_contract_type_table"):
        made |= set(steps[sid]["params"]["required_columns"])
    for sid in ("s06a_dates", "s06b_texts"):
        made |= {d["as"] for d in steps[sid]["params"]["derivations"]}
    for branch in BRANCHES:
        fields = {c["field"] for c in steps[f"s10_{branch}"]["params"]["columns"]}
        assert fields <= made, (branch, sorted(fields - made))


def test_the_intents_do_not_overlap_with_hr_12():
    """R-13: no example is another workflow's; "báo tăng BHXH … ký hợp đồng" (12c) is a
    negative here, so the two contract-signing intents stay apart."""
    mine = _wf()["intent"]
    assert len(mine["examples"]) >= 8 and len(mine["negative_examples"]) >= 3
    h6 = load_pack_file("hr-h6-social-insurance.json")
    for other in h6["workflows"]:
        theirs = other["intent"]
        assert not set(mine["examples"]) & set(theirs["examples"]), other["id"]
    increase = next(w for w in h6["workflows"] if w["id"] == "wf_hr_12c")["intent"]
    assert set(mine["negative_examples"]) & set(increase["examples"])
    assert not any("BHXH" in t for t in mine["examples"])


# ── offline: the golden on the fake engine (real ops, real mock contract) ────


@pytest.fixture(scope="module")
def batch(tmp_path_factory):
    """One run of the golden, shared by the tests that read its records."""
    tmp = tmp_path_factory.mktemp("h07a")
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
        assert not re.search(r"[0-9]{9,}", text)  # R-17: no long digit run
        for case in golden.cases:
            for spec in case["trigger"]["inputs"].values():
                assert (FILES / spec["fixture_file"]).is_file(), spec
                assert spec["fixture_file"].startswith("hr07a-"), spec
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1


def test_the_golden_passes_every_gate_in_long_chau(batch):
    code, scores, _ = batch
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0
    assert len(scores["cases"]) == 9


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = golden_run(tmp_path, f"{WF}_broken")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


@pytest.mark.parametrize(("case", "step", "named"), [
    ("h07a_missing_column_stops", "s01_contract_list", ["thiếu cột bắt buộc: Mức lương HĐ"]),
    ("h07a_duplicate_code_stops", "s01_contract_list", ["'NV-MOCK-0701'", "'Mã NV'"]),
    ("h07a_empty_file_stops", "s01_contract_list", ["không có dòng"]),
    ("h07a_501_rows_stops", "s01_contract_list", ["501 dòng, quá 500"]),
    ("h07a_missing_sheet_stops", "s04h_contract_type_table",
     ["sheet 'Phân loại HĐ' không tồn tại"]),
    ("h07a_inside_403_stops", "s03_inside",
     ["status: 403", "User không có quyền xem dữ liệu này."]),
])
def test_every_stop_names_what_hr_must_fix_and_fills_no_file(batch, case, step, named):
    """Fail loud (R-2 / R-3 / R-10): the run stops AT that step with the column / code /
    count / sheet in the error; no s11 step ran, so no half-filled file reaches HR. (The
    golden pins status + step; the text is engine-specific, so it is pinned here.)"""
    run = batch[2][case]["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "failed" and steps[step] == "failed"
    assert run["error"].startswith(f"{step}:")
    for text in named:
        assert text in run["error"], (text, run["error"])
    assert not {f"s11_{b}" for b in BRANCHES} & set(steps)
    calls = batch[2][case]["mock"]["final"][AEGIS]["calls"].get(QUALIFIED, 0)
    assert calls == (0 if step == "s01_contract_list" else 1)


def _edited_mapping_run(tmp_path: Path, deleted: list[tuple[str, str]], base: str,
                        case_id: str, expect: dict | None = None):
    """One golden case ``base`` on a copy of the synthetic mapping file with the ``deleted``
    (sheet, column) pairs removed (built here, no new fixture); ``(exit code, scores, run)``."""
    import shutil

    from openpyxl import load_workbook

    files = tmp_path / "golden" / "files"
    files.mkdir(parents=True)
    for path in FILES.glob("hr07a-*.xlsx"):
        shutil.copy(path, files / path.name)
    book = load_workbook(files / "hr07a-mapping-synthetic.xlsx")
    for sheet, column in deleted:
        ws = book[sheet]
        [at] = [c.column for c in ws[1] if c.value == column]
        ws.delete_cols(at)
    book.save(files / "hr07a-mapping-edited.xlsx")
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = next(json.loads(line) for line in lines if f'"{base}"' in line)
    case["id"] = case_id
    case["trigger"]["inputs"]["hdld_mapping"]["fixture_file"] = "hr07a-mapping-edited.xlsx"
    if expect is not None:
        case["expect"] = expect(case["expect"])
    golden = tmp_path / "golden" / f"{WF}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    code, scores, _ = _run(tmp_path / "run", golden, "long_chau", _pack(), intakes=INTAKES,
                           templates=TEMPLATES)
    return code, scores, _records(tmp_path / "run")[case_id]["run"]


@pytest.mark.parametrize(("sheet", "column", "step"), [
    ("Chức danh", "Người ký HĐ", "s04c_job_title_table"),
    *((SHEET_HD, column, "s04h_contract_type_table") for column in SHEET_HD_COLUMNS),
])
def test_a_mapping_sheet_missing_a_column_stops_naming_sheet_and_column(tmp_path, sheet,
                                                                        column, step):
    """R-4 "thiếu cột": the stored mapping file with one required column deleted stops the
    run at its intake step, naming the sheet and the column; no file is filled."""
    def stops_at_step(expect: dict) -> dict:
        decisions = expect["decisions"]
        decisions.pop("steps.s04h_contract_type_table.status")
        decisions[f"steps.{step}.status"] = "failed"
        return expect

    code, scores, run = _edited_mapping_run(tmp_path, [(sheet, column)],
                                            "h07a_missing_sheet_stops",
                                            "h07a_mapping_missing_column_stops", stops_at_step)
    assert code == 0 and run["status"] == "failed", scores
    assert run["error"].startswith(f"{step}:")
    assert f"sheet '{sheet}' thiếu cột bắt buộc: {column}" in run["error"], run["error"]
    assert not {s["step_id"] for s in run["steps"]} & {f"s11_{b}" for b in BRANCHES}


def test_a_sheet_hd_without_columns_c_d_and_f_runs_the_golden_batch(tmp_path, batch):
    """B 2026-11-13 / AD-34, 1.9.0: the mapping with C, D and F of sheet "Phân loại HĐ"
    deleted gives the batch case exactly: its own expectations pass (strict) and the same
    files with the same rows are filled. Red when s04h requires C, D or F again (the run
    stops at s04h) or a step reads D (a pair: the run fails or its rows change)."""
    code, scores, run = _edited_mapping_run(
        tmp_path, [(SHEET_HD, column) for column in SHEET_HD_UNREAD],
        "h07a_batch_rules_and_rejections", "h07a_batch_without_c_d_e")
    assert (code, run["status"], run["error"]) == (0, "succeeded", None), (
        run["error"], [c for c in scores["cases"] if not c["strict"]])
    full = batch[2]["h07a_batch_rules_and_rejections"]["run"]
    assert _files(run) == _files(full) and len(_files(run)) == len(BRANCHES)
    for sid in ("s08e_rejected", "s08w2_warnings"):
        assert run["outputs"][sid] == full["outputs"][sid], sid


# ── R-8 / AD-18: a template with no employee gets no file ────────────────────

ONE_ROW = "NV-MOCK-0702"  # r02: a valid 0005 + HD12T row with ppxCode + HSNS ⇒ HD12T + PPX


def _without_fill_guards() -> dict:
    """A COPY of the finished pack whose fill steps have no guard (the repo file untouched)."""
    import copy

    pack = copy.deepcopy(_pack())
    fills = [s for s in _wf(pack)["definition"]["steps"] if s["id"].startswith("s11_")]
    assert len(fills) == len(BRANCHES) and all(s.pop("guard") for s in fills)
    return pack


def _one_row_run(tmp_path: Path, pack: dict) -> dict:
    """The batch case on a contract list cut down to r02 only (built here from the synthetic
    list, no new fixture); its record (run + steps)."""
    import shutil

    from openpyxl import load_workbook

    files = tmp_path / "golden" / "files"
    files.mkdir(parents=True)
    for path in FILES.glob("hr07a-*.xlsx"):
        shutil.copy(path, files / path.name)
    book = load_workbook(files / "hr07a-contract-list-synthetic.xlsx")
    ws = book.active
    for at in range(ws.max_row, 1, -1):
        if ws.cell(at, 1).value != ONE_ROW:
            ws.delete_rows(at)
    assert ws.max_row == 2
    book.save(files / "hr07a-contract-list-one-row.xlsx")
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = next(json.loads(line) for line in lines
                if '"h07a_batch_rules_and_rejections"' in line)
    case["id"] = "h07a_one_hd12t_row"
    case["trigger"]["inputs"]["contract_list"]["fixture_file"] = "hr07a-contract-list-one-row.xlsx"
    case["expect"] = {"decisions": {"run.status": "succeeded",
                                    f"calls.{QUALIFIED}": 1},
                      "evidence": [{"conclusion": "outputs.s10_hd12t.rows_templated",
                                    "tools": [QUALIFIED]}]}
    golden = tmp_path / "golden" / f"{WF}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    code, scores, _ = _run(tmp_path / "run", golden, "long_chau", pack, intakes=INTAKES,
                           templates=TEMPLATES)
    assert code == 0, scores
    return _records(tmp_path / "run")["h07a_one_hd12t_row"]["run"]


def _files(run: dict) -> dict[str, int]:
    """filename → rows of every file the run filled (a skipped fill step has no output)."""
    return {d["filename"]: run["outputs"][sid]["report"]["row_count"]
            for sid in run["outputs"] if sid.startswith("s11_")
            for d in run["outputs"][sid]["report"]["deliverables"]}


def test_each_list_file_is_guarded_like_the_fills():
    """1.8.0: the list files are skipped when the list is empty — like the fills, the guard
    reads the first listed row's ``check_id`` of the partition that makes the list."""
    steps = _steps()
    [rejected] = steps["s08_split"]["params"]["checks"]
    [warned] = steps["s08w1_warned"]["params"]["checks"]
    assert (steps["s12b_rejected_file"]["guard"], steps["s13b_warning_file"]["guard"]) == (
        f"s08_split.matched.0.check_id == '{rejected['id']}'",
        f"s08w1_warned.matched.0.check_id == '{warned['id']}'")
    # 1.8.1: the column order is declared — a real run hands the table over with its keys
    # sorted (Temporal JSON), so a file without ``columns`` came out "Lý do, Mã NV, …"
    for out, sel, name in (("s12b_rejected_file", "s12a_rejected_sheet", "hr07a-rejected-list"),
                           ("s13b_warning_file", "s13a_warning_sheet", "hr07a-warning-list")):
        assert steps[out]["params"] == {
            "filename": f"{name}.xlsx",
            "columns": [c["as"] for c in steps[sel]["params"]["columns"]]}


def test_each_fill_is_guarded_on_its_own_partition():
    """The guard reads the partition's first ``check_id`` (always set on a matched row): a
    scalar, so the rewritten guard stays far under ``MAX_EXPRESSION_LENGTH`` whatever the row
    width, and a spilled partition has the cell read before the step (#1886)."""
    steps = _steps()
    for branch in BRANCHES:
        [part] = steps[f"s09_{branch}"]["params"]["checks"]
        assert steps[f"s11_{branch}"]["guard"] == \
            f"s09_{branch}.matched.0.check_id == '{part['id']}'"
        assert "degrade_when_skipped" not in steps[f"s11_{branch}"]  # a skip is expected


def test_a_template_with_no_employee_gets_no_file_and_the_run_succeeds(tmp_path):
    """R-8 "mỗi mẫu có nhân viên một file": one HD12T row ⇒ the run succeeds with the HD12T
    and PPX files only; the other three fill steps are skipped (not failed, not degraded).
    Red when the guards are removed: five files, three of them header-only."""
    run = _one_row_run(tmp_path / "guarded", _pack())
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert (run["status"], run["error"]) == ("succeeded", None)
    assert {f"s11_{b}": steps[f"s11_{b}"] for b in BRANCHES} == {
        "s11_hdtv": "skipped", "s11_hd12t": "succeeded", "s11_hd24t": "skipped",
        "s11_hd24t_plbn": "skipped", "s11_ppx": "succeeded"}
    assert _files(run) == {"hr07a-econtract-hd12t.xlsx": 1, "hr07a-ppx-import.xlsx": 1}
    # 1.8.0: no "Bị loại" / "Cảnh báo" row ⇒ no list file (B 2026-11-26 "không tạo file")
    assert (steps["s12b_rejected_file"], steps["s13b_warning_file"]) == ("skipped", "skipped")
    assert not {"s12b_rejected_file", "s13b_warning_file"} & set(run["outputs"])
    unguarded = _one_row_run(tmp_path / "unguarded", _without_fill_guards())
    assert unguarded["status"] == "succeeded"
    assert _files(unguarded) == {name: (1 if b in ("hd12t", "ppx") else 0)
                                 for b, (_, _, name) in BRANCHES.items()}
