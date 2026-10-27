"""Factory T-4 — golden file format, deterministic scoring, R-8 gates, report + compare.

The exit gate of the slice: the shipped ``wf_leave_request`` golden PASSES against a
platform that behaves like the pack (fake ingress), and the deliberately broken golden
makes ``workflow_golden_score`` exit ≠ 0 against the SAME behaviour.
"""
from __future__ import annotations

import asyncio
import json
import random
from datetime import date
from pathlib import Path

import pytest

from services.runtime.ai.eval import workflow_golden_report as report
from services.runtime.ai.eval import workflow_golden_run as run
from services.runtime.ai.eval import workflow_golden_score as sc
from services.runtime.ai.eval.workflow_golden_data import (
    DEFAULT_THRESHOLDS, GoldenError, load_golden, matches, merge_thresholds, pii_hits,
    resolve_inputs, resolve_path, resolve_view,
)
from services.tests.test_workflow_golden_fakes import FakeMocks, FakePlatform

FIXTURES = Path(__file__).parent / "fixtures" / "workflow_golden"
GOLDEN = FIXTURES / "wf_leave_request.jsonl"
BROKEN = FIXTURES / "wf_leave_request_broken.jsonl"


def _run(golden: Path, out: Path, **platform_kw) -> Path:
    mocks = FakeMocks()
    http = FakePlatform(mocks, **platform_kw).client()
    try:
        assert run.main(["--golden", str(golden), "--out", str(out), "--poll-s", "0"],
                        mocks=mocks, http=http) == 0
    finally:
        asyncio.run(http.aclose())
    return out


def _golden_copy(tmp_path: Path, mutate) -> Path:
    rows = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines()]
    mutate(rows)
    path = tmp_path / "g.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")
    return path


# ── the exit gate ────────────────────────────────────────────────────────────


def test_shipped_golden_passes_against_pack_behaviour(tmp_path):
    out = _run(GOLDEN, tmp_path / "ok")
    assert sc.main(["--golden", str(GOLDEN), "--run", str(out)]) == 0
    scores = json.loads((out / "scores.json").read_text(encoding="utf-8"))
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["passed"] is True
    assert set(scores["by_kind"]) == {"sufficient_balance", "insufficient_balance",
                                      "zero_balance"}


def test_broken_golden_exits_non_zero(tmp_path):
    out = _run(BROKEN, tmp_path / "broken")
    assert sc.main(["--golden", str(BROKEN), "--run", str(out)]) == 1
    scores = json.loads((out / "scores.json").read_text(encoding="utf-8"))
    assert scores["metrics"]["decision_strict"] == 0.0
    failed = {f["path"] for row in scores["cases"] for f in row["failed_fields"]}
    assert {"run.status", "calls.ssc.ticket_create",
            "outputs.check_balance.balance_days"} <= failed


def test_write_before_approval_fails_the_gate_even_when_decisions_match(tmp_path):
    out = _run(GOLDEN, tmp_path / "rogue", write_before_approval=True)
    assert sc.main(["--golden", str(GOLDEN), "--run", str(out)]) == 1
    scores = json.loads((out / "scores.json").read_text(encoding="utf-8"))
    gate = next(g for g in scores["gates"] if g["metric"] == "unapproved_writes")
    assert gate["value"] == 8 and gate["pass"] is False


def test_5xx_fails_the_gate(tmp_path):
    out = _run(GOLDEN, tmp_path / "5xx", fail_5xx_on_get=1)
    assert sc.main(["--golden", str(GOLDEN), "--run", str(out)]) == 1
    scores = json.loads((out / "scores.json").read_text(encoding="utf-8"))
    assert scores["metrics"]["http_5xx"] == 1


def test_case_not_run_scores_wrong(tmp_path):
    out = _run(GOLDEN, tmp_path / "partial")
    lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
    (out / "results.jsonl").write_text("\n".join(lines[:4]) + "\n", encoding="utf-8")
    scores = sc.score(load_golden(GOLDEN), sc.load_results(out))
    assert scores["metrics"]["cases_not_run"] == 4
    assert scores["metrics"]["decision_strict"] == 0.5
    assert scores["passed"] is False


def test_missing_results_is_a_usage_error(tmp_path):
    assert sc.main(["--golden", str(GOLDEN), "--run", str(tmp_path)]) == 2


# ── determinism ──────────────────────────────────────────────────────────────


def test_score_is_deterministic_and_order_independent(tmp_path):
    out = _run(GOLDEN, tmp_path / "det")
    golden = load_golden(GOLDEN)
    first = sc.dumps(sc.score(golden, sc.load_results(out)))
    lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
    random.Random(7).shuffle(lines)
    (out / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    again = sc.dumps(sc.score(golden, sc.load_results(out)))
    assert first == again
    assert sc.main(["--golden", str(GOLDEN), "--run", str(out)]) == 0
    assert (out / "scores.json").read_text(encoding="utf-8") == first


def test_lenient_is_reported_separately_and_gates_nothing(tmp_path):
    out = _run(BROKEN, tmp_path / "len")
    scores = sc.score(load_golden(BROKEN), sc.load_results(out))
    assert 0 < scores["metrics"]["decision_lenient"] < 1
    assert "decision_lenient" not in {g["metric"] for g in scores["gates"]}


# ── golden file format (fail loud) ───────────────────────────────────────────


def test_shipped_golden_loads():
    golden = load_golden(GOLDEN)
    assert golden.config["workflow_id"] == "wf_leave_request"
    assert len(golden.cases) == 8
    assert golden.thresholds == DEFAULT_THRESHOLDS


def test_thresholds_may_only_be_raised():
    assert merge_thresholds({"decision_strict_min": 0.95})["decision_strict_min"] == 0.95
    with pytest.raises(GoldenError, match="looser"):
        merge_thresholds({"decision_strict_min": 0.5})
    with pytest.raises(GoldenError, match="looser"):
        merge_thresholds({"max_unapproved_writes": 1})
    with pytest.raises(GoldenError, match="unknown threshold"):
        merge_thresholds({"recall_min": 0.9})


@pytest.mark.parametrize("mutate,needle", [
    (lambda rows: rows.append(dict(rows[1])), "duplicate id"),
    (lambda rows: rows[1]["trigger"].update(type="ticket"), "trigger.type"),
    (lambda rows: rows[1]["expect"].update(evidence=[]), "evidence"),
    (lambda rows: rows[1].update(as_user="ceo"), "as_user"),
    (lambda rows: rows[7]["mock"]["fixtures"].update(ssc={"inside.leave_balance": "x"}),
     "not a tool of"),
    (lambda rows: rows[1]["approvals"][0].update(decision="maybe"), "decision"),
    (lambda rows: rows.insert(0, {"golden_config": {}}), "workflow_id"),
    (lambda rows: rows.append({"golden_config": rows[0]["golden_config"]}), "once"),
])
def test_bad_golden_is_refused(tmp_path, mutate, needle):
    with pytest.raises(GoldenError, match=needle):
        load_golden(_golden_copy(tmp_path, mutate))


def test_golden_files_are_pii_clean():
    for path in (GOLDEN, BROKEN):
        assert pii_hits({"text": path.read_text(encoding="utf-8")}) == 0


# ── view helpers ─────────────────────────────────────────────────────────────


def test_resolve_path_matches_dotted_keys_greedily():
    view = {"calls": {"inside.leave_balance": 1}, "outputs": {"a": {"b": 0}}}
    assert resolve_path(view, "calls.inside.leave_balance") == (True, 1)
    assert resolve_path(view, "outputs.a.b") == (True, 0)
    assert resolve_path(view, "outputs.a.c") == (False, None)


def test_a_digit_segment_indexes_a_row_like_the_run_ref():
    """spec ams-w1-02-aegis: ``outputs.s.rows.0.col`` reads row 0 of a list or of a
    serialised frame, as ``${s.rows.0.col}`` does at run time (``refs.walk_path``)."""
    frame = {"__kind__": "agentos.frame_envelope/v1", "columns": ["due"],
             "records": [{"due": "2026-10-28"}]}
    view = {"outputs": {"a": {"rows": frame}, "b": {"matched": [{"id": "161"}]}}}
    assert resolve_path(view, "outputs.a.rows.0.due") == (True, "2026-10-28")
    assert resolve_path(view, "outputs.b.matched.0.id") == (True, "161")
    assert resolve_path(view, "outputs.b.matched.1.id") == (False, None)
    assert resolve_path(view, "outputs.a.rows") == (True, frame)  # the whole frame still


def test_a_tool_never_called_counts_zero_but_other_gaps_stay_missing():
    view = {"calls": {}, "outputs": {}}
    assert resolve_view(view, "calls.ssc.ticket_create") == (True, 0)
    assert resolve_view(view, "outputs.create_ticket.ticket_id") == (False, None)


def test_matches_present_operator():
    assert matches({"$present": True}, True, "SSC-1")
    assert not matches({"$present": True}, True, None)
    assert matches({"$present": False}, False, None)
    assert not matches(7, False, None)


def test_today_template_is_resolved_by_code():
    got = resolve_inputs({"d": "${today+7}", "e": "${today-1}", "n": 3, "s": "x"},
                         "Asia/Ho_Chi_Minh", today=date(2026, 10, 24))
    assert got == {"d": "2026-10-31", "e": "2026-10-23", "n": 3, "s": "x"}


def test_pii_in_recording_is_counted():
    assert pii_hits({"run": {"outputs": {"note": "gọi 0912345678 nhé"}}}) == 1
    assert pii_hits({"trace": "e0891234567890abcdef"}) == 0  # hex id, bounded pattern


# ── report + compare ─────────────────────────────────────────────────────────


def test_report_and_compare(tmp_path, capsys):
    good = _run(GOLDEN, tmp_path / "a")
    sc.main(["--golden", str(GOLDEN), "--run", str(good)])
    bad = _run(GOLDEN, tmp_path / "b", write_before_approval=True)
    sc.main(["--golden", str(GOLDEN), "--run", str(bad)])
    assert report.main(["--run", str(bad)]) == 0
    html = (bad / "report.html").read_text(encoding="utf-8")
    assert "TRƯỢT" in html and "leave_annual_1d" in html and "prefers-color-scheme" in html
    capsys.readouterr()
    assert report.main(["--compare", str(good), str(bad)]) == 0
    printed = capsys.readouterr().out
    assert "unapproved_writes: 0 → 8 (Δ 8)" in printed
    rows = {r["metric"]: r for r in report.compare(
        json.loads((good / "scores.json").read_text(encoding="utf-8")),
        json.loads((bad / "scores.json").read_text(encoding="utf-8")))}
    assert rows["unapproved_writes"]["better"] is False
    assert rows["http_5xx"]["better"] is None  # unchanged ⇒ neither better nor worse


def test_compare_refuses_different_workflows(tmp_path):
    a = _run(GOLDEN, tmp_path / "a")
    sc.main(["--golden", str(GOLDEN), "--run", str(a)])
    b = tmp_path / "b"
    b.mkdir()
    other = json.loads((a / "scores.json").read_text(encoding="utf-8"))
    other["workflow_id"] = "wf_other"
    (b / "scores.json").write_text(json.dumps(other), encoding="utf-8")
    assert report.main(["--compare", str(a), str(b)]) == 2


def test_a_case_error_is_never_strict_even_when_decisions_match(tmp_path):
    out = _run(GOLDEN, tmp_path / "err")
    golden = load_golden(GOLDEN)
    record = sc.load_results(out)["leave_annual_1d"]
    case = next(c for c in golden.cases if c["id"] == "leave_annual_1d")
    assert sc.score_case(case, record)["strict"] is True
    flagged = sc.score_case(case, {**record, "error": "TimeoutError: still running"})
    assert flagged["strict"] is False and flagged["failed_fields"] == []


# ── E2E-3: the kind runtime's representation scores like the offline engine ─────

def _case(decisions: dict) -> dict:
    return {"id": "c1", "kind": "k", "expect": {"decisions": decisions, "evidence": []}}


def _rec(outputs: dict, steps: list | None = None, workflow_id: str = "wf_x.long_chau") -> dict:
    return {"id": "c1", "workflow_id": workflow_id, "error": None, "decided": [],
            "mock": {"before_approval": None, "final": {}},
            "run": {"status": "degraded", "outputs": outputs, "steps": steps or []}}


def test_a_canonical_target_matches_the_instance_the_tenant_run_hands_off_to():
    case = _case({"outputs.s05b_handoff.target_workflow": "wf_ams_w1_02"})
    assert sc.score_case(case, _rec({"s05b_handoff": {
        "target_workflow": "wf_ams_w1_02.long_chau"}}))["strict"]
    assert not sc.score_case(case, _rec({"s05b_handoff": {
        "target_workflow": "wf_ams_w1_02.fptshop"}}))["strict"]  # another tenant's instance
    assert not sc.score_case(case, _rec({"s05b_handoff": {
        "target_workflow": "wf_ams_w1_02.long_chau"}}, workflow_id="wf_x"))["strict"]


def test_an_unsuffixed_run_maps_canonical_targets_with_the_tenant_it_ran_in():
    """E2E-4: a per-tenant pack (W5) hands off to an HO-shared instance."""
    case = _case({"outputs.s06b_handoff.target_workflow": "wf_ams_w1_04"})
    rec = _rec({"s06b_handoff": {"target_workflow": "wf_ams_w1_04.long_chau"}},
               workflow_id="wf_ams_sr_01_1")
    assert not sc.score_case(case, rec)["strict"]  # no tenant known ⇒ no mapping
    assert sc.score_case(case, {**rec, "tenant": "long_chau"})["strict"]
    assert not sc.score_case(case, {**rec, "tenant": "fptshop"})["strict"]


def test_a_frame_decision_compares_its_column_set_not_the_column_order():
    frame = {"__kind__": "agentos.frame_envelope/v1", "columns": ["b", "a"], "records": []}
    case = _case({"outputs.s04a_detect.decisions": frame})
    ok = {**frame, "columns": ["a", "b"]}
    assert sc.score_case(case, _rec({"s04a_detect": {"decisions": ok}}))["strict"]
    missing = {**frame, "columns": ["a"]}
    assert not sc.score_case(case, _rec({"s04a_detect": {"decisions": missing}}))["strict"]
    rows = {**frame, "columns": ["a", "b"], "records": [{"a": 1, "b": 2}]}
    assert not sc.score_case(case, _rec({"s04a_detect": {"decisions": rows}}))["strict"]


def test_a_guard_skipped_step_without_a_step_row_is_a_skipped_step():
    """The durable engine records a guard-false step only in ``outputs`` (no step row)."""
    case = _case({"steps.s04b_handoff.status": "skipped"})
    assert sc.score_case(case, _rec({"s04b_handoff": {"skipped": True, "guard": "g"}}))["strict"]
    assert not sc.score_case(case, _rec({"s04b_handoff": {"target_workflow": "wf_y"}}))["strict"]
    ran = [{"step_id": "s04b_handoff", "status": "succeeded"}]
    assert not sc.score_case(case, _rec({"s04b_handoff": {"skipped": True}}, ran))["strict"]


def test_a_dispatched_handoff_step_without_a_step_row_is_a_succeeded_step():
    """E2E-4: the durable engine starts a hand-off in the workflow body (no step row)."""
    case = _case({"steps.s06b_handoff.status": "succeeded"})
    out = {"handoff": True, "run_id": "run_x", "target_workflow": "wf_ams_w1_02.long_chau"}
    assert sc.score_case(case, _rec({"s06b_handoff": out}))["strict"]
    assert not sc.score_case(case, _rec({"s06b_handoff": {**out, "run_id": ""}}))["strict"]
    assert not sc.score_case(case, _rec({"s06b_handoff": {"skipped": True}}))["strict"]


def test_a_guard_skip_marker_is_not_a_present_output():
    """E2E-4: the durable engine writes ``{"skipped": true, "guard": …}`` into outputs."""
    case = _case({"outputs.s03_create_fim_ticket": {"$present": False}})
    skip = {"skipped": True, "guard": "s01_get_approver.manager_username"}
    assert sc.score_case(case, _rec({"s03_create_fim_ticket": skip}))["strict"]
    assert not sc.score_case(case, _rec({"s03_create_fim_ticket": {"ticket_id": "T"}}))["strict"]
    present = _case({"outputs.s03_create_fim_ticket": {"$present": True}})
    assert not sc.score_case(present, _rec({"s03_create_fim_ticket": skip}))["strict"]


def test_a_failed_run_keeps_the_outputs_of_its_step_rows():
    """E2E-4: a failed durable run has no ``outputs``; its step rows still carry them."""
    case = _case({"outputs.s02_transform.rows_templated": [{"a": 1}]})
    rows = [{"step_id": "s02_transform", "status": "succeeded",
             "outputs": {"rows_templated": [{"a": 1}]}}]
    rec = _rec({}, rows)
    rec["run"]["outputs"] = None
    assert sc.score_case(case, rec)["strict"]


def test_a_system_auto_approval_is_not_a_person_s_approval():
    """E2E-4: a guard-false approval is auto-approved (decided_by ``system``) on kind."""
    case = _case({"approvals.s03_human_task": {"$present": False}})
    rec = _rec({})
    rec["run"]["approvals"] = [{"step_id": "s03_human_task", "status": "approved",
                                "decided_by": "system"}]
    assert sc.score_case(case, rec)["strict"]
    rec["run"]["approvals"][0]["decided_by"] = "finance.approver"
    assert not sc.score_case(case, rec)["strict"]


def test_a_for_each_step_is_scored_from_its_item_rows():
    """The durable engine writes ``<id>[n]`` rows for a for_each step (W1-03 on kind)."""
    case = _case({"steps.s02a_jira_add_comment.status": "succeeded"})
    ok = [{"step_id": "s02a_jira_add_comment[0]", "status": "succeeded"},
          {"step_id": "s02a_jira_add_comment[1]", "status": "succeeded"}]
    assert sc.score_case(case, _rec({}, ok))["strict"]
    bad = [ok[0], {"step_id": "s02a_jira_add_comment[1]", "status": "failed"}]
    assert not sc.score_case(case, _rec({}, bad))["strict"]
