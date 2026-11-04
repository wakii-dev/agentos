"""Auto-approve ON BEHALF of the parent run's human approver (GitLab #1831,
``services/runtime/approval_auto_rules.py`` — :data:`PARENT_FLAG`).

A handed-off run (``runs.parent_run_id``) whose approval step is flagged
``auto_approve_from_parent`` (+ ``auto_approve_allowed``) is decided ``system:auto`` on
behalf of the PERSON who approved the parent (W6 card → W1-04 reply); its ``approver_pat``
writes then use that person's PAT (``mcp_person_pat.approver_of``). No human approval
upstream, another tenant, or a person who may not stand behind the run ⇒ a human decides.

Red when reverted:
  * the source exists             → ``test_parent_human_approver_decides_the_flagged_step``
  * only a PERSON counts          → ``test_a_system_decision_upstream_is_no_approver``
  * same tenant only              → ``test_a_parent_of_another_tenant_is_never_borrowed``
  * R-A6 checks reused            → ``test_the_child_initiator_may_not_approve_for_himself``
  * opt-in per step               → ``test_an_unflagged_step_waits_for_a_human``
  * wired into ``rule_for_run``   → ``test_rule_for_run_returns_the_inherited_decision``
"""
from __future__ import annotations

import pytest

from services.runtime import approval_auto_rules as rules

APPROVER = "w6.approver"
TENANT = "long_chau"
STEP = "s03_approval"
FLAGGED = {"steps": [{"id": STEP, "type": "approval", rules.ALLOW_FLAG: True,
                      rules.PARENT_FLAG: True}]}


@pytest.fixture
def eligible(monkeypatch):
    """Isolate R-A6 from the user directory (no Keycloak in the test harness)."""
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)


def _workflow(store, wf_id: str) -> None:
    with store._conn() as c:
        c.execute("INSERT INTO workflows (id, name, status) VALUES (%s, %s, 'published') "
                  "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _run(store, wf_id: str, *, tenant: str = TENANT, parent: str | None = None,
         initiator: str = "user:requester") -> str:
    _workflow(store, wf_id)
    run_id = store.create_run(workflow_id=wf_id, workflow_version="1.0.0", inputs={},
                              workspace="/tmp/t", initiator=initiator)
    with store._conn() as c:
        c.execute("UPDATE runs SET tenant_id = %s, parent_run_id = %s WHERE run_id = %s",
                  (tenant, parent, run_id))
    return run_id


def _approved(store, run_id: str, decided_by: str, approval_id: str) -> None:
    with store._conn() as c:
        c.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                  " decided_by, decided_at, created_at) VALUES (%s, %s, 'gate', 'approved', "
                  " '{}'::jsonb, %s, NOW(), NOW())", (approval_id, run_id, decided_by))


def _child(store, parent: str, *, initiator: str = "user:requester") -> dict:
    run_id = _run(store, "wf.child", parent=parent, initiator=initiator)
    return {**(store.get_run(run_id) or {}), "run_id": run_id}


def _decide(store, child: dict, definition: dict = FLAGGED):
    with store._conn() as conn:
        return rules._parent_rule(store, conn, run=child, definition=definition, step_id=STEP)


def test_parent_human_approver_decides_the_flagged_step(pg_store, eligible):
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, "system:policy", "appr_old")
    _approved(pg_store, parent, APPROVER, "appr_w6")
    rule, refusal = _decide(pg_store, _child(pg_store, parent))
    assert refusal is None
    assert rule["enabled_by"] == APPROVER
    assert rule["id"] == rules.PARENT_RULE_PREFIX + "appr_w6"
    assert rule["parent_run_id"] == parent and rule["status"] == rules.ACTIVE


@pytest.mark.parametrize("decider", ["system:auto", "system:policy", "system"])
def test_a_system_decision_upstream_is_no_approver(pg_store, eligible, decider):
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, decider, "appr_sys")
    assert _decide(pg_store, _child(pg_store, parent)) == (None, None)


def test_a_parent_of_another_tenant_is_never_borrowed(pg_store, eligible):
    parent = _run(pg_store, "wf.parent", tenant="fptshop")
    _approved(pg_store, parent, APPROVER, "appr_other")
    assert _decide(pg_store, _child(pg_store, parent)) == (None, None)


def test_the_child_initiator_may_not_approve_for_himself(pg_store, eligible):
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, APPROVER, "appr_self")
    child = _child(pg_store, parent, initiator=APPROVER)
    assert _decide(pg_store, child) == (None, rules.INITIATOR)


@pytest.mark.parametrize("step", [
    {"id": STEP, "type": "approval", rules.ALLOW_FLAG: True},                     # no parent flag
    {"id": STEP, "type": "approval", rules.PARENT_FLAG: True},                    # not allowed
    {"id": STEP, "type": "approval", rules.ALLOW_FLAG: True, rules.PARENT_FLAG: True,
     "editable_inputs": ["x"]},                                                   # editable
])
def test_an_unflagged_step_waits_for_a_human(pg_store, eligible, step):
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, APPROVER, "appr_w6")
    assert _decide(pg_store, _child(pg_store, parent), {"steps": [step]}) == (None, None)


def test_a_run_without_a_parent_waits_for_a_human(pg_store, eligible):
    run_id = _run(pg_store, "wf.child")
    run = {**(pg_store.get_run(run_id) or {}), "run_id": run_id}
    assert _decide(pg_store, run) == (None, None)


def test_rule_for_run_returns_the_inherited_decision(pg_store, eligible, monkeypatch):
    parent = _run(pg_store, "wf.parent")
    _approved(pg_store, parent, APPROVER, "appr_w6")
    child = _child(pg_store, parent)
    monkeypatch.setattr("services.runtime.tools.mcp_external_call.run_definition",
                        lambda _conn, _run_id: (FLAGGED, None))
    rule = rules.rule_for_run(pg_store, child["run_id"], STEP)
    assert rule is not None and rule["enabled_by"] == APPROVER
