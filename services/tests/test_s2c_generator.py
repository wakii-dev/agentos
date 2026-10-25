"""Stage S2c — generator rules + lint for the HR pilot gaps, and the golden behaviour they buy.

Generator (``scripts/_pack_from_template_{flow,parts}.py``, config data only, rules §3.2):

* **code map** (item 3, OQ-H6-1) — a comparison row whose condition asks "sai loại?" gets a
  table-lookup part before its comparison: the document's label → the system's code through
  an authored pack TABLE; an unmapped label is ``left_only`` ⇒ no comparison, a person;
* **audience** (item 5) — a notify row naming "CBNV" also messages the employee directly
  (``long-chill.send_employee_message``, L2); the platform notify (run owner = HR) stays;
* **finding filter** (item 7, H4 P2) — a whole comparison folded into a result file first
  goes through the rule check, the author's checks naming the finding bucket(s).

Lint (item 8, H4 P3): a pack table bound as a RULE table folds into checks offline.
Golden (shared fake engine, real ops): an unmapped leave type routes to a person; WF-HR-02
reads the payroll system for the FILE's employees (item 6) and its result file lists
findings only; the CBNV message carries the resolved ticket id.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import GoldenMocks
from services.tests.test_s2_h4_pack import _run as h4_run, payroll_store  # noqa: F401
from services.tests.test_s2_h6_golden import GOLDEN, _records, _run as h6_run, platform  # noqa: F401
from services.tests.test_s2b_support import object_store  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import pack_from_template as cli  # noqa: E402

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
TEMPLATES = next((d for d in (ROOT / "tmp", ROOT.parent) if (d / "ams").is_dir()), ROOT / "tmp")
XLSX = {"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
        "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}
needs_templates = pytest.mark.skipif(not all(p.is_file() for p in XLSX.values()),
                                     reason="use-case workbooks are local (B's files)")


def _doc(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _steps(doc: dict, wf_id: str) -> dict[str, dict]:
    wf = next(w for w in doc["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _generated(tmp_path: Path, drop: tuple[str, ...] = (), fold_drop: tuple[str, ...] = ()):
    """Drafts generated with config sections removed (the rule switched OFF)."""
    cfg = json.loads(cli.CONFIG.read_text(encoding="utf-8"))
    for key in drop:
        cfg.pop(key)
    for key in fold_drop:
        cfg["report_fold"].pop(key)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    files = cli.generate(XLSX, config=path)
    return {p.stem: json.loads(text) for p, text in files.items() if p.suffix == ".json"}


# ── generator rules ─────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    """Drafts generated NOW from the templates + the shipped config (not the checked-in
    files — those are pinned by ``--check``); the rule's code is what is under test."""
    if not all(p.is_file() for p in XLSX.values()):
        pytest.skip("use-case workbooks are local (B's files)")
    return _generated(tmp_path_factory.mktemp("fresh"))


@needs_templates
def test_a_category_question_gets_the_code_lookup_before_its_comparison(tmp_path, fresh):
    draft = fresh["hr-h6-social-insurance"]
    ids = list(_steps(draft, "wf_hr_08"))
    assert ids[ids.index("s03c_code_map") + 1] == "s03d_compare"
    assert _steps(draft, "wf_hr_08")["s03c_code_map"]["skill_ref"]["skill_id"] == "table_lookup"
    off = _generated(tmp_path, drop=("code_map",))["hr-h6-social-insurance"]
    assert not [i for i in _steps(off, "wf_hr_08") if i.endswith("_code_map")]


@needs_templates
def test_a_notify_row_naming_cbnv_messages_the_employee_and_keeps_hr_cc(tmp_path, fresh):
    draft = fresh["hr-h6-social-insurance"]
    steps = _steps(draft, "wf_hr_08")
    assert steps["s06a_notify"]["activity"] == "notify_send"  # HR (run owner) CC'd
    assert steps["s06b_send_employee_message"]["skill_ref"]["skill_id"] == \
        "mcp_long_chill_send_employee_message"
    assert steps["s06b_send_employee_message"]["depends_on"] == ["s06a_notify"]
    off = _generated(tmp_path, drop=("notify_audiences",))["hr-h6-social-insurance"]
    assert "s06_notify" in _steps(off, "wf_hr_08")


@needs_templates
def test_a_whole_comparison_is_cut_to_its_findings_before_the_result_file(tmp_path, fresh):
    draft = fresh["hr-h4-payroll-data-control"]
    steps = _steps(draft, "wf_hr_02")
    assert steps["s05a_findings"]["inputs"] == {"rows": "${s04c_compare.reconciled}"}
    assert steps["s05a_findings"]["skill_ref"]["skill_id"] == "row_rule_check"
    assert steps["s05c_fold"]["inputs"]["second"] == "${s05a_findings.exceptions}"
    off = _generated(tmp_path, fold_drop=("finding_filter",))["hr-h4-payroll-data-control"]
    assert _steps(off, "wf_hr_02")["s05b_fold"]["inputs"]["second"] == \
        "${s04c_compare.reconciled}"


# ── lint: rule tables ────────────────────────────────────────────────────────


def _lint(doc: dict) -> list:
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    return lint_pack(doc, build_context())


def test_lint_vets_rule_table_rows_offline():
    doc = _doc(PACKS / "hr-h4-payroll-data-control.json")
    assert [f.check for f in _lint(doc)] == []
    bad = copy.deepcopy(doc)
    bad["tables"][0]["rows"][0]["op"] = "~~"
    found = [f for f in _lint(bad) if f.check == "rule_table"]
    assert found and "s02_evaluator" in found[0].where and "cb_adjustment_rules" in found[0].message
    clash = copy.deepcopy(doc)
    clash["tables"][0]["rows"][0]["check_id"] = "thieu_ma_nv"  # also a const check id
    found = [f for f in _lint(clash) if f.check == "rule_table"]
    assert found and "thieu_ma_nv" in found[0].message
    severity = copy.deepcopy(doc)
    severity["tables"][0]["rows"][0]["severity"] = "fatal"
    assert [f for f in _lint(severity) if f.check == "rule_table"]


# ── golden behaviour ─────────────────────────────────────────────────────────


@pytest.fixture
def mcp_calls(monkeypatch):
    seen: list[tuple[str, str, dict]] = []
    real = GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        seen.append((server, tool, copy.deepcopy(arguments)))
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(GoldenMocks, "run", run)
    return seen


def test_an_unmapped_leave_type_is_not_compared_and_goes_to_a_person(tmp_path, platform):
    code, _, _ = h6_run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "long_chau")
    assert code == 0
    run = _records(tmp_path)["h08_unmapped_leave_type_to_person"]["run"]
    [row] = run["outputs"]["s03c_code_map"]["rows_mapped"]
    assert row["_join_status"] == "left_only" and row["type"] is None
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status["s03d_compare"] == status["s07_report"] == "skipped"
    assert run["status"] == "degraded" and "bảng mã loại nghỉ" in run["error"]
    matched = _records(tmp_path)["h08_continuous_match_file"]["run"]["outputs"]
    [cmp] = matched["s03d_compare"]["reconciled"]  # the code IS compared now
    assert (cmp["_match"], cmp["type_left"], cmp["type_right"]) == ("match", "sick", "sick")


def test_the_cbnv_message_names_the_ticket_and_carries_no_health_data(tmp_path, platform,
                                                                      mcp_calls):
    h6_run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "fptshop")
    sent = [a for s, t, a in mcp_calls if (s, t) == ("long-chill", "send_employee_message")]
    assert sent and sent[0]["employee_id"] == "NV-MOCK-0101"
    assert "SSC-MOCK-0101" in sent[0]["text"] and "${" not in sent[0]["text"]
    assert not any(w in sent[0]["text"].lower() for w in ("ốm", "thai", "om dau"))


def test_the_payroll_read_takes_the_employees_of_the_file(tmp_path, payroll_store, mcp_calls):
    code, _, _ = h4_run(tmp_path, "wf_hr_02", "fptshop")
    assert code == 0
    from services.runtime.ai.eval.workflow_golden_data import load_golden

    cases = load_golden(GOLDEN / "wf_hr_02.jsonl").cases
    reads = [a for s, t, a in mcp_calls if (s, t) == ("payroll", "list_payroll_rows")]
    assert len(reads) == len(cases)
    for case, args in zip(cases, reads, strict=True):
        assert "employee_ids" not in case["trigger"]["inputs"]
        ids = [r["employee_id"] for r in case["trigger"]["inputs"]["file"]]
        assert args["employee_ids"] == list(dict.fromkeys(i for i in ids if i))


def test_the_result_file_lists_findings_only(tmp_path, payroll_store):
    h4_run(tmp_path, "wf_hr_02", "fptshop")
    records = {json.loads(line)["id"]: json.loads(line) for line in
               (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()}

    def rows(case: str) -> list[dict]:
        out = records[case]["run"]["outputs"]["s05c_fold"]["rows"]
        return out["records"] if isinstance(out, dict) else out

    assert rows("cb_clean_file_no_finding") == []
    on_system = rows("cb_lines_already_on_the_system")
    assert on_system and {r["_match"] for r in on_system} == {"match"}
    assert {r["check_id"] for r in on_system} == {"trung_he_thong"}
    assert all(r.get("check_id") or r.get("_rows") for r in rows("cb_mixed_file_planted_problems"))
