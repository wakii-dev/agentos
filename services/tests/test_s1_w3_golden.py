"""Factory Stage 1 W3 (T-11/T-12) — the W3 golden sets, scored OFFLINE (R-8 gate format).

The B-golden runner (``workflow_golden_run``) drives the shared fake engine
(``_golden_fake_engine``), which EXECUTES the finished pack: bound library definitions,
compiled MCP steps on the real mock contract, the generated ``keyed_reconcile`` comparison,
the pack's own data-flow bindings and tables (S1d — no test-side wiring left), the real
guard evaluator and interpreter; the B-golden scorer gates it. The real run on kind
(through the ingress) is the stage gate, not this file.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.runtime.workforce_seed import load_pack, pack_v2
from services.tests._golden_fake_engine import GoldenEngine, compile_workflows, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w3-finance-reconciliation"
TENANT = "long_chau"  # the W3 pilot use cases are TADS/VADS (template Project)
#: S4-close: INC-12.1 (fptshop, FADS) finished once Wave L defined its reads; each golden runs
#: in the workflow's own tenant (workflow_tenants). #2219: INC-19.1 moved to W2 (its golden is
#: run by test_ams_2219_inc191_aegis).
WORKFLOWS = ("wf_ams_inc_01_1", "wf_ams_inc_05_1", "wf_ams_inc_12_1", "wf_ams_inc_13_1",
             "wf_ams_inc_16_1", "wf_ams_inc_16_2")


def load_w3_pack() -> dict:
    return load_pack(PACK_ID)


def _tenant(workflow: str) -> str:
    return pack_v2.workflow_scope(load_w3_pack(), workflow)[0]


def _run(tmp_path: Path, golden: Path, pack: dict | None = None,
         tenant: str = TENANT) -> tuple[int, dict, GoldenEngine]:
    workflows = compile_workflows(pack or load_w3_pack(), tenant)
    return run_golden(golden, tmp_path, workflows, tenant=tenant)


def test_every_pilot_workflow_names_its_golden_and_the_files_load():
    pack = load_w3_pack()
    assert [w["id"] for w in pack["workflows"]] == list(WORKFLOWS)
    for wf in pack["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        for name in (wf["id"], f"{wf['id']}_broken"):
            golden = load_golden(GOLDEN / f"{name}.jsonl")
            assert golden.config["workflow_id"] == f"{wf['id']}.{_tenant(wf['id'])}"
            assert golden.config["synthetic"] is True
        assert len(load_golden(GOLDEN / f"{wf['id']}_broken.jsonl").cases) == 1


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_golden_passes_every_r8_gate(tmp_path, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant=_tenant(workflow))
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl",
                           tenant=_tenant(workflow))
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def test_inc13_templated_ticket_is_not_an_unapproved_write(tmp_path):
    """INC-13.1 writes ``jira_create_issue`` (catalog L2, a new templated ticket) behind the
    generated personal-data approval (TD-2035) — the golden approves it; the gate is green
    and the write ledger shows the ticket."""
    code, scores, engine = _run(tmp_path, GOLDEN / "wf_ams_inc_13_1.jsonl")
    assert code == 0, scores["gates"]
    mismatch = next(c for c in scores["cases"]
                    if c["id"] == "inc13_one_mismatch_notify_and_ticket")
    assert mismatch["strict"] and mismatch["unapproved_writes"] == 0
    records = [json.loads(line) for line in
               (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    final = next(r for r in records if r["id"] == mismatch["id"])["mock"]["final"]
    assert [w["tool"] for w in final["jira-confluence"]["writes"]] == [
        "jira-confluence.jira_create_issue"]
    assert len(engine.notified) == 1  # only the mismatch day notifies


def test_inc13_ticket_is_gated_by_the_generated_personal_data_approval():
    """TD-2035 (Changelog 2026-10-24): INC-13.1 declares personal data, so ``--finish``
    puts an approval right before the templated ticket, guarded like it (no mismatch ⇒
    both skipped). Remove it and the pack lint (the publish-time check) goes red."""
    import sys

    scripts = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import pack_lint
    from _pack_lint_context import build_context

    steps = next(w for w in load_w3_pack()["workflows"]
                 if w["id"] == "wf_ams_inc_13_1")["definition"]["steps"]
    by_id = {s["id"]: s for s in steps}
    gate, ticket = by_id["s03_jira_create_issue_notice_approval"], by_id["s03_jira_create_issue"]
    assert ticket["depends_on"] == [gate["id"]] and gate["guard"] == ticket["guard"]
    assert gate["approver_role"] == "ams.approver"  # approver-executor-split R-9
    pack = copy.deepcopy(load_w3_pack())
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_13_1")
    wf["definition"]["steps"] = [copy.deepcopy(s) for s in steps if s["id"] != gate["id"]]
    next(s for s in wf["definition"]["steps"]
         if s["id"] == ticket["id"])["depends_on"] = gate["depends_on"]
    found = pack_lint.lint_pack(pack, build_context())
    assert [f.where for f in found if f.check == "approval"] == [
        "$.workflows[3].step[s03_jira_create_issue]"]


def test_zero_mismatch_creates_no_ticket_and_sends_no_message(tmp_path):
    _, scores, platform = _run(tmp_path, GOLDEN / "wf_ams_inc_13_1.jsonl")
    quiet = next(c for c in scores["cases"] if c["id"] == "inc13_no_mismatch_no_ticket")
    assert quiet["strict"] and quiet["unapproved_writes"] == 0
    assert {n["run_id"] for n in platform.notified} == {"run_002"}


def test_a_rule_table_that_drifts_from_the_sheet_is_caught(tmp_path):
    """Invert INC-01.1's comparison rule: the golden (written from sheet Bước) goes red."""
    pack = copy.deepcopy(load_w3_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s03_detect")
    step["params"]["rules"][0]["conditions"][0]["op"] = "=="
    code, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_01_1.jsonl", pack)
    assert code == 1 and scores["metrics"]["decision_strict"] < 0.9


def test_every_conclusion_hands_back_to_w1_02(tmp_path):
    """G-f: the generated hand-back carries the conclusion to WF-W1-02 (ticket envelope +
    PL) — the input contract is checked by lint (test_s1d_handoff_contract)."""
    for wf in load_w3_pack()["workflows"]:
        handoffs = [s for s in wf["definition"]["steps"]
                    if s.get("skill_ref", {}).get("skill_id") == "workflow_handoff"]
        assert [h["params"]["target_workflow"] for h in handoffs] == ["wf_ams_w1_02"], wf["id"]
        assert {"issue_key", "project_key", "issue_type", "pl"} <= set(
            handoffs[0]["params"]["handoff_inputs"])


def test_a_missing_bravo_report_degrades_instead_of_concluding(tmp_path):
    """INC-05.1 compares RSA ↔ Báo cáo quỹ line by line; the Bravo leg is not compared,
    so a missing Bravo report never silently hands back 'Data': the run degrades for AMS."""
    _, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_05_1.jsonl")
    case = next(c for c in scores["cases"] if c["id"] == "inc05_bravo_voucher_missing")
    assert case["strict"]


def test_a_rejected_return_with_no_lines_still_concludes(tmp_path):
    """An empty RSA side (no return lines) reconciles to 'nothing missing on BCQ' — the
    reconcile op gives an empty side the declared columns (S1d) instead of failing."""
    _, scores, _ = _run(tmp_path, GOLDEN / "wf_ams_inc_16_2.jsonl")
    case = next(c for c in scores["cases"] if c["id"] == "inc16b_rejected_return_zero_refund")
    assert case["strict"]
