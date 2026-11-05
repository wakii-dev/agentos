"""Pack ``ams-log-trace`` — the workflow golden, scored OFFLINE (spec ams-log-trace-worker
T-3 / R-12; R-8 gate format).

The shared fake engine (``_golden_fake_engine``) EXECUTES the finished pack: published library
definitions, the compiled MCP steps on the real ``ict-log-read`` mock contract, the pack's own
tables and the real interpreter. Pinned (red when the property is broken):
  * both golden files load, name this pack/workflow, are synthetic and only search phrases
    the mock answers (a phrase the fixture does not know would silently read "no hits");
  * every conclusion the pack can produce is a case, and the shipped ``shadow`` mode is pinned
    on every case (no approval, zero Jira write);
  * the golden passes every R-8 gate (decision 1.0, evidence 1.0, 0 unapproved write, 0 PII);
    the deliberately broken file exits non-zero;
  * evidence ``no_tools`` (a stop before any tool) is backed only by a run with NO call.
The real run on EKS (through the ingress) is the pre-MR gate, not this file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import GoldenError, load_golden
from services.runtime.ai.eval.workflow_golden_score import score_case
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-read.json"
PACK_FILE = "ams-log-trace.json"
WF, TENANT = "wf_ams_log_trace", "fptshop"
ANCHOR = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
CONCLUSION = "outputs.s06_conclusion.decisions.0.check_id"
#: every conclusion s06 can produce in v1 (claim_contradicted needs expected_events — a
#: table input the run form does not take yet, and no_log_coverage a tenant without a
#: registry row: both are pinned by the rule tests in test_ams_log_trace_pack.py)
CONCLUSIONS = {"action_found", "no_action_in_log", "log_expired", "missing_anchor"}


def _cases(name: str) -> list[dict]:
    return load_golden(GOLDEN / f"{name}.jsonl").cases


def _mock_phrases() -> set[str]:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    per_tool = [set(t["fixture_overrides"]) for t in fx["tools"]]
    return set.intersection(*per_tool)


def test_the_pack_names_the_golden_and_both_files_load():
    wf = next(w for w in load_pack_file(PACK_FILE)["workflows"] if w["id"] == WF)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["workflow_id"] == WF
        assert golden.config["pack_id"] == "ams-log-trace"
        assert golden.config["synthetic"] is True
        assert golden.thresholds["decision_strict_min"] == 1.0
        assert set(golden.config["mock_servers"]) == {"ict-log-read", "jira-write"}
    assert len(_cases(WF)) >= 6 and len(_cases(f"{WF}_broken")) == 1


@pytest.mark.parametrize("name", [WF, f"{WF}_broken"])
def test_cases_search_only_phrases_the_mock_answers(name):
    known = _mock_phrases()
    for case in _cases(name):
        inputs = case["trigger"]["inputs"]
        phrase = inputs.get("order_code") or inputs.get("payment_trans_code") or ""
        if ANCHOR.match(phrase):
            assert phrase in known, (case["id"], phrase)


def test_every_conclusion_and_shadow_on_every_case():
    cases = _cases(WF)
    assert {c["expect"]["decisions"][CONCLUSION] for c in cases} == CONCLUSIONS
    kinds = {c["kind"] for c in cases}
    assert {"error_and_unknown", "log_expired", "missing_anchor", "no_action_in_log"} <= kinds
    for case in cases:
        d = case["expect"]["decisions"]
        assert d["calls.jira-write.jira_add_comment"] == 0 and d["writes"] == 0, case["id"]
        assert d["steps.s08b_jira_add_comment.status"] == "skipped", case["id"]
    flagged = next(c for c in cases if c["kind"] == "error_and_unknown")["expect"]["decisions"]
    assert flagged["outputs.s06_conclusion.decisions.0.errors"] == 1
    assert flagged["outputs.s06_conclusion.decisions.0.unidentified"] == 1


def _run(tmp_path: Path, name: str) -> tuple[int, dict]:
    workflows = compile_workflows(load_pack_file(PACK_FILE), TENANT)
    code, scores, _ = run_golden(GOLDEN / f"{name}.jsonl", tmp_path, workflows, tenant=TENANT)
    return code, scores


def test_the_golden_passes_every_r8_gate(tmp_path):
    code, scores = _run(tmp_path, WF)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores = _run(tmp_path, f"{WF}_broken")
    assert code == 1
    assert scores["metrics"]["decision_strict"] == 0.0


def _record(calls: dict[str, int]) -> dict:
    return {"run": {"status": "succeeded", "outputs": {"s": {"x": 1}}},
            "mock": {"final": {"m": {"calls": calls}}}}


def test_no_tools_evidence_is_backed_only_by_a_run_without_calls():
    case = {"id": "c", "kind": "k", "expect": {"decisions": {"outputs.s.x": 1},
                                               "evidence": [{"conclusion": "outputs.s",
                                                             "no_tools": True}]}}
    assert score_case(case, _record({}))["evidence_ok"] == 1
    assert score_case(case, _record({"ict-log-read.searchRsaOrderLogs": 1}))["evidence_ok"] == 0


@pytest.mark.parametrize("item", [
    {"conclusion": "outputs.s"},
    {"conclusion": "outputs.s", "no_tools": False},
    {"conclusion": "outputs.s", "tools": ["a.b"], "no_tools": True},
])
def test_an_evidence_item_needs_tools_or_no_tools_never_both(tmp_path, item):
    head = {"golden_config": {"workflow_id": "w", "users": {"r": "u"},
                              "mock_servers": {"a": "http://a"}}}
    case = {"id": "c", "kind": "k", "as_user": "r", "trigger": {"type": "run", "inputs": {}},
            "expect": {"decisions": {"run.status": "x"}, "evidence": [item]}}
    path = tmp_path / "g.jsonl"
    path.write_text(json.dumps(head) + "\n" + json.dumps(case) + "\n", encoding="utf-8")
    with pytest.raises(GoldenError, match="evidence items"):
        load_golden(path)
