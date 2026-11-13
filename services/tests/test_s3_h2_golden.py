"""Factory Stage 3 H2 — the WF-HR-04 golden, scored OFFLINE (R-8 format), plus the lint case.

The B-golden runner drives the shared fake engine, which EXECUTES the finished pack: the
candidate pool comes from the golden case through the platform dataset-store double
(``agentos-dataset``), and the REAL scorer / outcome / group lookup / group-pass-rate /
report ops run on the real interpreter, with the real guard evaluator and terminal status.
No model is called (the optional CV OCR step is skipped: no image CV in these cases).

Cases (synthetic HS-MOCK-* candidates, no person):
  * balanced — every candidate scored (none dropped), rates equal ⇒ shortlist file, HR approves;
  * disparity — group B meets every criterion at 0.25 of group A ⇒ adverse impact, the
    shortlist file is NOT produced, the run DEGRADES with the reason and HR still decides;
  * HR rejects — nothing after the human decision;
  * unknown pool — fails loud (never an empty shortlist);
  * lint case — a sensitive attribute in the criteria / evidence is refused before install.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests._golden_fake_engine import PACKS, compile_workflows, realm_roles, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "hr-h2-candidate-screening.json"
TENANTS = ("fptshop", "long_chau")
GROUP = "nhom_do_luong"

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _run(tmp_path: Path, name: str, tenant: str, pack: dict | None = None):
    return run_golden(GOLDEN / f"{name}.jsonl", tmp_path,
                      compile_workflows(pack or _pack(), tenant), tenant=tenant)


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in rows}


def _case(case_id: str) -> dict:
    return next(c for c in load_golden(GOLDEN / "wf_hr_04.jsonl").cases if c["id"] == case_id)


def test_the_golden_files_are_synthetic_pii_clean_and_use_realm_roles():
    roles = realm_roles()
    for name in ("wf_hr_04", "wf_hr_04_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == "wf_hr_04"
        assert golden.config["synthetic"] is True
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                assert "hr.approver" in roles[golden.config["users"][appr["as_user"]]]
    assert len(load_golden(GOLDEN / "wf_hr_04_broken.jsonl").cases) == 1
    kinds = {c["kind"] for c in load_golden(GOLDEN / "wf_hr_04.jsonl").cases}
    assert {"shortlist", "bias", "rejected", "error"} <= kinds


@pytest.mark.parametrize("tenant", TENANTS)
def test_the_golden_passes_every_r8_gate_in_both_tenants(tmp_path, tenant):
    code, scores, _ = _run(tmp_path, "wf_hr_04", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["evidence_rate"] == 1.0
    assert m["unapproved_writes"] == 0 and m["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = _run(tmp_path, "wf_hr_04_broken", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── properties the golden rests on (each red when its mechanism breaks) ──────


def test_no_candidate_is_dropped_and_the_scorer_never_sees_the_group(tmp_path):
    _run(tmp_path, "wf_hr_04", "fptshop")
    pool = _case("h04_balanced_shortlist_for_hr")["mock"]["records"]["agentos-dataset"][0]
    run = _records(tmp_path)["h04_balanced_shortlist_for_hr"]["run"]
    scores = run["outputs"]["s03b_evaluator"]["scores"]
    assert [r["ma_ho_so"] for r in scores["records"]] == [r["ma_ho_so"] for r in pool["rows"]]
    assert GROUP not in scores["columns"] and "nam_sinh" not in scores["columns"]
    assert not {"decision", "rejected", "shortlisted"} & set(scores["columns"])
    zero = next(r for r in scores["records"] if r["ma_ho_so"] == "HS-MOCK-34")
    assert zero["criteria_met_count"] == 0  # met nothing — still listed for HR
    report = run["outputs"]["s04_report"]["report"]
    assert len(report["frame"]) == len(pool["rows"])  # the shortlist lists everyone
    assert GROUP not in report["columns"]


def test_a_disparity_withholds_the_file_degrades_and_still_asks_hr(tmp_path):
    _run(tmp_path, "wf_hr_04", "long_chau")
    run = _records(tmp_path)["h04_disparity_flagged_degrades_to_hr"]["run"]
    [flag] = run["outputs"]["s03e_disparity"]["adverse_impact"]["records"]
    assert flag[GROUP] == "nhom_b" and flag["impact_ratio"] < 0.8
    assert flag["check_id"] == "duoi_nguong_4_5"
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status["s04_report"] == "skipped"
    assert [a["step_id"] for a in run["approvals"]] == ["s05_approval"]
    assert run["status"] == "degraded" and "4/5" in run["error"]


def test_without_the_report_guard_the_disparity_case_goes_red(tmp_path):
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s04_report")
    step.pop("guard")
    code, scores, _ = _run(tmp_path, "wf_hr_04", "fptshop", pack)
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} == {
        "h04_disparity_flagged_degrades_to_hr", "h04_small_groups_are_not_enough_sample"}


# ── the lint case: a sensitive attribute in the criteria is refused ──────────


@pytest.mark.parametrize("where, value", [
    ("criteria", {"id": "gioi_tinh_nu", "reason": "Ưu tiên nữ",
                  "conditions": [{"column": "gioi_tinh", "op": "==", "value": "nữ"}]}),
    ("criteria", {"id": "duoi_30", "reason": "Dưới 30 tuổi",
                  "conditions": [{"column": "nam_sinh", "op": ">=", "value": 1996}]}),
    ("evidence_columns", "que_quan"),
])
def test_a_sensitive_attribute_in_the_scorer_is_refused_by_lint(where, value):
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    pack = copy.deepcopy(_pack())
    scorer = next(s for s in pack["workflows"][0]["definition"]["steps"]
                  if s["id"] == "s03b_evaluator")
    scorer["params"][where].append(value)
    found = [f for f in lint_pack(pack, build_context()) if f.check == "sensitive_attribute"]
    assert found, (where, value)
    assert lint_pack(_pack(), build_context()) == []
