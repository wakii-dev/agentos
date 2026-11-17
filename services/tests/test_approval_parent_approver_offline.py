"""Parent-approver auto-approve (GitLab #1831) — the decision logic without a database.

The SQL of :func:`approval_auto_rules.parent_approver` is covered by
``test_approval_parent_approver.py`` (PG harness); here the store and the approvals read
are stubbed so the branch rules run anywhere, plus the shipped W1-04 card is checked.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime import approval_auto_rules as rules

ROOT = Path(__file__).resolve().parents[2]
STEP = "s03_approval"
FLAGGED = {"steps": [{"id": STEP, "type": "approval", rules.ALLOW_FLAG: True,
                      rules.PARENT_FLAG: True}]}


class _Store:
    def __init__(self, runs: dict):
        self.runs = runs

    def get_run(self, run_id):
        return self.runs.get(run_id)


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(rules, "parent_approver",
                        lambda _conn, parent_run_id: {"approval_id": "appr_w6",
                                                      "decided_by": "w6.approver"}
                        if parent_run_id == "run_w6" else None)
    monkeypatch.setattr(rules, "_person_refusal", lambda *_a, **k: (
        rules.INITIATOR if k["person"] == k["run"].get("initiator") else None))
    return _Store({"run_w6": {"run_id": "run_w6", "tenant_id": "long_chau"},
                   "run_fpt": {"run_id": "run_fpt", "tenant_id": "fptshop"}})


def _child(parent, initiator="user:requester"):
    return {"run_id": "run_w104", "tenant_id": "long_chau", "workflow_id": "wf_ams_w1_04",
            "parent_run_id": parent, "initiator": initiator}


def test_the_parent_approver_decides(world):
    rule, refusal = rules._parent_rule(world, None, run=_child("run_w6"), definition=FLAGGED,
                                       step_id=STEP)
    assert refusal is None and rule["enabled_by"] == "w6.approver"
    assert rule["id"] == "parent:appr_w6"


@pytest.mark.parametrize("parent", [None, "", "run_missing", "run_fpt"])
def test_no_parent_or_another_tenant_waits_for_a_human(world, parent):
    assert rules._parent_rule(world, None, run=_child(parent), definition=FLAGGED,
                              step_id=STEP) == (None, None)


def test_the_child_initiator_is_refused(world):
    assert rules._parent_rule(world, None, run=_child("run_w6", "w6.approver"),
                              definition=FLAGGED, step_id=STEP) == (None, rules.INITIATOR)


def test_the_person_a_handed_off_run_acts_for_is_refused(world):
    # handoff runs carry initiator "handoff"; the acting person is a run input
    from services.runtime.session_runner_gate import RUN_ACTOR_INPUT_KEY

    child = {**_child("run_w6", "handoff"),
             "inputs_json": json.dumps({RUN_ACTOR_INPUT_KEY: "w6.approver"})}
    assert rules._parent_rule(world, None, run=child, definition=FLAGGED,
                              step_id=STEP) == (None, rules.INITIATOR)


@pytest.mark.parametrize("extra", [{rules.PARENT_FLAG: False}, {rules.ALLOW_FLAG: False},
                                   {"editable_inputs": ["x"]}])
def test_the_step_must_opt_in(world, extra):
    step = {**FLAGGED["steps"][0], **extra}
    assert rules._parent_rule(world, None, run=_child("run_w6"), definition={"steps": [step]},
                              step_id=STEP) == (None, None)


def test_w1_04_reply_card_auto_approves_by_its_own_rule():
    """spec ams-w1-auto-access-monitor R-10 (B 2026-11-05): the card is auto-approvable from
    the second run on, like W1-01. #2135 (SR-10.1 TADS-67060): a hand-off from a parent a
    person already approved (the SR-10.1 access card) is decided on that person's behalf —
    no second card; a manual run (no parent) still asks a human."""
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/"
                       "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if (w.get("id") or w.get("workflow_id"))
              == "wf_ams_w1_04")
    assert wf["version"] == "1.8.0"  # #2135 Monitor writes + parent approver; 1.7.0 #2054
    assert rules.step_refusal(wf["definition"], STEP) is None
    card = next(s for s in wf["definition"]["steps"] if s["id"] == STEP)
    assert card[rules.PARENT_FLAG] is True and card["auto_approve_allowed"] is True


def test_w6_access_card_shows_the_ticket_it_approves():
    # owner 2026-11-04: the card title alone says nothing — the approver sees the ticket
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/"
                       "ams-w6-access-config-admin.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if (w.get("id") or w.get("workflow_id"))
              == "wf_ams_access_grant")  # #2167: the grant card is the child's
    card = next(s for s in wf["definition"]["steps"] if s["id"] == "s03_approval")
    summary = card["payload"]["summary"]
    assert summary.startswith("Ticket ${issue_key")
    for field in ("summary", "reporter", "description"):
        assert "${s01_jira_get_issue." + field in summary
    assert "${issue_key" in card["payload"]["title"]
