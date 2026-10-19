"""O-4: an L3+ step goes to the ASSIGNED approver of the owning digital worker.

"Bước L3+ của An Đối Soát đi tới người duyệt được giao của nhân viên số đó (không
còn theo role chung); người tạo đơn không tự duyệt" — so holding ``approvals.decide``
is explicitly not enough any more, and the inbox read must agree with the decide
gate (a card that 403s when clicked is worse than a card that is not shown).

Levels pinned here:

* the rule — ``membership.may_decide`` / ``decidable_run_ids``;
* the route — ``routes_approvals._assert_assigned_approver`` + ``_only_assigned``,
  including that the separation-of-duties rule (TD-0465) still fires independently.
"""
from __future__ import annotations

import pytest

from services.api import routes_approvals
from services.runtime.migrations.worker_members import apply_postgres
from services.runtime.workers import membership as mb
from services.runtime.workers import membership_store as ms

TENANT = "fptshop"
APPROVER = "finance.approver.assigned"
OTHER_APPROVER = "finance.approver.other"
REQUESTER = "finance.lead"


class P:
    def __init__(self, sub, *, departments=(), roles=("finance.approver",),
                 is_admin=False):
        self.username = sub
        self.departments = tuple(departments)
        self.roles = tuple(roles)
        self.is_admin = is_admin
        self.tenant_id = TENANT


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as c:
        apply_postgres(c)
    return pg_store


def _run(store, *, run_id, worker_id=None, wf_id=None, initiator=REQUESTER,
         members=()):
    """A worker + a workflow it owns + a run of it, on the real schema."""
    wf_id = wf_id or f"wf_{run_id}"
    ts = store._now()
    with store._conn() as c:
        if worker_id:
            store._exec(
                c, "INSERT INTO workers (worker_id, tenant_id, display_name) "
                   "VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                (worker_id, TENANT, f"An {worker_id}"))
        store._exec(
            c, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
               "definition_json, created_at, updated_at) "
               "VALUES (?, ?, ?, 'published', ?, ?, ?, ?)",
            (wf_id, TENANT, wf_id, worker_id, store._json({"steps": []}), ts, ts))
        store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, "
               "initiator, started_at) VALUES (?, ?, ?, 'running', ?, ?)",
            (run_id, TENANT, wf_id, initiator, ts))
    for kind, ref, role in members:
        ms.add_member(store, worker_id=worker_id, member_kind=kind,
                      member_ref=ref, role=role, granted_by="boss",
                      tenant_id=TENANT)
    return run_id


# ── the rule ─────────────────────────────────────────────────────────────────

def test_only_the_assigned_approver_may_decide(store):
    """RED when ``approvers_for`` stops narrowing: the role alone would pass."""
    _run(store, run_id="run_assigned", worker_id="wk_assigned",
         members=(("user", APPROVER, "approver"),))

    assert mb.may_decide(store, P(APPROVER), run_id="run_assigned").via == \
        "assigned_approver"
    denied = mb.may_decide(store, P(OTHER_APPROVER), run_id="run_assigned")
    assert not denied.allowed
    assert denied.via == "approver_not_assigned"


def test_a_member_who_is_not_an_approver_may_not_decide(store):
    """Being assigned to the worker is not the same as being its approver."""
    _run(store, run_id="run_roles", worker_id="wk_roles",
         members=(("user", APPROVER, "approver"), ("user", OTHER_APPROVER, "user")))
    assert not mb.may_decide(store, P(OTHER_APPROVER), run_id="run_roles").allowed


def test_an_approver_org_unit_covers_its_members(store):
    with store._conn() as c:
        store._exec(c, "INSERT INTO org_units (id, tenant_id, slug, name) "
                       "VALUES ('ou_ap', ?, 'audit', 'Kiểm toán')", (TENANT,))
    _run(store, run_id="run_unit", worker_id="wk_unit",
         members=(("org_unit", "ou_ap", "approver"),))

    assert mb.may_decide(store, P(OTHER_APPROVER, departments=("audit",)),
                         run_id="run_unit").allowed
    assert not mb.may_decide(store, P(OTHER_APPROVER, departments=("retail",)),
                             run_id="run_unit").allowed


def test_a_worker_with_no_assigned_approver_keeps_the_role_based_behaviour(store):
    """Existing approvals must not all turn 403 the day this ships."""
    _run(store, run_id="run_norole", worker_id="wk_norole",
         members=(("user", APPROVER, "user"),))  # members, but no approver
    decision = mb.may_decide(store, P(OTHER_APPROVER), run_id="run_norole")
    assert decision.allowed and decision.via == "legacy_no_approvers"


def test_a_run_with_no_owning_worker_keeps_the_role_based_behaviour(store):
    _run(store, run_id="run_noworker", worker_id=None)
    decision = mb.may_decide(store, P(OTHER_APPROVER), run_id="run_noworker")
    assert decision.allowed and decision.via == "legacy_no_worker"


def test_platform_admin_may_still_decide(store):
    """Operational escape hatch: an admin must be able to unblock a stuck phiếu."""
    _run(store, run_id="run_admin", worker_id="wk_admin",
         members=(("user", APPROVER, "approver"),))
    assert mb.may_decide(store, P("ops", roles=("platform.admin",), is_admin=True),
                         run_id="run_admin").via == "admin"


def test_revoking_the_approver_assignment_reopens_the_role_based_path(store):
    _run(store, run_id="run_revoke", worker_id="wk_revoke")
    granted = ms.add_member(store, worker_id="wk_revoke", member_kind="user",
                            member_ref=APPROVER, role="approver",
                            granted_by="boss", tenant_id=TENANT)
    assert not mb.may_decide(store, P(OTHER_APPROVER), run_id="run_revoke").allowed

    ms.revoke_member(store, worker_id="wk_revoke", member_id=granted["id"])
    assert mb.may_decide(store, P(OTHER_APPROVER), run_id="run_revoke").via == \
        "legacy_no_approvers"


# ── the inbox read agrees with the decide gate ───────────────────────────────

def test_the_inbox_only_lists_runs_this_approver_may_decide(store):
    """RED when ``decidable_run_ids`` leaves ``_only_assigned``."""
    _run(store, run_id="run_a", worker_id="wk_a",
         members=(("user", APPROVER, "approver"),))
    _run(store, run_id="run_b", worker_id="wk_b",
         members=(("user", OTHER_APPROVER, "approver"),))
    _run(store, run_id="run_c", worker_id=None)  # legacy: visible to both

    assert mb.decidable_run_ids(store, P(APPROVER),
                                ["run_a", "run_b", "run_c"]) == {"run_a", "run_c"}
    assert mb.decidable_run_ids(store, P(OTHER_APPROVER),
                                ["run_a", "run_b", "run_c"]) == {"run_b", "run_c"}


def test_the_inbox_filter_and_the_decide_gate_never_disagree(store):
    """A visible card must be decidable and vice versa — the drift that would show
    up as "403 when clicked"."""
    _run(store, run_id="run_x", worker_id="wk_x",
         members=(("user", APPROVER, "approver"),))
    _run(store, run_id="run_y", worker_id="wk_y")
    for principal in (P(APPROVER), P(OTHER_APPROVER)):
        visible = mb.decidable_run_ids(store, principal, ["run_x", "run_y"])
        for run_id in ("run_x", "run_y"):
            assert (run_id in visible) is \
                mb.may_decide(store, principal, run_id=run_id).allowed


def test_only_assigned_filters_the_route_payload(store, monkeypatch):
    monkeypatch.setattr(routes_approvals, "_get_store", lambda: store)
    _run(store, run_id="run_f1", worker_id="wk_f1",
         members=(("user", APPROVER, "approver"),))
    _run(store, run_id="run_f2", worker_id="wk_f2",
         members=(("user", OTHER_APPROVER, "approver"),))
    rows = [{"approval_id": "a1", "run_id": "run_f1"},
            {"approval_id": "a2", "run_id": "run_f2"},
            {"approval_id": "a3"}]  # legacy run-less row stays visible

    kept = routes_approvals._only_assigned(rows, P(APPROVER))
    assert [r["approval_id"] for r in kept] == ["a1", "a3"]


# ── the route gate ───────────────────────────────────────────────────────────

def test_assert_assigned_approver_raises_a_canonical_403(store):
    from services.api.errors import AppException

    _run(store, run_id="run_route", worker_id="wk_route",
         members=(("user", APPROVER, "approver"),))

    with pytest.raises(AppException) as excinfo:
        routes_approvals._assert_assigned_approver(
            store, "run_route", P(OTHER_APPROVER), "appr_1")
    problem = excinfo.value
    assert problem.definition.code == "PERMISSION_DENIED"
    assert problem.definition.status == 403
    assert problem.extensions["reason"] == "approver_not_assigned"
    assert problem.extensions["worker_id"] == "wk_route"
    # The assigned approver passes the same gate.
    routes_approvals._assert_assigned_approver(
        store, "run_route", P(APPROVER), "appr_1")


def test_the_self_decision_rule_still_fires_for_an_assigned_approver(store):
    """O-4 must not weaken separation of duties (TD-0465): the requester cannot
    decide even when they ARE the worker's assigned approver — and admin included."""
    from services.api.errors import AppException

    _run(store, run_id="run_self", worker_id="wk_self", initiator=REQUESTER,
         members=(("user", REQUESTER, "approver"),))

    # Passes the O-4 gate …
    routes_approvals._assert_assigned_approver(
        store, "run_self", P(REQUESTER), "appr_2")
    # … and is still refused by the separation-of-duties gate.
    with pytest.raises(AppException) as excinfo:
        routes_approvals._assert_not_initiator(
            store, "run_self", P(REQUESTER), "appr_2")
    assert excinfo.value.definition.code == "APPROVAL_SELF_DECISION"
