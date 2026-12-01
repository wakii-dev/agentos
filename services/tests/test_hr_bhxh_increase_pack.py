"""WF-HR-12c ``wf_hr_12c`` — tăng BHXH do ký HĐLĐ lần đầu.

Spec ``docs/specs/hr-12c-bhxh-increase-new-contract.html`` (B duyệt 2026-11-03). A fragment of
the H6 BHXH worker ``hr-h6-social-insurance``; HR-12a (``test_hr_bhxh_decrease_pack.py``)
provides the shared helpers (fake engine run, pack loader).

Pinned (red when the property breaks):
  * R-1: s01 reads aegis ``lc-inside-hr.getFirstContractEmployees(fromDate, toDate)`` (read,
    L0) and the library definition passes its contract trial on the mock;
  * R-2 / R-3: X = AD = ``contractSignDate`` (dd/MM/yyyy, real Excel dates in the file), Y its
    month; AB TL ⇔ ``dualInsuranceFlag`` true, else TM (null ⇒ TM + reason; #2004: the ON of
    #1981 was a mistake, ON is 12d's); AE / AF follow AB;
  * OQ-9: no sổ BHXH ⇒ no reason (12d: a reason — set in its own s05x);
  * R-4 / R-6: the 28 template markers are exactly the filled fields; AC and AG are always
    empty (#1842, B 2026-11-05: s05x makes them null, s08 numbers nothing);
  * R-5: every row stays in the file, reasons in BN;
  * R-7: the boundary with 12d — ``SHARED_STEPS`` / ``assert_shared_steps_equal`` (12d calls it);
  * R-13 (v10, #2633): Long Châu only — BO ``ma_shop`` = shopOrganCode and the 80000 row
    highlight of the Long Châu template; the FPT Shop file keeps its 28 columns
    (``${tenant.hr_12c_shop_code}`` + ``template_report_fill@1.4.0`` ``optional_columns``);
  * R-8 / R-9 / R-10: worker, tenant, trigger, form; intents both ways; no model step.
"""
from __future__ import annotations

import copy
import io
import json
from datetime import datetime

import pytest

from services.tests._golden_fake_engine import MODEL_KINDS, compiled_definition
from services.tests.test_hr_bhxh_decrease_pack import (
    AEGIS, GOLDEN, MARKER, WF as WF_A, _pack, _records, _run,
)

WF = "wf_hr_12c"
NAME = "HR-12c - Tăng BHXH do ký HĐLĐ lần đầu"
TOOL = "getFirstContractEmployees"
SKILL = ("mcp_lc_inside_hr_get_first_contract_employees", "1.0.0")
#: s01 as written: the tenant picks its Inside server (hr-12-fptshop-tenant R-3); SKILL
#: is what long_chau binds it to.
SOURCE = "mcp_${tenant.hr_inside}_get_first_contract_employees"
#: The 28-marker D02-LT form: 12c at FPT Shop and 12d (both tenants) — no {{ma_shop}} cell.
TEMPLATE = GOLDEN / "files" / "d02lt-increase-marked-template.xlsx"
#: The Long Châu form of 12c (v10, R-13): TEMPLATE + BO {{ma_shop}} + the 80000 row rule.
TEMPLATE_LC = GOLDEN / "files" / "d02lt-increase-new-contract-lc-marked-template.xlsx"
SHEET = "Tăng BHXH"
ISO_DAY = "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"

#: The PRIVATE steps of each increase workflow (spec §Design "Ranh giới"): its source, the
#: step that makes the per-workflow columns and, since v10 (#2633), the column selection and
#: the template fill (12c has ``ma_shop`` and template_report_fill@1.4.0, 12d does not). Every other step is SHARED with 12d, byte for byte
#: (bar the copy in WORKFLOW_COPY).
PRIVATE_STEPS = ("s01_list_first_contract", "s05x_variant", "s07_select", "s08_fill")
#: The per-workflow columns s05x makes (HR 2026-11-03, #1842): X, AB, AD, AC and AG (both
#: always empty) and the switch of the shared check ``thieu_so_so_bhxh`` (12c false: no sổ
#: ⇒ no reason; 12d true: no sổ ⇒ a reason).
VARIANT_COLUMNS = ("hieu_luc_tu_ngay", "phuong_an", "ngay_ky_qd", "so_qd", "chua_co_so",
                   "bat_buoc_so_so_bhxh")
#: 12c's own extra column (v10, R-13): its expression is the tenant parameter.
C_ONLY_COLUMNS = ("ma_shop",)
SHOP_CODE = "${tenant.hr_12c_shop_code}"
#: Source columns only the private step may read (12d's source has no contractSignDate).
PRIVATE_SOURCE_COLUMNS = ("contractSignDate", "socialInsuranceCode")
SHARED_STEPS = ("s02m_ward_region_table", "s02j_job_title_table", "s02t_address_table",
                "s02a_job_title", "s03_ward_region", "s04_address", "s05_derive", "s06_check",
                "s06b_ward_note", "s09_approval")
#: The step order of an increase workflow, by role (12d asserts the same).
STEP_ORDER = (PRIVATE_STEPS[0], *SHARED_STEPS[:6], PRIVATE_STEPS[1], *SHARED_STEPS[6:9],
              PRIVATE_STEPS[2], PRIVATE_STEPS[3], SHARED_STEPS[9])
#: Marker → template column (spec "Điền từng cột"); AC (so_qd) and AG stay empty (#1842).
MARKERS = {
    "A": "ma_nv", "B": "ho_ten", "C": "so_so_bhxh", "D": "ngay_sinh", "E": "nu", "F": "cccd",
    "G": "chuc_danh", "L": "noi_lam_viec", "M": "tien_luong", "X": "hieu_luc_tu_ngay",
    "Y": "hieu_luc_tu_thang", "AB": "phuong_an", "AC": "so_qd", "AD": "ngay_ky_qd",
    "AE": "ty_le", "AF": "doi_tuong", "AG": "chua_co_so", "AH": "ma_vung", "AK": "ma_tinh_kcb",
    "AL": "ma_noi_kcb", "AM": "quoc_tich", "AN": "dan_toc", "AP": "dia_chi_khai_sinh",
    "AQ": "xa_khai_sinh", "AR": "dia_chi_lien_he", "AS": "xa_lien_he", "AU": "sdt",
    "BN": "ghi_chu"}
#: The Long Châu form of 12c adds BO (v10, R-13).
MARKERS_LC = {**MARKERS, "BO": "ma_shop"}


def _wf(wf_id: str = WF, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


#: The per-workflow COPY inside the shared steps (spec §Design "Ranh giới"): the delivered
#: file name and the approval summary. Everything else in a shared step is the same rule.
WORKFLOW_COPY = (("s08_fill", "params", "filename"), ("s09_approval", "payload", "summary"))


def shared_steps(definition: dict, source_step: str) -> list[dict]:
    """The shared steps of an increase workflow, with its source step id normalised to
    ``{source}`` (the one place a shared step may name the private source) and its own
    copy (:data:`WORKFLOW_COPY`) normalised to ``{workflow copy}``."""
    keep = [copy.deepcopy(s) for s in definition["steps"] if s["id"] in SHARED_STEPS]
    for step in keep:
        for sid, block, key in WORKFLOW_COPY:
            if step["id"] == sid:
                step[block][key] = "{workflow copy}"
    return json.loads(json.dumps(keep, ensure_ascii=False).replace(source_step, "{source}"))


def assert_shared_steps_equal(other: dict, other_source: str) -> None:
    """R-7: 12d calls this with its own definition — red as soon as one HR rule change lands
    in one increase workflow only. Steps differ only in the private source step id."""
    mine = _wf()["definition"]
    assert [s["id"] for s in other["steps"] if s["id"] in SHARED_STEPS] == list(SHARED_STEPS)
    assert shared_steps(other, other_source) == shared_steps(mine, PRIVATE_STEPS[0])


# ── offline: shape ───────────────────────────────────────────────────────────

def test_the_workflow_is_hr_12c_of_the_bhxh_worker_in_both_tenants_chat_only():
    from services.runtime.workforce_seed import pack_v2

    pack, wf = _pack(), _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == ("1.2.0", "published", WF)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}
    assert wf["source_ref"] == "docs/specs/hr-12c-bhxh-increase-new-contract.html"
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert pack["worker"]["worker_id"] == "wk_hr_h6"
    assert pack_v2.workflow_scope(pack, WF) == ["fptshop", "long_chau"]  # #2540 R-1
    assert f"workflow:{WF}" in pack["intent_labels"]


def test_the_run_form_is_two_iso_date_pickers_and_two_stored_files():
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert list(inputs) == ["from_date", "to_date", "bhxh_template", "bhxh_mapping"]
    for name in ("from_date", "to_date"):
        assert inputs[name]["type"] == "date" and inputs[name]["required"] is True
        assert inputs[name]["pattern"] == ISO_DAY
    for name in ("bhxh_template", "bhxh_mapping"):
        assert inputs[name]["type"] == "file" and inputs[name]["stored"] is True


def test_s01_reads_the_first_contract_tool_with_the_run_window():
    """R-1: ``${from_date}`` / ``${to_date}`` reach aegis as ``fromDate`` / ``toDate``."""
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature
    from services.runtime.workforce_seed import load_pack

    step = _steps()[PRIVATE_STEPS[0]]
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
    import json

    from services.tests._golden_fake_engine import PACKS

    blocks = [json.loads((PACKS / "authoring" / "fragments" / f"{w}.json").read_text("utf-8"))
              ["mcp_servers"] for w in (WF_A, "wf_hr_12b", WF)]
    assert blocks[0] == blocks[1] == blocks[2]
    assert TOOL in blocks[2][0]["allow_tools"]


def test_no_step_is_a_model_and_nothing_is_written():
    compiled = compiled_definition(_pack(), WF, "long_chau")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert {s["inputs"]["compiled_effects"] for s in calls} == {"read"}
    assert compiled["steps"][-1]["type"] == "approval"


# ── the boundary with 12d (R-7) ──────────────────────────────────────────────

def test_the_steps_are_the_private_two_plus_the_shared_ones_in_order():
    ids = [s["id"] for s in _wf()["definition"]["steps"]]
    assert ids == list(STEP_ORDER)


def test_the_variant_step_outputs_exactly_the_boundary_columns():
    """HR 2026-11-03: AD and the sổ rule differ between 12c and 12d, so they are private."""
    derive = _steps()["s05x_variant"]
    assert [d["as"] for d in derive["params"]["derivations"]] == [*VARIANT_COLUMNS,
                                                                  *C_ONLY_COLUMNS]
    assert derive["depends_on"] == ["s04_address"]
    assert _steps()["s05_derive"]["depends_on"] == ["s05x_variant"]
    shared = _steps()["s05_derive"]["params"]
    made = {d["as"] for d in shared["derivations"]}
    assert not made & set(VARIANT_COLUMNS)  # the shared step never recomputes a private column
    reads = json.dumps(shared, ensure_ascii=False)
    for column in PRIVATE_SOURCE_COLUMNS:  # 12d's source has no contractSignDate
        assert column not in reads, column
    by_as = {d["as"]: d["expr"] for d in derive["params"]["derivations"]}
    assert by_as["ngay_ky_qd"] == by_as["hieu_luc_tu_ngay"] == (
        "dt_text(contractSignDate, 'dd/MM/yyyy')")  # OQ-12: X = AD in 12c
    assert by_as["bat_buoc_so_so_bhxh"] == "false"


def test_the_book_number_check_is_switched_by_the_private_flag():
    """The shared check fires only where the workflow's s05x sets the flag: 12c never (AG = 1
    instead); a 12d-like flag (true, AG empty) gives "Thiếu số sổ BHXH" on the real op."""
    check = next(c for c in _steps()["s06_check"]["params"]["checks"]
                 if c["id"] == "thieu_so_so_bhxh")
    assert check["conditions"] == [
        {"column": "bat_buoc_so_so_bhxh", "op": "==", "value": True},
        {"column": "socialInsuranceCode", "op": "==", "value": ""}]
    assert (check["reason"], check["severity"]) == ("Thiếu số sổ BHXH", "error")


def test_the_shared_step_comparison_is_red_when_one_rule_drifts():
    """R-7 self-test: the helper 12d uses must fail on a one-word drift."""
    import json

    definition = copy.deepcopy(_wf()["definition"])
    assert_shared_steps_equal(definition, PRIVATE_STEPS[0])
    other_source = "s01_list_maternity_return"  # 12d's own source id passes
    renamed = json.loads(json.dumps(definition, ensure_ascii=False)
                         .replace(PRIVATE_STEPS[0], other_source))
    assert_shared_steps_equal(renamed, other_source)
    check = next(s for s in definition["steps"] if s["id"] == "s06_check")
    check["params"]["checks"][0]["reason"] += "."
    with pytest.raises(AssertionError):
        assert_shared_steps_equal(definition, PRIVATE_STEPS[0])


def test_shared_steps_reuse_hr_12a_where_the_rule_is_the_same():
    """Steps whose HR rule did not change are 12a's verbatim (one place to fix a common bug)."""
    a = {s["id"]: s for s in _wf(WF_A)["definition"]["steps"]}
    c = _steps()
    for sid in ("s02j_job_title_table", "s02t_address_table", "s04_address", "s06b_ward_note"):
        assert c[sid] == a[sid], sid


# ── the template and the columns (R-4, R-6) ─────────────────────────────────

def _template_markers(path=TEMPLATE_LC) -> dict[str, str]:
    from openpyxl import load_workbook

    ws = load_workbook(path)[SHEET]
    found = {c.column_letter: MARKER.match(c.value).group(1) for row in ws.iter_rows()
             for c in row if isinstance(c.value, str) and MARKER.match(c.value)}
    assert {c.row for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and MARKER.match(c.value)} == {7}
    return found


def test_the_template_has_the_28_markers_on_row_7_of_the_real_sheet():
    from openpyxl import load_workbook

    assert _template_markers() == MARKERS_LC  # Long Châu: + BO (v10, R-13)
    assert _template_markers(TEMPLATE) == MARKERS  # FPT Shop / 12d form: unchanged
    wb = load_workbook(TEMPLATE_LC)
    assert wb.sheetnames == [SHEET]
    ws = wb[SHEET]
    assert (ws["X7"].number_format, ws["AD7"].number_format) == ("dd/mm/yyyy",) * 2
    assert ws["Y7"].number_format == "@"
    assert ws["BN2"].value == "Ghi chú lỗi" and ws["BN5"].value == "64"
    assert ws["BO2"].value == "Mã shop/ Mã bộ phận" and ws["BO5"].value == "65"
    [rule_range] = [str(r.sqref) for r in ws.conditional_formatting]
    [rule] = ws.conditional_formatting[rule_range]
    assert rule_range == "A7:BO7" and rule.formula == ['$BO7&""="80000"']


def test_the_selected_fields_are_exactly_the_markers_and_ac_ag_are_null():
    """#1842: AC (so_qd) and AG (chua_co_so) are selected like every marker but s05x makes
    them null, and s08 numbers nothing (no column_map) — both columns stay empty. v10 (R-13):
    ``ma_shop`` is the 29th, optional for a form without its cell (FPT Shop)."""
    selected = [c["as"] for c in _steps()["s07_select"]["params"]["columns"]]
    fill = _steps()["s08_fill"]
    assert (fill["skill_ref"]["skill_id"], fill["skill_ref"]["version"]) == (
        "template_report_fill", "1.4.0")
    assert fill["params"]["sheet"] == SHEET and fill["params"]["mode"] == "marker"
    assert fill["params"]["optional_columns"] == list(C_ONLY_COLUMNS)
    assert "column_map" not in fill["params"]
    assert sorted(selected) == sorted(MARKERS_LC.values()) and selected[-1] == "ma_shop"
    assert len(selected) == len(set(selected)) == 29
    exprs = {d["as"]: d["expr"] for d in _steps()["s05x_variant"]["params"]["derivations"]}
    assert (exprs["so_qd"], exprs["chua_co_so"]) == ("null", "null")


def test_the_shop_code_comes_from_inside_at_long_chau_and_is_null_at_fpt_shop():
    """R-13: one definition, the tenant parameter decides — Long Châu reads shopOrganCode
    (absent ⇒ the expression fails loud), FPT Shop (whose source has no such field) null."""
    exprs = {t: {d["as"]: d["expr"] for d in next(
        s for s in compiled_definition(_pack(), WF, t)["steps"] if s["id"] == "s05x_variant")
        ["config"]["skill_spec"]["operations"][0]["params"]["derivations"]}["ma_shop"]
        for t in ("long_chau", "fptshop")}
    assert exprs == {"long_chau": "shopOrganCode", "fptshop": "null"}
    assert {d["as"]: d["expr"] for d in _steps()["s05x_variant"]["params"]["derivations"]
            }["ma_shop"] == SHOP_CODE


def test_a_long_chau_source_without_the_shop_code_field_fails_loud():
    """R-13 fail-loud: Long Châu's bound expression reads the field — absent ⇒ the step stops
    (never a silently empty BO); FPT Shop's ``null`` never reads it."""
    from services.runtime.specs.expr_engine import evaluate

    with pytest.raises(Exception, match="shopOrganCode"):
        evaluate("shopOrganCode", {"employeeCode": "NV-MOCK-0411"})
    assert evaluate("shopOrganCode", {"shopOrganCode": "80000"}) == "80000"
    assert evaluate("null", {"employeeCode": "NV-MOCK-0411"}) is None


def test_the_fpt_shop_instance_runs_end_to_end_on_the_28_column_form(tmp_path):
    """R-13 through the REAL compiled fptshop definition (bound ``${tenant.*}``, binder →
    capabilities → renderers): ma_shop is null on every row and the 28-marker form is filled
    — the run succeeds only because the empty column left the table (else a marker error)."""
    _run(tmp_path, GOLDEN / f"{WF}.jsonl", "fptshop", template=TEMPLATE)
    run = _records(tmp_path)[MONTH]["run"]
    assert run["status"] == "succeeded", run.get("error")
    rows = run["outputs"]["s07_select"]["rows_templated"]["records"]
    assert len(rows) == 10 and all(r["ma_shop"] is None for r in rows)
    report = run["outputs"]["s08_fill"]["report"]
    assert [d["filename"] for d in report["deliverables"]] == ["d02-lt-increase-new-contract.xlsx"]


def test_the_template_carries_no_personal_data():
    """R-12: the marked template is the HR header rows + markers only."""
    from openpyxl import load_workbook

    ws = load_workbook(TEMPLATE_LC)[SHEET]
    assert ws.max_row == 7  # header rows 1–6 + the marker row, no employee row
    comments = [(c.comment.text, c.comment.author) for row in ws.iter_rows() for c in row
                if c.comment]
    assert comments == [("cố định", "HR"), ("cố định", "HR")]  # no person's name
    assert all(c.value is None or MARKER.match(str(c.value)) for c in ws[7])


# ── intent (R-9) ─────────────────────────────────────────────────────────────

def test_the_intents_do_not_overlap_with_12a_12b():
    c = _wf()["intent"]
    assert len(c["examples"]) >= 8 and len(c["negative_examples"]) >= 3
    assert all("tăng" in t for t in c["examples"])
    assert not any("giảm" in t or "thai sản" in t for t in c["examples"])
    for other in (WF_A, "wf_hr_12b"):
        o = _wf(other)["intent"]
        assert not set(c["examples"]) & set(o["examples"]), other
        assert set(c["examples"]) & set(o["negative_examples"]), other
    assert not set(c["examples"]) & set(_wf("wf_hr_08")["intent"]["examples"])

# ── offline: the golden on the fake engine (real ops, real mock contract) ────

MONTH = "hbi_month_rules_and_error_rows"

def _golden(tmp_path, name: str = WF):
    return _run(tmp_path, GOLDEN / f"{name}.jsonl", "long_chau", template=TEMPLATE_LC)

def test_the_golden_names_synthetic_pii_clean_files():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    assert _wf()["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    assert len(load_golden(GOLDEN / f"{WF}_broken.jsonl").cases) == 1

def test_the_golden_passes_every_r8_gate_in_long_chau(tmp_path):
    code, scores, _ = _golden(tmp_path)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0

def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _golden(tmp_path, f"{WF}_broken")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0

def test_x_and_ad_are_the_contract_date_and_the_variant_follows_the_dual_flag(tmp_path):
    """R-2 / R-3: X = AD = the first-contract date (no +1), Y its month (31/12 stays in
    12/2026); TL only when dualInsuranceFlag is true, else TM (#2004); a null flag is TM plus a
    warn note."""
    _golden(tmp_path)
    records = _records(tmp_path)
    months = {MONTH: "10/2026", "hbi_first_of_month_is_that_month": "11/2026",
              "hbi_31_12_stays_in_december_bo_dual": "12/2026"}
    for case, month in months.items():
        rows = records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]
        assert rows, case
        for row in rows:
            assert row["hieu_luc_tu_ngay"] == row["ngay_ky_qd"]
            if row["ngay_ky_qd"]:
                assert row["hieu_luc_tu_thang"] == month == row["ngay_ky_qd"][3:]
            assert (row["phuong_an"], row["ty_le"], row["doi_tuong"]) in (
                ("TM", 32, 1), ("TL", 0.5, 6))
    rows = {r["ma_nv"]: r for r in records[MONTH]["run"]["outputs"]["s07_select"]
            ["rows_templated"]["records"]}
    assert rows["NV-MOCK-0411"]["hieu_luc_tu_ngay"] == "01/10/2026"  # not 02/10
    assert rows["NV-MOCK-0412"]["phuong_an"] == "TL"  # dualInsuranceFlag true
    assert rows["NV-MOCK-0414"]["phuong_an"] == "TM"  # null flag ⇒ TM + note (#2004)
    assert "Chưa có cờ đóng BHXH 2 nơi, tạm để TM" in rows["NV-MOCK-0414"]["ghi_chu"].split("; ")
    assert "ON" not in {r["phuong_an"] for c in months  # ON is 12d only (#2004)
                        for r in records[c]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]}
    assert rows["NV-MOCK-0420"]["ghi_chu"] == (
        "Không đọc được ngày hiệu lực (cột X); Không đọc được ngày hiệu lực")

def test_a_missing_book_number_is_not_an_error_and_ag_stays_empty(tmp_path):
    """OQ-9 / #1842: empty or null sổ BHXH ⇒ no reason of its own; AG is empty on every
    row (it used to be 1 when the sổ was missing)."""
    _golden(tmp_path)
    rows = {r["ma_nv"]: r for r in _records(tmp_path)[MONTH]["run"]["outputs"]["s07_select"]
            ["rows_templated"]["records"]}
    assert "sổ" not in rows["NV-MOCK-0415"]["ghi_chu"]  # only "Thiếu mức lương"
    assert all(r["chua_co_so"] is None and r["so_qd"] is None for r in rows.values())


def test_a_12d_like_flag_reports_the_missing_book_and_leaves_ag_empty(tmp_path):
    """The same shared steps with 12d's private choice (flag true, AG null): rows without a
    sổ get "Thiếu số sổ BHXH" in BN and AG stays empty; rows with one are unchanged."""
    pack = copy.deepcopy(_pack())
    variant = next(s for s in _wf(pack=pack)["definition"]["steps"] if s["id"] == "s05x_variant")
    exprs = {d["as"]: d for d in variant["params"]["derivations"]}
    exprs["bat_buoc_so_so_bhxh"]["expr"], exprs["chua_co_so"]["expr"] = "true", "null"
    _run(tmp_path, GOLDEN / f"{WF}.jsonl", "long_chau", pack=pack, template=TEMPLATE_LC)
    rows = {r["ma_nv"]: r for r in _records(tmp_path)[MONTH]["run"]["outputs"]["s07_select"]
            ["rows_templated"]["records"]}
    for code in ("NV-MOCK-0414", "NV-MOCK-0415"):  # "" and null sổ
        assert rows[code]["chua_co_so"] is None and "Thiếu số sổ BHXH" in rows[code]["ghi_chu"]
    assert rows["NV-MOCK-0411"]["ghi_chu"] == "" and rows["NV-MOCK-0411"]["chua_co_so"] is None

@pytest.mark.parametrize(("cell", "padded"), [
    (1, "01"), ("1", "01"), (1.0, "01"), (" 5 ", "05"), ("01", "01"), (99, "99"),
    ("12", "12"), (None, ""), ("", "")])
def test_the_kcb_province_code_is_two_digit_text(cell, padded):
    """R-6: AK is text padded to 2 digits (the mapping sheet holds it as a number)."""
    from services.runtime.specs.expr_engine import evaluate

    expr = next(d["expr"] for d in _steps()["s05_derive"]["params"]["derivations"]
                if d["as"] == "ma_tinh_kcb")
    assert evaluate(expr, {"col": {"Mã tỉnh KCB": cell}}) == padded


@pytest.mark.parametrize("plan", ["GH", "", None])  # ON is a known plan (12d, #2002)
def test_an_unknown_plan_leaves_rate_and_group_empty(plan):
    """R-5: s05x yields only TM / TL in 12c, so ``ty_le_khong_xac_dinh`` cannot fire on the
    golden; the shared rule still leaves AE / AF empty for any other plan (12d may send one)."""
    from services.runtime.specs.expr_engine import evaluate

    d = {x["as"]: x["expr"] for x in _steps()["s05_derive"]["params"]["derivations"]}
    assert evaluate(d["ty_le"], {"phuong_an": plan}) is None
    assert evaluate(d["doi_tuong"], {"phuong_an": plan}) is None

def test_the_filled_sheet_leaves_ac_ag_empty_and_keeps_every_flagged_row(tmp_path):
    """R-4 / R-5 / #1842: the frame s08 delivers fills the marked template: X and AD real
    dates, Y text, AC and AG empty on every row, reasons in BN."""
    import pandas as pd
    from openpyxl import load_workbook

    from services.runtime.report_delivery.template_marker import fill_marker_template

    _golden(tmp_path)
    report = _records(tmp_path)[MONTH]["run"]["outputs"]["s08_fill"]["report"]
    frame = report["frame"]
    assert report["deliverables"][0]["filename"] == "d02-lt-increase-new-contract.xlsx"
    assert len(frame) == 10  # = totalEmployee of the window
    assert all(r["so_qd"] is None and r["chua_co_so"] is None for r in frame)
    filled = fill_marker_template(pd.DataFrame(frame), TEMPLATE_LC.read_bytes(), sheet=SHEET,
                                  optional=C_ONLY_COLUMNS)
    assert filled.rows == 10 and filled.warnings == ()
    ws = load_workbook(io.BytesIO(filled.content))[SHEET]
    at = {ws.cell(r, 1).value: r for r in range(7, 17)}
    first = at["NV-MOCK-0411"]
    assert (ws[f"X{first}"].value, ws[f"AD{first}"].value) == (datetime(2026, 10, 1),) * 2
    assert (ws[f"Y{first}"].value, ws[f"AB{first}"].value, ws[f"AC{first}"].value) == (
        "10/2026", "TM", None)
    assert (ws[f"AK{first}"].value, ws[f"AM{first}"].value, ws[f"AN{first}"].value) == (
        "99", "VN", "01")
    assert ws[f"L{first}"].value == "Số 11 Đường Mock, Phường Hòa Bình, Thành phố Cần Thơ"
    assert (ws[f"AB{at['NV-MOCK-0412']}"].value, ws[f"AE{at['NV-MOCK-0412']}"].value) == (
        "TL", 0.5)
    assert all(ws[f"AC{r}"].value is None and ws[f"AG{r}"].value is None for r in at.values())
    assert ws[f"BN{at['NV-MOCK-0419']}"].value == "Thiếu số điện thoại"
    assert ws[f"BN{at['NV-MOCK-0411']}"].value in (None, "")
    second = at["NV-MOCK-0412"]  # permanentWard "09102": the leading zero survives (R-6)
    assert (ws[f"AQ{second}"].value, ws[f"AS{second}"].value) == ("09102", "09102")
    # CCCD and phone keep their leading zero as text (Excel would drop it from a number)
    assert (ws[f"F{first}"].value, ws[f"AU{first}"].value) == ("00990411", "090****411")
    tpl = load_workbook(TEMPLATE_LC)[SHEET]  # rows 1–6 of the HR file are left as they are
    assert [[(c.value, c.number_format) for c in r] for r in ws.iter_rows(max_row=6)] == \
        [[(c.value, c.number_format) for c in r] for r in tpl.iter_rows(max_row=6)]
    # R-13 (Long Châu): BO = shopOrganCode as text; the 80000 rule covers every written row
    assert ws[f"BO{first}"].value == "SHOP-MOCK-11" and ws[f"BO{at['NV-MOCK-0413']}"].value == "80000"
    [(sqref, rules)] = [(str(r.sqref), r.rules) for r in ws.conditional_formatting]
    assert sqref == "A7:BO16" and rules[0].formula == ['$BO7&""="80000"']
    assert "80000" not in (ws[f"BN{at['NV-MOCK-0413']}"].value or "")  # no reason of its own


def test_the_fpt_shop_file_is_the_28_column_file_it_always_was(tmp_path):
    """R-13: at FPT Shop ma_shop is null on every row and its form has no {{ma_shop}} cell, so
    the column leaves the table and the file is byte-identical to the one without it."""
    import pandas as pd

    from services.runtime.report_delivery.template_marker import fill_marker_template

    _golden(tmp_path)
    frame = pd.DataFrame(_records(tmp_path)[MONTH]["run"]["outputs"]["s08_fill"]["report"]
                         ["frame"])
    fpt = frame.assign(ma_shop=None)
    before = fill_marker_template(fpt.drop(columns=["ma_shop"]), TEMPLATE.read_bytes(),
                                  sheet=SHEET)
    after = fill_marker_template(fpt, TEMPLATE.read_bytes(), sheet=SHEET,
                                 optional=C_ONLY_COLUMNS)
    assert after.content == before.content and after.rows == 10
    with pytest.raises(ValueError, match="ma_shop có dữ liệu"):  # a Long Châu frame on the
        fill_marker_template(frame, TEMPLATE.read_bytes(), sheet=SHEET,  # old form stops
                             optional=C_ONLY_COLUMNS)

FORBIDDEN_MESSAGE = "User không có quyền xem dữ liệu này."

def test_inside_403_stops_the_run_at_the_source_never_an_empty_list(tmp_path):
    """Boundary contract 403 (aegis a5e5acf): a caller without the HR right on Inside gets
    403 FORBIDDEN. It reaches the hub as an aegis tool error and is read by the ONE canonical
    reader (``mcp_aegis_result.tool_error_hook``: reason not_permitted, code
    upstream_forbidden), so s01 fails with the Inside message. Nothing downstream runs and no
    file is filled; an empty list with an empty D02-LT would be silently wrong."""
    from tools.mcp_mock import load_fixture

    tool = next(t for t in load_fixture(AEGIS)["tools"] if t["name"] == TOOL)
    assert json.loads(tool["fixtures"]["__forbidden__"]["$tool_error"].split("response: ", 1)[1]
                      ) == {"error": "FORBIDDEN", "message": FORBIDDEN_MESSAGE}
    lines = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()
    case = json.loads(next(line for line in lines[1:] if json.loads(line)["id"] == MONTH))
    case["id"] = "hbi_inside_forbidden"
    case["mock"] = {"fixtures": {AEGIS: {f"{AEGIS}.{TOOL}": "__forbidden__"}}}
    case["expect"]["decisions"] = {f"calls.{AEGIS}.{TOOL}": 1, "run.status": "failed",
                                   "writes": 0}
    files = tmp_path / "files"  # the runner reads fixture_file beside the golden
    files.mkdir()
    for name in ("hr12-bhxh-mapping-synthetic.xlsx", TEMPLATE_LC.name):
        (files / name).write_bytes((GOLDEN / "files" / name).read_bytes())
    golden = tmp_path / f"{WF}_forbidden.jsonl"
    golden.write_text(f"{lines[0]}\n{json.dumps(case, ensure_ascii=False)}\n", "utf-8")
    code, scores, _ = _run(tmp_path, golden, "long_chau", template=TEMPLATE_LC)
    run = _records(tmp_path)["hbi_inside_forbidden"]["run"]
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "failed" and steps["s01_list_first_contract"] == "failed"
    assert FORBIDDEN_MESSAGE in run["error"] and "status: 403" in run["error"]
    assert not {"s05_derive", "s06_check", "s07_select", "s08_fill", "s09_approval"} & set(steps)
    assert "s07_select" not in (run.get("outputs") or {})
    assert scores["cases"][0]["failed_fields"] == [], scores["cases"][0]
