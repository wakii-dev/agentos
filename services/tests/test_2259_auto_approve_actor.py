"""#2259 R-8 — the auto-approve branch also checks WHO the card's per-item writes act as
(spec ams-w1-02-single-card D-4; ``services/runtime/approval_auto_rules.py``).

A card row of an ``item_actor_pat`` write carries ``actor_ref`` (``approval_preview``). An
unattended decision (a rule, or the parent run's approver) is only made when every such
person has a PAT usable unattended — the SAME reading the API decide gate uses
(``mcp_person_pat.actor_can_comment``). Otherwise the card waits for a human (the yellow
frame); the rule is NOT flagged — the gap is this run's item, not the enabler.

Red when reverted:
  * drop :func:`item_actor_refusal` from ``check_enabler`` / ``rule_for_run``
    → ``test_check_enabler_*`` / ``test_rule_for_run_waits_*``;
  * flag the rule on a per-item gap → ``test_rule_for_run_waits_*`` (``flagged == []``);
  * read only the passed rows → ``test_rule_for_run_falls_back_to_the_stored_card``.
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from services.runtime import approval_auto_rules as rules
from services.runtime import keycloak_client as kc
from services.runtime.tools import mcp_external_call, mcp_person_pat
from services.runtime.tools.approval_preview import ACTOR_REF_KEY, PLANNED_KEY

TENANT, WORKFLOW, RUN, STEP = "t1", "wf_x", "run_x", "s_ok"
READY, NOT_READY = "ready@example.com", "missing@example.com"


def _row(ref: str | None, server: str = "tracker-write") -> dict:
    row = {"step_id": "w", "server": server, "tool": "update", "actor": "item"}
    if ref is not None:
        row[ACTOR_REF_KEY] = ref
    return row


@pytest.fixture
def pats(monkeypatch):
    """``actor_can_comment`` double: only :data:`READY` has a PAT; records each ask."""
    asked: list[tuple[str, str, str]] = []

    def can(conn, *, tenant_id, person, server_key):
        asked.append((tenant_id, person, server_key))
        return person == READY

    monkeypatch.setattr(mcp_person_pat, "actor_can_comment", can)
    return asked


# ── item_actor_refusal (the reading) ─────────────────────────────────────────

def test_no_per_item_write_means_nothing_to_check(pats):
    assert rules.item_actor_refusal(None, tenant_id=TENANT, planned_actions=None) is None
    assert rules.item_actor_refusal(None, tenant_id=TENANT, planned_actions=[
        {"server": "s", "actor": "owner"}, _row(None), _row(""), "junk"]) is None
    assert pats == []


def test_every_distinct_actor_is_checked_and_one_gap_refuses(pats):
    rows = [_row(READY), _row(READY), _row(READY, "other-write")]
    assert rules.item_actor_refusal(None, tenant_id=TENANT, planned_actions=rows) is None
    assert pats == [(TENANT, READY, "tracker-write"), (TENANT, READY, "other-write")]
    rows.append(_row(NOT_READY))
    assert rules.item_actor_refusal(None, tenant_id=TENANT,
                                    planned_actions=rows) == rules.PAT_MISSING


def test_a_directory_that_cannot_answer_refuses_this_run(monkeypatch):
    def down(conn, **_kw):
        raise kc.DirectoryUnavailableError("down")

    monkeypatch.setattr(mcp_person_pat, "actor_can_comment", down)
    assert rules.item_actor_refusal(None, tenant_id=TENANT, planned_actions=[
        _row(READY)]) == rules.DIRECTORY_UNAVAILABLE


def test_check_enabler_adds_the_per_item_check_after_the_enabler(pats, monkeypatch):
    rule = {"tenant_id": TENANT, "workflow_id": WORKFLOW, "step_id": STEP,
            "enabled_by": "enabler"}
    monkeypatch.setattr(rules, "_enabler_refusal", lambda *a, **k: None)
    args = {"rule": rule, "run": {"run_id": RUN}, "definition": {}}
    assert rules.check_enabler(None, None, **args, planned_actions=[_row(READY)]) is None
    assert rules.check_enabler(None, None, **args,
                               planned_actions=[_row(NOT_READY)]) == rules.PAT_MISSING
    monkeypatch.setattr(rules, "_enabler_refusal", lambda *a, **k: rules.INITIATOR)
    assert rules.check_enabler(None, None, **args,
                               planned_actions=[_row(NOT_READY)]) == rules.INITIATOR


# ── rule_for_run (the branch) ────────────────────────────────────────────────

class _Store:
    def __init__(self, stored_rows: list | None = None):
        self.audits: list[tuple[str, dict]] = []
        self.stored = stored_rows

    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": TENANT, "workflow_id": WORKFLOW}

    @contextmanager
    def _conn(self):
        yield None

    def find_open_approval(self, run_id, step_id, include_terminal=False):
        return None if self.stored is None else {"payload_json": {PLANNED_KEY: self.stored}}

    def audit(self, *, run_id, event_type, payload, **_kw):
        self.audits.append((event_type, payload))


RULE = {"id": 7, "tenant_id": TENANT, "workflow_id": WORKFLOW, "step_id": STEP,
        "enabled_by": "enabler", "status": rules.ACTIVE}


@pytest.fixture
def branch(monkeypatch, pats):
    """A live ACTIVE rule whose enabler passes; records rule flags."""
    flagged: list[tuple[int, str]] = []
    monkeypatch.setattr(mcp_external_call, "run_definition", lambda conn, run_id: ({}, None))
    monkeypatch.setattr(rules, "_parent_rule", lambda *a, **k: (None, None))
    monkeypatch.setattr(rules, "live_rule", lambda conn, **k: dict(RULE))
    monkeypatch.setattr(rules, "_enabler_refusal", lambda *a, **k: None)
    monkeypatch.setattr(rules, "mark_attention",
                        lambda conn, *, rule_id, reason: flagged.append((rule_id, reason)))
    return flagged


def test_rule_for_run_decides_when_every_actor_is_ready(branch):
    store = _Store()
    assert rules.rule_for_run(store, RUN, STEP, planned_actions=[_row(READY)])["id"] == 7
    assert branch == [] and store.audits == []


@pytest.mark.parametrize("down", [False, True], ids=["pat-missing", "directory-down"])
def test_rule_for_run_waits_for_a_human_and_never_flags_the_rule(branch, monkeypatch, down):
    if down:
        def unavailable(conn, **_kw):
            raise kc.DirectoryUnavailableError("down")
        monkeypatch.setattr(mcp_person_pat, "actor_can_comment", unavailable)
    store = _Store()
    assert rules.rule_for_run(store, RUN, STEP, planned_actions=[_row(NOT_READY)]) is None
    assert branch == []
    reason = rules.DIRECTORY_UNAVAILABLE if down else rules.PAT_MISSING
    assert store.audits == [("approval.auto_rule.skipped",
                             {"rule_id": 7, "step_id": STEP, "reason": reason,
                              "enabled_by": "enabler"})]


def test_an_enabler_gap_still_flags_the_rule(branch, monkeypatch):
    monkeypatch.setattr(rules, "_enabler_refusal", lambda *a, **k: rules.PAT_MISSING)
    store = _Store()
    assert rules.rule_for_run(store, RUN, STEP, planned_actions=[_row(READY)]) is None
    assert branch == [(7, rules.PAT_MISSING)]
    assert [e for e, _ in store.audits] == ["approval.auto_rule.needs_attention"]


def test_rule_for_run_falls_back_to_the_stored_card(branch):
    """An activity retry: the approval already carries the rows — they are checked."""
    assert rules.rule_for_run(_Store([_row(NOT_READY)]), RUN, STEP) is None
    assert rules.rule_for_run(_Store([_row(READY)]), RUN, STEP)["id"] == 7


def test_the_parent_approver_source_is_checked_too(branch, monkeypatch):
    inherited = {"id": "parent:a1", "enabled_by": "approver", "tenant_id": TENANT,
                 "workflow_id": WORKFLOW, "step_id": STEP, "status": rules.ACTIVE}
    monkeypatch.setattr(rules, "_parent_rule", lambda *a, **k: (dict(inherited), None))
    monkeypatch.setattr(rules, "live_rule", lambda conn, **k: None)
    store = _Store()
    assert rules.rule_for_run(store, RUN, STEP, planned_actions=[_row(READY)])["id"] == \
        "parent:a1"
    assert rules.rule_for_run(store, RUN, STEP, planned_actions=[_row(NOT_READY)]) is None
    assert store.audits[-1][0] == "approval.parent_approver.refused"
    assert store.audits[-1][1]["reason"] == rules.PAT_MISSING
