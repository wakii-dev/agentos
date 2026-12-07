"""WF-HR-12b ``wf_hr_12b`` — giảm BHXH do nghỉ thai sản.

Spec ``docs/specs/hr-12b-bhxh-decrease-maternity.html`` (B duyệt 2026-11-02). A workflow of the H6
BHXH worker ``hr-h6-social-insurance`` (authoring fragment, spec hr-bhxh-worker-consolidation);
HR-12a (``test_hr_bhxh_decrease_pack.py``) is the base.

Pinned (red when the property breaks):
  * R-1: s01 reads aegis ``lc-inside-hr.getMaternityLeaveEmployees(fromDate, toDate)`` (read, L0)
    with the requester's token; the definition passes its contract trial on the mock;
  * R-2 / R-3: Z (``ket_thuc_dong``) and AD (``ngay_ky_qd``) are the maternity date itself (no
    +1), AG (``ly_do``) is 2 — on every row of the golden;
  * R-9 (#1981, 12a R-24): AA (``den_thang``) = the month of Z for days 1–14, the next month
    from day 15 (31/12 ⇒ 01 of the next year) — golden rows and the expression of BOTH
    workflows over every day of four years;
  * R-4: every other step is HR-12a's, byte for byte (the two workflows cannot drift apart);
  * R-5: name, chat-only trigger, intent examples / negatives in both directions;
  * R-6: ``health_data`` is declared, no model step;
  * R-8: ``from_date`` / ``to_date`` of BOTH workflows are ``type: date`` (the run form's
    DatePicker), still ISO ``YYYY-MM-DD`` (pattern kept), so the aegis arguments do not change;
  * 12b (and 12a) install only into long_chau; the golden passes every R-8 gate there, the
    broken one exits 1; 1.1.0 = 1.0.0 + the two-column run form (consolidation R-9); 1.2.0 =
    the AA day-15 rule (#1981); 1.3.0 = AB (``phuong_an``) is TS on every row (#2003, R-10),
    an unknown rate is still a reason (the check reads ``ty_le``).
"""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest

from services.tests._golden_fake_engine import MODEL_KINDS, compiled_definition
from services.tests.test_hr_bhxh_decrease_pack import (
    AEGIS, GOLDEN, MATERNITY_TOOL, WF as WF_A, WF_TENANTS, _pack, _records, _run,
)

WF = "wf_hr_12b"
NAME = "HR-12b - Giảm BHXH do nghỉ thai sản"
SKILL = ("mcp_lc_inside_hr_get_maternity_leave_employees", "1.0.0")
#: s01 as written: the tenant picks its Inside server (hr-12-fptshop-tenant R-3); SKILL
#: is what long_chau binds it to.
SOURCE = "mcp_${tenant.hr_maternity}_get_maternity_leave_employees"
S01_A, S01 = "s01_list_resigned", "s01_list_maternity"
ISO_DAY = "^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"


def _wf(wf_id: str = WF, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def test_the_workflow_is_hr_12b_in_the_same_pack_chat_only():
    wf = _wf()
    assert wf["name"] == wf["definition"]["name"] == NAME
    assert (wf["version"], wf["status"], wf["definition"]["workflow_id"]) == ("1.3.1", "published", WF)
    assert wf["triggers"] == [{"kind": "chat"}]
    assert wf["definition"]["form"] == {"columns": 2}  # consolidation R-9
    assert wf["source_ref"] == "docs/specs/hr-12b-bhxh-decrease-maternity.html"
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    assert wf["description"].startswith("Giảm BHXH do nghỉ thai sản")
    assert _steps()["s09_approval"]["payload"]["summary"].startswith("Giảm BHXH do nghỉ thai sản")


def test_health_data_is_declared_and_no_step_is_a_model():
    """R-6: maternity status is health data (Nghị định 13/2023)."""
    assert _wf()["data_classes"] == [*_wf(WF_A)["data_classes"], "health_data"]
    compiled = compiled_definition(_pack(), WF, "long_chau")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert kinds and not kinds & MODEL_KINDS


@pytest.mark.parametrize("wf_id", [WF_A, WF])
def test_the_period_inputs_are_date_pickers_still_iso(wf_id):
    """R-8: ``type: date`` ⇒ the run form draws the DatePicker (ISO in, dd/MM/yyyy shown);
    the pattern stays, so a chat-filled or API value is still checked as ``YYYY-MM-DD``."""
    inputs = {i["name"]: i for i in _wf(wf_id)["definition"]["inputs"]}
    for name in ("from_date", "to_date"):
        assert inputs[name]["type"] == "date" and inputs[name]["required"] is True
        assert inputs[name]["pattern"] == ISO_DAY
        assert "YYYY-MM-DD" not in inputs[name]["label"]


def test_s01_reads_the_maternity_tool_with_the_run_window():
    """R-1: ``${from_date}`` / ``${to_date}`` reach aegis as ``fromDate`` / ``toDate``."""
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
        == (AEGIS, MATERNITY_TOOL, "read")
    assert call["inputs"]["arguments"] == {"fromDate": "${from_date}", "toDate": "${to_date}"}
    tool = next(t for t in mock.load_fixture(AEGIS)["tools"] if t["name"] == MATERNITY_TOOL)
    assert set(call["inputs"]["arguments"]) == set(tool["input_schema"]["required"])
    entry = next(e for e in load_pack("library-inside")["skills"]
                 if (e["skill_id"], e["version"]) == SKILL)
    assert (entry["mcp_server"], entry["tools"], entry["delegation_level"]) == (
        AEGIS, [MATERNITY_TOOL], "L0")
    assert trial(mock, entry) == gate_signature(entry["spec"])


def _as_12b(steps_a: list[dict]) -> list[dict]:
    """HR-12a's steps with EXACTLY the HR-12b differences of spec §Design applied."""
    text = json.dumps(steps_a, ensure_ascii=False).replace(S01_A, S01)
    steps = {s["id"]: s for s in json.loads(text)}
    s01 = steps[S01]
    s01["title"] = "Lấy người nghỉ thai sản trong kỳ từ Inside"
    s01["skill_ref"] = {"skill_id": SOURCE, "version": SKILL[1]}
    derive = steps["s05_derive"]["params"]
    derive["column_formats"] = {("maternityLeaveDate" if k == "lastDay" else k): v
                                for k, v in derive["column_formats"].items()}
    exprs = {"ket_thuc_dong": "dt_text(maternityLeaveDate, 'dd/MM/yyyy')",
             "den_thang": "dt_text(dt_add_days(maternityLeaveDate, (32 - dt_day(maternityLeaveDate)) if dt_day(maternityLeaveDate) >= 15 else 0), 'MM/yyyy') if not_null(maternityLeaveDate) else ''", "ly_do": "2",
             "phuong_an": "'TS'"}  # #2003: AB is TS on every 12b row (12a: GH / GL)
    for d in derive["derivations"]:
        d["expr"] = exprs.get(d["as"], d["expr"])
    for check in steps["s06_check"]["params"]["checks"]:
        if check["id"] == "ngay_nghi_khong_doc_duoc":
            check["reason"] = "Không đọc được ngày nghỉ thai sản (maternityLeaveDate)"
        if check["id"] == "ty_le_ngoai_danh_muc":  # #2003: AB no longer carries the rate
            check["conditions"] = [{"column": "ty_le", "op": "==", "value": ""}]
    steps["s08_fill"]["params"]["filename"] = "d02-lt-decrease-maternity.xlsx"
    payload = steps["s09_approval"]["payload"]
    payload["summary"] = payload["summary"].replace(
        "Giảm BHXH do nghỉ việc, ngày làm việc cuối từ", "Giảm BHXH do nghỉ thai sản, ngày nghỉ thai sản từ")
    return list(steps.values())


def test_every_other_step_is_hr_12a_unchanged():
    """R-4: one HR rule change has to land in both workflows — this fails when they drift."""
    a, b = _wf(WF_A)["definition"], _wf()["definition"]
    assert b["steps"] == _as_12b(copy.deepcopy(a["steps"]))
    strip = ("label", "note")
    assert [{k: v for k, v in i.items() if k not in strip} for i in b["inputs"]] == \
        [{k: v for k, v in i.items() if k not in strip} for i in a["inputs"]]
    assert {k: v for k, v in b.items() if k not in ("steps", "inputs", "workflow_id", "name")} == \
        {k: v for k, v in a.items() if k not in ("steps", "inputs", "workflow_id", "name")}


def test_the_intents_do_not_overlap_in_either_direction():
    """R-5: thai sản → 12b, nghỉ việc → 12a; each one's examples are the other's negatives."""
    a, b = _wf(WF_A)["intent"], _wf()["intent"]
    assert len(b["examples"]) >= 8 and len(b["negative_examples"]) >= 3
    assert all("thai sản" in t or "sinh con" in t for t in b["examples"])
    assert not any("nghỉ việc" in t for t in b["examples"])
    assert set(a["examples"]) & set(b["negative_examples"])
    assert set(b["examples"]) & set(a["negative_examples"])
    assert not set(a["examples"]) & set(b["examples"])


# ── offline: the golden on the fake engine (real ops, real mock contract) ────

def test_12b_installs_into_both_tenants():
    from services.runtime.workforce_seed import pack_v2
    assert pack_v2.workflow_scope(_pack(), WF) == ["fptshop", "long_chau"]  # #2540 R-1
    assert pack_v2.workflow_scope(_pack(), WF_A) == list(WF_TENANTS)  # consolidation R-3


@pytest.mark.parametrize("tenant", ["long_chau"])
def test_the_golden_passes_every_r8_gate_in_long_chau(tmp_path, tenant):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{WF}_broken.jsonl", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_the_end_date_is_the_maternity_date_and_the_reason_code_is_2(tmp_path):
    """R-2 / R-3 / R-9 on the real ops: no +1 day, AA by the day-15 rule (31/12 ⇒ 01/2027),
    AG = 2 on every row; the flagged rows of HR-12a are flagged the same way (R-4)."""
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    golden = load_golden(GOLDEN / f"{WF}.jsonl")
    assert golden.config["workflow_id"] == WF and golden.config["synthetic"] is True
    _run(tmp_path, golden.path, "long_chau")
    records = _records(tmp_path)
    days = {"hbm_month_rules_and_error_rows": "10/2026", "hbm_first_of_month_is_that_month": "11/2026",
            "hbm_31_12_goes_to_january_bo_workplace": "12/2026"}
    for case, month in days.items():
        rows = records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]
        assert rows, case
        for row in rows:
            assert row["ly_do"] == 2, row
            assert row["ket_thuc_dong"] == row["ngay_ky_qd"] and row["ket_thuc_dong"][3:] == month
            assert row["den_thang"] == _aa(row["ket_thuc_dong"]), row
    month = records["hbm_month_rules_and_error_rows"]["run"]["outputs"]["s07_select"]
    by_code = {r["ma_nv"]: r for r in month["rows_templated"]["records"]}
    assert by_code["NV-MOCK-0311"]["ket_thuc_dong"] == "01/10/2026"  # not 02/10
    assert by_code["NV-MOCK-0312"]["ket_thuc_dong"] == "31/10/2026"  # not 01/11
    assert {c: by_code[c]["den_thang"] for c in ("NV-MOCK-0318", "NV-MOCK-0313", "NV-MOCK-0312")} == {
        "NV-MOCK-0318": "10/2026", "NV-MOCK-0313": "11/2026", "NV-MOCK-0312": "11/2026"}  # 14 · 15 · 31
    december = records["hbm_31_12_goes_to_january_bo_workplace"]["run"]["outputs"]["s07_select"]
    assert [r["den_thang"] for r in december["rows_templated"]["records"]] == ["01/2027"]
    assert by_code["NV-MOCK-0314"]["ghi_chu"] == "Thiếu số sổ BHXH"
    # #2003 (R-10): AB is TS on every row; 99PT still leaves AE empty and gives the reason
    assert {r["phuong_an"] for case in days for r in
            records[case]["run"]["outputs"]["s07_select"]["rows_templated"]["records"]} == {"TS"}
    assert by_code["NV-MOCK-0318"]["ty_le"] is None
    assert "Tỷ lệ đóng chưa xác định được" in by_code["NV-MOCK-0318"]["ghi_chu"].split("; ")


def _aa(z: str) -> str:
    """Independent oracle of R-9 / 12a R-24: Z ``dd/MM/yyyy`` → AA ``MM/yyyy``."""
    if not z:
        return ""
    day = dt.datetime.strptime(z, "%d/%m/%Y").date()
    if day.day < 15:
        return day.strftime("%m/%Y")
    return (day.replace(day=28) + dt.timedelta(days=4)).strftime("%m/%Y")


@pytest.mark.parametrize("wf_id, column, plus_one", [(WF_A, "lastDay", 1), (WF, "maternityLeaveDate", 0)])
def test_aa_follows_the_day_15_rule_on_every_day_of_four_years(wf_id, column, plus_one):
    """#1981: the shipped ``den_thang`` expression of 12a (Z = lastDay + 1) and 12b (Z = the
    maternity date) equals the oracle on every day 2026–2029 (month ends, 15/12, 29/02), and a
    missing date gives an empty AA (the unreadable-date check flags the row)."""
    from services.runtime.specs.expr_engine import evaluate

    derive = _steps(wf_id)["s05_derive"]["params"]["derivations"]
    expr = next(d["expr"] for d in derive if d["as"] == "den_thang")
    for n in range(366 * 4):
        src = dt.datetime(2026, 1, 1) + dt.timedelta(days=n)
        z = (src + dt.timedelta(days=plus_one)).strftime("%d/%m/%Y")
        assert evaluate(expr, {column: src}) == _aa(z), (wf_id, z)
    assert evaluate(expr, {column: None}) == ""
