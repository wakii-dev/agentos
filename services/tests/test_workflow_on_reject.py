"""#2148 — ``on_reject`` runs on the Temporal path (``workflow_on_reject``), offline."""
from __future__ import annotations

import asyncio
import inspect
from datetime import timedelta

from temporalio.exceptions import ActivityError, ApplicationError

from services.runtime import workflow, workflow_on_reject as mod

DECISION = {"status": "rejected", "decided_by": "u1", "comment": "[sai] thiếu chứng từ",
            "reason_category": "sai", "reason_note": "thiếu chứng từ"}
ON = {"activity": "jira_comment", "capability": "",
      "inputs": {"text": "${s05.comment}", "who": "${_approval_decision.decided_by}",
                 "ticket": "${s01.key}"}}


def _resolve():
    vars_ = {"s01": {"key": "AMS-1"}, "s05": {"status": "rejected"}}
    out = mod.resolve_on_reject_call(ON, vars_, step_id="s05", run_id="r", inputs={"a": 1},
                                     approval_id="ap", decision=DECISION)
    return vars_, out


def test_inputs_resolve_against_vars_and_decision_without_mutating_vars():
    vars_, out = _resolve()
    assert out["text"] == "[sai] thiếu chứng từ" and out["who"] == "u1" and out["ticket"] == "AMS-1"
    assert out["_approval_decision"]["reason_note"] == "thiếu chứng từ"
    assert (out["_run_id"], out["_approval_id"], out["_inputs"]) == ("r", "ap", {"a": 1})
    assert vars_["s05"] == {"status": "rejected"}


def test_missing_decision_fields_are_none_not_a_crash():
    assert mod.decision_view(None) == dict.fromkeys(mod.DECISION_FIELDS)


def _run(monkeypatch, behaviour, on=ON):
    calls = []

    async def fake_exec(name, arg, **kw):
        calls.append((name, arg))
        return behaviour()

    async def gate(_s):
        return None

    monkeypatch.setattr(mod.workflow, "execute_activity", fake_exec)
    res = asyncio.run(mod.run_on_reject(
        on, {"s05": {}}, step_id="s05", run_id="r", inputs={}, approval_id="ap",
        decision=DECISION, activity_timeout=timedelta(seconds=5), pre_action_gate=gate))
    return res, calls


def test_dispatches_activity_once_with_the_reason(monkeypatch):
    (extra, ctl), calls = _run(monkeypatch, lambda: {"ok": 1})
    assert ctl is None and extra == {"on_reject_result": {"ok": 1}}
    assert len(calls) == 1 and calls[0][0] == "jira_comment"
    assert calls[0][1]["text"] == "[sai] thiếu chứng từ"


def test_activity_failure_is_recorded_not_raised(monkeypatch):
    def boom():
        raise ActivityError("x", scheduled_event_id=1, started_event_id=2, identity="i",
                            activity_type="jira_comment", activity_id="1", retry_state=None)

    (extra, ctl), _ = _run(monkeypatch, boom)
    assert ctl is None and "on_reject_error" in extra


def test_bad_input_ref_is_recorded_not_raised(monkeypatch):
    def boom():
        raise ApplicationError("nope")

    (extra, _), _ = _run(monkeypatch, boom)
    assert "ApplicationError" in extra["on_reject_error"]


def test_call_site_is_patched_and_reject_only():
    src = inspect.getsource(workflow.RunWorkflow._execute_step)
    assert "workflow.patched(ON_REJECT_PATCH)" in src and "run_on_reject(" in src
    assert mod.ON_REJECT_PATCH == "approval-on-reject-v1"
