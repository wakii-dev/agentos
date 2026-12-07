"""#2149 — an approval's ``on_reject_steps``: the steps that run when a person rejects it.

Offline (no PG, no Temporal server): the pure rule (``runtime/reject_steps``), the Temporal
frontier hook (``workflow_frontier`` with a stubbed ``workflow.patched``), the in-process
``DAGScheduler`` and the W1-02 pack on the offline golden engine. Each test is red when the
engine / pack change is reverted.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime import reject_steps as rs
from services.runtime import workflow_frontier as wf_frontier
from services.runtime.dag_scheduler import DAGScheduler, NodeStatus
from services.runtime.dsl import ValidationError, parse_workflow
from services.runtime.executor_governance import _ApprovalRejected


def _steps(**over):
    """a → appr → {r1 → r2 (reject steps), n1 → n2 (normal)}"""
    steps = [
        {"id": "a", "type": "action"},
        {"id": "appr", "type": "approval", "depends_on": ["a"],
         "on_reject_steps": ["r1", "r2"]},
        {"id": "r1", "type": "action", "depends_on": ["appr"]},
        {"id": "r2", "type": "action", "depends_on": ["r1"]},
        {"id": "n1", "type": "action", "depends_on": ["appr"]},
        {"id": "n2", "type": "action", "depends_on": ["n1"]},
    ]
    for step in steps:
        step.update(over.get(step["id"], {}))
    return steps


# ── the pure rule ────────────────────────────────────────────────────────────

def test_a_well_formed_declaration_has_no_problem():
    assert rs.validate_reject_steps(_steps()) == []


@pytest.mark.parametrize("mutate, needle", [
    ({"appr": {"on_reject_steps": ["r1", "ghost"]}}, "unknown step 'ghost'"),
    ({"a": {"on_reject_steps": ["r1"]}}, "only valid on an approval"),
    ({"r1": {"depends_on": ["a"]}}, "does not depend on it"),
    ({"appr": {"on_reject_steps": ["r1", "r1"]}}, "each step once"),
    ({"r2": {"depends_on": ["r1", "n1"]}}, "neither"),
    ({"n1": {"depends_on": ["r2"]}}, "reject-only step"),
])
def test_a_bad_declaration_is_refused_by_name(mutate, needle):
    problems = rs.validate_reject_steps(_steps(**mutate))
    assert problems and any(needle in p for p in problems), problems


def test_the_dsl_and_the_publish_gate_refuse_a_bad_declaration():
    from services.runtime.tools.mcp_gate import McpGateError, assert_mcp_gate

    bad = _steps(appr={"on_reject_steps": ["ghost"]})
    with pytest.raises(ValidationError, match="ghost"):
        parse_workflow({"id": "w", "name": "w", "steps": copy.deepcopy(bad)})
    with pytest.raises(McpGateError, match="ghost"):
        assert_mcp_gate({"steps": bad})
    parse_workflow({"id": "w", "name": "w", "steps": _steps()})  # the good one parses


DECISION = {"status": "rejected", "decided_by": "ngannn10", "comment": "[x] y",
            "reason_category": "x", "reason_note": "thiếu chứng từ rất nhiều"}


def test_the_decision_lands_on_the_blackboard_only_for_a_declaring_approval():
    asked: list[str] = []

    def patched(pid: str) -> bool:
        asked.append(pid)
        return True

    declared = rs.decision_vars(_steps()[1], DECISION, patched)
    assert declared["status"] == "rejected" and declared["decided_by"] == "ngannn10"
    assert declared["reason_note"] == "thiếu chứng từ rất nhiều"
    assert asked == [rs.REJECT_STEPS_PATCH]
    asked.clear()
    # an approval without the field: exactly today's record, and no replay marker is asked
    assert rs.decision_vars({"id": "x", "type": "approval"}, DECISION, patched) == {
        "status": "rejected"}
    assert asked == []
    # a run started before the patch keeps the old record
    assert rs.decision_vars(_steps()[1], DECISION, lambda _p: False) == {"status": "rejected"}


# ── the Temporal frontier ────────────────────────────────────────────────────

class _Fake(wf_frontier.FrontierSchedulerMixin):
    """The frontier with a recording ``_execute_step``; the approval answers ``ctl``."""

    def __init__(self, ctl: str):
        self.ran: list[str] = []
        self.ctl = ctl

    async def _execute_step(self, step, vars_, outputs, **_kw):
        self.ran.append(step["id"])
        vars_[step["id"]] = outputs[step["id"]] = {"ran": True}
        return self.ctl if step["type"] == "approval" else "continue"


def _frontier(steps, ctl, patched=True, monkeypatch=None):
    monkeypatch.setattr(wf_frontier, "workflow", SimpleNamespace(patched=lambda _p: patched))
    fake, vars_, outputs = _Fake(ctl), {}, {}
    out = asyncio.run(fake._run_frontier(
        steps, vars_, outputs, run_id="r", inputs={}, guard=None, fail_loud_refs=False,
        route_fetch=False, fetch_task_queue="q"))
    return out, fake.ran, vars_


def test_frontier_reject_runs_the_reject_steps_and_skips_every_other_step(monkeypatch):
    out, ran, vars_ = _frontier(_steps(), "break", monkeypatch=monkeypatch)
    assert out == "done" and ran == ["a", "appr", "r1", "r2"]
    for sid in ("n1", "n2"):
        assert vars_[sid][rs.SKIP_KEY] == "appr" and "rejected" in vars_[sid]["reason"]
        assert "skipped" not in vars_[sid]  # a rejected run must not turn `degraded`


def test_frontier_approve_skips_the_reject_steps(monkeypatch):
    out, ran, vars_ = _frontier(_steps(), "continue", monkeypatch=monkeypatch)
    assert out == "done" and ran == ["a", "appr", "n1", "n2"]
    assert vars_["r1"][rs.SKIP_KEY] == "appr" and vars_["r2"][rs.SKIP_KEY] == "appr"


def test_frontier_approval_without_the_field_still_breaks(monkeypatch):
    steps = [{k: v for k, v in s.items() if k != "on_reject_steps"} for s in _steps()]
    out, ran, _ = _frontier(steps, "break", monkeypatch=monkeypatch)
    assert out == "break" and ran == ["a", "appr"]


def test_frontier_before_the_patch_still_breaks(monkeypatch):
    out, ran, _ = _frontier(_steps(), "break", patched=False, monkeypatch=monkeypatch)
    assert out == "break" and ran == ["a", "appr"]


def test_the_workflow_call_sites_are_net_zero_and_gated():
    import inspect

    from services.runtime import workflow

    src = inspect.getsource(workflow.RunWorkflow._execute_step)
    assert "decision_vars(step, decision, workflow.patched)" in src
    assert "settle_frontier(" in inspect.getsource(wf_frontier.FrontierSchedulerMixin)


# ── the in-process dev scheduler ─────────────────────────────────────────────

def _dag(rejected: bool | None, steps=None):
    ran: list[str] = []

    async def execute(step):
        ran.append(step.id)
        if step.id == "appr":
            return {"status": "rejected", "comment": "no"} if rejected else {"status": "approved"}
        return {"ok": True}

    wf = parse_workflow({"id": "w", "name": "w", "steps": steps or _steps()})
    sched = DAGScheduler(wf, execute)
    return sched, ran


def test_dag_reject_runs_the_reject_steps_then_ends_rejected():
    sched, ran = _dag(True)
    with pytest.raises(_ApprovalRejected) as rej:
        asyncio.run(sched.run())
    assert rej.value.step_id == "appr" and rej.value.reason == "no"
    assert ran == ["a", "appr", "r1", "r2"]
    assert sched.nodes["n1"].status == NodeStatus.SKIPPED and sched.nodes["n2"].error


def test_dag_approve_skips_the_reject_steps_and_succeeds():
    sched, ran = _dag(False)
    assert asyncio.run(sched.run()) == "succeeded"
    assert ran == ["a", "appr", "n1", "n2"]
    assert sched.nodes["r1"].status == NodeStatus.SKIPPED


def test_dag_a_failing_reject_step_fails_the_run_not_rejected():
    ran: list[str] = []

    async def execute(step):
        ran.append(step.id)
        if step.id == "appr":
            return {"status": "rejected"}
        if step.id == "r1":
            raise RuntimeError("jira down")
        return {}

    sched = DAGScheduler(parse_workflow({"id": "w", "name": "w", "steps": _steps()}), execute)
    # not "rejected" (no raise) and not "succeeded": Executor._run_dag records it failed
    assert asyncio.run(sched.run()) == "partial_failure" and "n1" not in ran


# ── the W1-02 pack on the offline golden engine ──────────────────────────────

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden" / "wf_ams_w1_02.jsonl"
REJECT_IDS = ["s05r_rejecter", "s05r_jira_update_issue"]
#: #2259 (spec ams-w1-02-single-card R-6 / D-3): a rejection first reads the ticket again so its
#: comment stands as the Monitor the ticket has NOW; those steps run before the reject steps.
REREAD_IDS = ["s05rx_jira_get_issue", "s05ry_monitor_email", "s05rz_actor"]


def _w1_02_steps():
    from services.tests import test_s1_w1_pack as base

    wf = next(w for w in base._pack()["workflows"] if w["id"] == "wf_ams_w1_02")
    return wf["definition"]["steps"]


def test_the_pack_declares_the_reject_steps_and_they_are_well_formed():
    steps = _w1_02_steps()
    appr = next(s for s in steps if s["id"] == "s05_approval")
    assert appr["on_reject_steps"] == REREAD_IDS + REJECT_IDS  # #2259: re-read chain first
    assert rs.validate_reject_steps(steps) == []
    for sid in REREAD_IDS + REJECT_IDS:
        step = next(s for s in steps if s["id"] == sid)
        assert "s05_approval.status == 'rejected'" in step["guard"]
    for sid in REJECT_IDS[1:]:  # the writes stand as the monitor, like the approve-path writes
        assert next(s for s in steps if s["id"] == sid)["for_each"]["actor_from"] == (
            "${item.monitor_email}")


def _mapped_case(tmp_path, decided_by: str, monkeypatch) -> tuple[dict, dict]:
    """The committed reject case, decided by ``decided_by`` (a realm user is added for it)."""
    from services.tests import _golden_fake_engine as eng
    from services.tests import test_s1_w1_pack as base

    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    header["golden_config"]["users"]["approver"] = decided_by
    case = next(json.loads(x) for x in lines[1:]
                if json.loads(x)["id"].startswith("rejected_writes_no_comment"))
    case["expect"] = {"decisions": {"run.outcome": "rejected"}, "evidence": [
        {"conclusion": "run.outcome", "tools": ["jira.jira_get_issue"]}]}
    golden = tmp_path / "g.jsonl"
    golden.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (header, case)) + "\n")
    real = eng.realm_roles
    monkeypatch.setattr(eng, "realm_roles", lambda: {**real(), decided_by: {"ams.approver"}})
    defs = eng.compile_workflows(base._pack(), base.TENANT)
    _, _, engine = eng.run_golden(golden, tmp_path / "out", defs, tenant=base.TENANT,
                                  model=base._model)
    run = next(iter(engine.runs.values()))
    return run, run["outputs"]["s05r_rejecter"]["rows_derived"]["records"][0]


@pytest.mark.parametrize("who", ["ngannn10", "NgaNNN10"])
def test_the_rejecter_maps_to_a_jira_user_through_the_monitor_table(tmp_path, monkeypatch, who):
    run, row = _mapped_case(tmp_path, who, monkeypatch)
    assert row["rejecter_username"] == "106123"  # label '106123 - ngannn10', case-insensitive
    assert row["fields"] == {"assignee": {"name": "106123"},
                             "customfield_11114": {"name": "106123"}}
    assert run["outcome"] == "rejected" and run["status"] == "succeeded"
    # only the update is written (as the monitor); B 2026-11-20: a rejection never comments
    assert run["outputs"]["s05r_jira_update_issue"]["succeeded"] == 1
    assert "s05r_jira_add_comment" not in run["outputs"]


def test_an_unmapped_rejecter_changes_no_field_and_writes_nothing(tmp_path, monkeypatch):
    run, row = _mapped_case(tmp_path, "ams.approver", monkeypatch)
    assert row["rejecter_username"] == "" and row["fields"] == {}
    assert run["outputs"]["s05r_jira_update_issue"]["skipped"] == 1
    assert "s06b_jira_add_comment" not in run["outputs"]  # the ordinary comment never ran


# ── B 2026-11-20 (#2361 follow-up): AMS rejecting a W1-02 card never comments on the ticket ──

def test_no_w1_02_reject_path_comments_on_the_ticket():
    """Red when a reject-path comment step (or the old comment text) is put back."""
    steps = _w1_02_steps()
    by_id = {s["id"]: s for s in steps}
    listed = [sid for s in steps for sid in (s.get("on_reject_steps") or [])]
    assert listed, "W1-02 declares no reject steps"
    for sid in listed:
        if not sid.startswith("s05r"):
            continue
        step = by_id[sid]
        tool = (step.get("skill_ref") or {}).get("skill_id", "")
        assert not tool.endswith("jira_add_comment"), sid
        assert "đã từ chối xử lý" not in json.dumps(step, ensure_ascii=False), sid
