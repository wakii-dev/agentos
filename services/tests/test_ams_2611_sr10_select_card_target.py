"""#2611: the SR-10.1 select card also takes the target, and a card that only ASKS does not
re-check its own guard after the approver filled the answer.

Engine (``approval_amendments.own_guard`` — the ONE reader of ``amend_recheck_guard``): the
in-process engine, the Temporal body and the golden fake engine each honour it; a step
without the key (or with ``true``) re-opens as before; a Temporal history that predates the
key replays unchanged (``RECHECK_PATCH``). Pack (W6 2.1.0): ``s01_select_systems`` lists the
four target inputs as editable and opts out; the amended target reaches the hand-off and the
child asks with it. Red when reverted: each test below (how: see the report).
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.runtime import approval_amendments as am
from services.tests._golden_fake_engine import PACKS
from services.tests.test_s3_w6_golden import GRANT, REASON, _card_of, _chat_run

PACK_FILE = "ams-w6-access-config-admin.json"
S10, S01 = "wf_ams_sr_10_1", "s01_select_systems"
#: the CI ticket TADS-67917, as the dispatcher receives it: a link naming no project / group
REQUEST = {"access_request": "Xin cấp quyền Jira cho thành viên đã đăng nhập (dữ liệu mẫu)",
           "issue_key": "TADS-67917", "issue_type": "Support Request", "project_key": "TADS",
           "request_reason": "Theo ticket TADS-67917: xin quyền (dữ liệu mẫu)",
           "username": "90001", "requested_systems": "jira"}
NO_TARGET_REASON = ("Yêu cầu chưa nêu project hoặc group Jira cần cấp (link đã gửi không chỉ ra "
                    "project) — nhờ anh/chị bổ sung project/group cần quyền.")


# ── the helper ─────────────────────────────────────────────────────────────────

def test_own_guard_is_none_only_for_an_explicit_false():
    step = {"guard": "a and b", am.EDITABLE_KEY: ["a"]}
    assert am.own_guard(step) == "a and b"
    assert am.own_guard({**step, am.RECHECK_KEY: True}) == "a and b"
    assert am.own_guard({**step, am.RECHECK_KEY: False}) is None
    assert am.own_guard({**step, am.RECHECK_KEY: "false"}) == "a and b"  # never a truthy guess
    assert am.own_guard({**step, am.RECHECK_KEY: False}, honour_opt_out=False) == "a and b"
    assert am.own_guard(SimpleNamespace(guard="g", amend_recheck_guard=False)) is None
    assert am.own_guard({am.RECHECK_KEY: False}) is None


@pytest.mark.parametrize(("extra", "found"), [
    ({am.RECHECK_KEY: False}, False), ({am.RECHECK_KEY: True}, False),
    ({am.RECHECK_KEY: "false"}, True), ({am.RECHECK_KEY: 0}, True),
    ({am.RECHECK_KEY: None}, True), ({am.RECHECK_KEY: False, am.EDITABLE_KEY: []}, True),
    ({am.RECHECK_KEY: False, "type": "transform"}, True)])
def test_pack_lint_refuses_a_bad_amend_recheck_guard(extra, found):
    import sys

    from services.tests._golden_fake_engine import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_workflow import check_guards

    step = {"id": "s1", "type": "approval", "guard": "a", am.EDITABLE_KEY: ["a"], **extra}
    out = check_guards({"steps": [step]}, None, "wf")
    assert [f.check for f in out] == (["guard"] if found else [])
    if found:
        assert am.RECHECK_KEY in out[0].message


# ── in-process engine (settle_in_process) ──────────────────────────────────────

def _definition(opt_out):
    appr = {"id": "appr", "type": "approval", "approver_role": "r", "depends_on": ["lookup"],
            "guard": "group and not lookup.member", am.EDITABLE_KEY: ["group"]}
    if opt_out is not None:
        appr[am.RECHECK_KEY] = opt_out
    return {"id": "w", "name": "w", "version": "1.0.0", "steps": [
        {"id": "lookup", "type": "transform", "activity": "x", "depends_on": [],
         "inputs": {"group": "${group}"}}, appr]}


class _Ran:
    def __init__(self):
        self.ran, self.waited, self.reopened = [], 0, 0


def _in_process(monkeypatch, opt_out):
    from services.runtime import approval_card_enrich, bus as bus_mod, executor_governance
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import RunStatus, _resolve_value
    from services.runtime.specs.guard import eval_guard_tristate

    seen = _Ran()
    definition = _definition(opt_out)
    wf = WorkflowDefinition.model_validate(definition)
    step = next(s for s in wf.steps if s.id == "appr")

    class Exec:
        store = SimpleNamespace(set_run_status=lambda *a, **k: None)

        async def _run_step(self, _wf, dep, ctx):
            seen.ran.append(dep.id)
            ctx.vars[dep.id] = {"member": ctx.vars["group"] == "bo-member"}

        def _guard_verdict(self, expr, vars_):
            return eval_guard_tristate(expr, vars_)

        def _resolve_value(self, value, vars_):
            return _resolve_value(value, vars_)

    async def enrich(_executor, _wf, _step, _ctx, payload):
        return payload

    def reopen(*_a, **_k):
        seen.reopened += 1
        return False, "appr~2", None

    async def wait(_topic):
        seen.waited += 1
        return {"status": "rejected"}

    monkeypatch.setattr(am, "rows_for", lambda *a, **k: [{"input": "group", "new": "bo-member"}])
    monkeypatch.setattr(approval_card_enrich, "enrich_card_for", enrich)
    monkeypatch.setattr(executor_governance, "evaluate_and_maybe_auto_approve", reopen)
    monkeypatch.setattr(bus_mod.bus, "wait", wait)
    ctx = SimpleNamespace(vars={"group": "bo-new"}, inputs={"group": "bo-new"}, run_id="r")
    out = asyncio.run(am.settle_in_process(Exec(), wf, step, ctx, "appr~1",
                                           {"status": "approved"}, RunStatus))
    return seen, ctx, out


def test_in_process_a_card_that_opts_out_does_not_recheck_its_own_guard(monkeypatch):
    seen, ctx, (appr_id, decision) = _in_process(monkeypatch, False)
    assert seen.ran == ["lookup"]                 # the readers of the answer still run again
    assert ctx.vars["group"] == "bo-member" and ctx.vars["lookup"] == {"member": True}
    assert (seen.reopened, seen.waited) == (0, 0)  # …but the card does not come back
    assert (appr_id, decision["status"]) == ("appr~1", "approved")


@pytest.mark.parametrize("opt_out", [None, True])
def test_in_process_without_the_opt_out_the_guard_reopens_the_card_as_before(monkeypatch,
                                                                              opt_out):
    seen, _ctx, (appr_id, decision) = _in_process(monkeypatch, opt_out)
    assert seen.ran == ["lookup"] and (seen.reopened, seen.waited) == (1, 1)
    assert (appr_id, decision["status"]) == ("appr~2", "rejected")


# ── Temporal body (RunWorkflow._settle_amendments) ─────────────────────────────

def _temporal(monkeypatch, opt_out, *, history_has_patch=True):
    from services.runtime import workflow as wf_mod

    seen = _Ran()
    asked: list[str] = []

    def patched(patch_id):
        asked.append(patch_id)
        return history_has_patch or patch_id != am.RECHECK_PATCH

    async def execute_activity(name, *, args=None, **_kw):
        if name == "record_governed_approval_step":  # the re-opened card
            seen.reopened += 1
        return {"approval_id": "appr~2"}

    class Self:
        _amendments = {"appr~1": {"group": "bo-member"}}
        _approval_payload: dict = {}
        _def_steps = _definition(opt_out)["steps"]

        async def _execute_step(self, dep, vars_, outputs, **_kw):
            seen.ran.append(dep["id"])
            vars_[dep["id"]] = {"member": vars_["group"] == "bo-member"}

        async def _await_terminal(self, _appr_id):
            seen.waited += 1
            return "rejected"

    monkeypatch.setattr(wf_mod.workflow, "patched", patched)
    monkeypatch.setattr(wf_mod.workflow, "execute_activity", execute_activity)
    step = _definition(opt_out)["steps"][1]
    vars_ = {"group": "bo-new"}
    out = asyncio.run(wf_mod.RunWorkflow._settle_amendments(
        Self(), step, "appr~1", {"status": "approved"}, vars_, {}, role="r", summary="s",
        inputs={"group": "bo-new"}, run_id="r"))
    return seen, asked, out


def test_temporal_a_card_that_opts_out_does_not_recheck_its_own_guard(monkeypatch):
    seen, asked, (appr_id, decision, control) = _temporal(monkeypatch, False)
    assert seen.ran == ["lookup"] and (seen.reopened, seen.waited) == (0, 0)
    assert (appr_id, decision["status"], control) == ("appr~1", "approved", None)
    assert am.RECHECK_PATCH in asked


@pytest.mark.parametrize("opt_out", [None, True])
def test_temporal_without_the_opt_out_the_guard_reopens_the_card_as_before(monkeypatch, opt_out):
    seen, asked, (appr_id, decision, _control) = _temporal(monkeypatch, opt_out)
    assert seen.ran == ["lookup"] and (seen.reopened, seen.waited) == (1, 1)
    assert (appr_id, decision["status"]) == ("appr~2", "rejected")
    assert am.RECHECK_PATCH not in asked  # history of every other approval is untouched


def test_temporal_a_history_recorded_before_the_key_replays_with_the_guard_checked(monkeypatch):
    """``workflow.patched`` False = no marker in the recorded history: the old behaviour."""
    seen, _asked, (appr_id, decision, _control) = _temporal(monkeypatch, False,
                                                            history_has_patch=False)
    assert (seen.reopened, seen.waited) == (1, 1)
    assert (appr_id, decision["status"]) == ("appr~2", "rejected")


# ── W6 pack 2.1.0 on the golden fake engine ────────────────────────────────────

def _steps(wf_id):
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    return {s["id"]: s for w in pack["workflows"] if w["id"] == wf_id
            for s in w["definition"]["steps"]}


def test_only_the_select_card_opts_out_and_lists_the_four_target_inputs():
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    declared = [(w["id"], s["id"]) for w in pack["workflows"]
                for s in w["definition"]["steps"] if am.RECHECK_KEY in s]
    assert declared == [(S10, S01)]
    card = _steps(S10)[S01]
    assert card[am.RECHECK_KEY] is False
    assert [e if isinstance(e, str) else e["name"] for e in card[am.EDITABLE_KEY]] == [
        "requested_systems", "jira_project", "jira_group", "space_key", "group"]
    assert "nhập project/group Jira hoặc space/group Confluence" in card["payload"]["why"]
    assert "comment lý do lên ticket" in card["payload"]["why"]
    assert _steps(GRANT)["s03_approval"].get(am.RECHECK_KEY) is None  # the grant card re-checks


def _select_card(system, field, value):
    run, mocks, engine, decided = _chat_run(REQUEST, amend={field: value}, wf=S10)
    return run, engine, decided


@pytest.mark.parametrize(("system", "field", "value"), [
    ("jira", "jira_project", "TADS"), ("confluence", "space_key", "MAUSPACE")])
def test_the_target_typed_on_the_select_card_is_kept_and_the_child_asks_with_it(
        system, field, value):
    requested = {**REQUEST, "requested_systems": system}
    run, _mocks, engine, decided = _chat_run(requested, amend={field: value}, wf=S10)
    assert decided.status_code == 200 and "reopened" not in decided.json()
    assert [a["status"] for a in run["approvals"]] == ["approved"]  # no second card
    assert run["status"] == "succeeded", run.get("error")
    systems = run["outputs"]["s02_dispatch_systems"]["rows_derived"]["records"][0]["systems"]
    assert systems == [system]
    handed = run["outputs"][f"s10_dispatch_{system}"]["inputs"]
    assert handed[field] == value and handed["system"] == system
    child = engine._start({"workflow_id": f"{GRANT}.long_chau", "inputs": handed},
                          "finance.lead").json()
    child_run = engine.runs[child["run_id"]]
    assert child_run["status"] == "awaiting_approval"
    assert [a["step_id"] for a in child_run["approvals"]] == ["s03_approval"]
    assert value in _card_of(child_run, engine)["why"]


def test_the_select_card_without_the_opt_out_would_reopen_forever(monkeypatch):
    """Red proof of the engine half on the fake engine: the same decision, the same pack,
    the key removed from the compiled step ⇒ the card comes back (the CI 2026-12-01 loop)."""
    from services.tests import _golden_fake_engine as fake

    real = fake.compile_workflows

    def without_key(*args, **kw):
        compiled = real(*args, **kw)
        for item in compiled.values():
            for step in item.definition["steps"]:
                step.pop(am.RECHECK_KEY, None)
        return compiled

    monkeypatch.setattr("services.tests.test_s3_w6_golden.compile_workflows", without_key)
    run, _mocks, _engine, decided = _chat_run({**REQUEST}, amend={"jira_project": "TADS"}, wf=S10)
    assert decided.json().get("reopened") is True and run["status"] == "awaiting_approval"
    assert "jira_project" in run["approvals"][-1]["payload"][am.PROBLEM_KEY]


@pytest.mark.parametrize("field", ["jira_project", "jira_group", "space_key", "group"])
def test_each_target_input_is_accepted_on_the_select_card(field):
    run, _mocks, _engine, decided = _chat_run(REQUEST, amend={field: "TADS"}, wf=S10)
    assert decided.status_code == 200, decided.text
    assert [a["status"] for a in run["approvals"]] == ["approved"]


def test_the_account_is_still_not_editable_on_the_select_card():
    run, _mocks, _engine, decided = _chat_run(REQUEST, amend={"username": "90002"}, wf=S10)
    assert decided.status_code == 422 and "username" in decided.json()["fields"]


# ── wf_ams_access_grant 2.1.0: the reason of a Jira request that names no target ──────

def test_a_jira_request_without_project_or_group_says_which_target_is_missing():
    steps = _steps(GRANT)
    cases = steps["s05a_jira_add_comment"]["degrade_when_skipped"]["cases"]
    assert [c["reason"] for c in cases if c["reason"] == NO_TARGET_REASON] == [NO_TARGET_REASON]
    run, _mocks, _engine, _ = _chat_run({
        "access_request": REQUEST["access_request"], "issue_key": "TADS-67917",
        "jira_group": None, "jira_project": "", "jira_role": "", "system": "jira",
        "request_reason": REASON, "username": "90001"}, wf=GRANT)
    assert run["status"] == "degraded" and run["error"] == NO_TARGET_REASON
    assert [a["status"] for a in run["approvals"]] == ["approved"]  # #2615: the card opens


def test_the_two_pack_files_stay_in_step():
    """The hand-edited finished pack and its authoring fragment (no generator can run for W6)."""
    authoring = json.loads((PACKS / "authoring" / PACK_FILE).read_text(encoding="utf-8"))
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    for wf in pack["workflows"]:
        if wf["id"] in (S10, GRANT):  # ONLY these two were bumped (2.0.0 → 2.1.0; #2615: grant 2.2.0)
            assert wf["version"] == authoring["workflows"][wf["id"]]["version"] == (
                "2.2.0" if wf["id"] == GRANT else "2.1.0")
    card, finished = authoring["workflows"][S10]["steps"][S01], _steps(S10)[S01]
    for key in (am.EDITABLE_KEY, am.RECHECK_KEY, "guard", "payload"):
        assert card.get(key) == finished.get(key), key
    grant = authoring["workflows"][GRANT]["steps"]["s05a_jira_add_comment"]
    assert grant["degrade_when_skipped"] == _steps(GRANT)["s05a_jira_add_comment"][
        "degrade_when_skipped"]


# ── pack_lint: ``amend_recheck_guard: false`` needs every write below the card to repeat its guard

def _lint_tools():
    import sys

    from services.tests._golden_fake_engine import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import _pack_lint_amend as rule
    from _pack_lint_checks import resolve_usages
    from _pack_lint_context import build_context

    from services.runtime.workforce_seed import loader

    ctx = build_context(library_paths=[PACKS / PACK_FILE])

    def compiled(pack, wf_id):
        wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
        steps, _ = resolve_usages(wf, ctx, "w")
        return loader.published_definition(pack, wf, steps)

    return rule, ctx, compiled


def _call(sid, server, tool, guard, after):
    from services.runtime.tools.mcp_gate import MCP_ACTIVITY

    return {"id": sid, "type": "ai_generated", "activity": MCP_ACTIVITY, "depends_on": [after],
            "guard": guard, "inputs": {"server": server, "tool": tool, "arguments": {}}}


def _card(guard="a and b", **extra):
    return {"id": "card", "type": "approval", "guard": guard, am.EDITABLE_KEY: ["a"],
            am.RECHECK_KEY: False, "depends_on": [], **extra}


def _verdicts(rule, ctx, *steps):
    found = rule.check_amend_recheck({"steps": [_card(), *steps]}, ctx, "wf")
    return [(f.severity, f.message.split(",")[0].split(" below")[0]) for f in found], found


def test_the_shipped_select_card_passes_and_a_write_below_it_would_not():
    """(a) SR-10.1 as shipped: everything below s01 is a hand-off (the child has its own cards),
    so the opt-out stands. The same rule refuses it once a write sits below the card."""
    rule, ctx, compiled = _lint_tools()
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    definition = compiled(pack, S10)
    assert rule.check_amend_recheck(definition, ctx, "wf") == []
    below = _call("s99_write", "jira-admin", "jira_add_user_to_group", "x", "s02_dispatch_systems")
    found = rule.check_amend_recheck({**definition, "steps": [*definition["steps"], below]},
                                     ctx, "wf")
    assert [(f.severity, "s99_write" in f.message) for f in found] == [("block", True)]


def test_the_key_on_the_grant_card_is_refused_for_a_write_that_drops_its_guard():
    """(b) wf_ams_access_grant ``s03_approval`` + the key: the s04*/s05* writes all repeat the
    card's guard today (so the shipped steps are accepted: nothing writes on a value the card
    would have refused); a write that drops it is refused, and only that one."""
    rule, ctx, compiled = _lint_tools()
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    card = next(s for w in pack["workflows"] if w["id"] == GRANT
                for s in w["definition"]["steps"] if s["id"] == "s03_approval")
    card[am.RECHECK_KEY] = False
    assert rule.check_amend_recheck(compiled(pack, GRANT), ctx, "wf") == []
    step = next(s for w in pack["workflows"] if w["id"] == GRANT
                for s in w["definition"]["steps"] if s["id"] == "s04b_jira_add_user_to_group")
    step["guard"] = "system == 'jira' and jira_group"  # no longer contains the card's guard
    found = rule.check_amend_recheck(compiled(pack, GRANT), ctx, "wf")
    assert [(f.severity, f.where, "s04b_jira_add_user_to_group" in f.message) for f in found] == [
        ("block", "wf.step[s03_approval]", True)]


def test_a_step_whose_class_or_guard_is_unknown_is_a_warning_not_a_block():
    """(c) ROOT: block only when certain. A governed call the catalog does not know, or a
    write whose guard does not parse, is a visible WARNING; reads, notices-by-guard, hand-offs
    and a write that repeats the card's guard are silent; ``blocks`` is False for a warning."""
    rule, ctx, _ = _lint_tools()
    handoff = {"id": "h", "type": "handoff", "depends_on": ["card"], "inputs": {
        "target_workflow": "wf_x", "inputs": {}}}
    quiet = [_call("r", "jira", "jira_get_issue", "z", "card"), handoff,
             _call("w", "jira-admin", "jira_add_user_to_group", "a and b and z", "card")]
    assert _verdicts(rule, ctx, *quiet)[0] == []
    seen, found = _verdicts(rule, ctx, _call("g", "ghost-server", "ghost_tool", "z", "card"))
    assert [s for s, _ in seen] == ["warning"] and not found[0].blocks
    assert "not in the catalog" in found[0].message
    seen, found = _verdicts(rule, ctx, _call("w", "jira-admin", "jira_add_user_to_group",
                                             "a and (", "card"))
    assert [s for s, _ in seen] == ["warning"] and "does not parse" in found[0].message
    seen, found = _verdicts(rule, ctx, _call("w", "jira-admin", "jira_add_user_to_group",
                                             "z", "card"))
    assert [s for s, _ in seen] == ["block"] and found[0].blocks
    assert found[0].as_dict().keys() == {"check", "where", "message"}  # blocking JSON unchanged
