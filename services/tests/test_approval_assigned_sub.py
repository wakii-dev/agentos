"""ams-w1 R-9: ``approver_from`` -> ``approvals.assigned_sub`` -> ONE decider.

Levels pinned here:

* the pure hand-off (``approval_assignee.with_assignee``, workflow body);
* the activity check (``resolve_assignee`` / ``assign_or_fail``): empty value, unknown
  person, other tenant, missing platform role => fail loud (no approval row, metric
  ``outcome=approver_missing``, a reason naming the person);
* the rule (``membership.may_decide`` / ``visible_approvals``) and the route
  (``routes_approvals._only_assigned`` / ``_assert_assigned_approver`` / role gate);
* the column (``store.create_approval(assigned_sub=...)``) on the real schema (PG).
"""
from __future__ import annotations

import pytest
from prometheus_client import REGISTRY

from services.runtime import approval_assignee as aa
from services.runtime.workers import membership as mb

TENANT = "fptshop"
MONITOR = "monitor.ams"
OTHER = "other.ams"


class P:
    def __init__(self, sub, *, roles=("ams.approver",), is_admin=False):
        self.username = sub
        self.departments = ()
        self.roles = tuple(roles)
        self.is_admin = is_admin
        self.tenant_id = TENANT


def _missing_count() -> float:
    return REGISTRY.get_sample_value(
        "agentos_approval_assignee_total", {"outcome": aa.OUTCOME_MISSING}) or 0.0


def _resolve(expr, vars_):
    from services.runtime.workflow_resolve import _resolve as real

    return real(expr, vars_)


# -- the pure hand-off --------------------------------------------------------

def test_with_assignee_resolves_the_expression_and_drops_an_authored_key():
    step = {"id": "s03", "approver_from": "${monitor_name}"}
    out = aa.with_assignee({"summary": "x", aa.ASSIGNEE_KEY: {"value": "forged"}}, step,
                           {"monitor_name": MONITOR}, _resolve)
    assert out[aa.ASSIGNEE_KEY] == {"expr": "${monitor_name}", "value": MONITOR}
    assert out["summary"] == "x"


def test_with_assignee_without_the_key_is_a_no_op_but_strips_a_forgery():
    out = aa.with_assignee({aa.ASSIGNEE_KEY: {"value": "forged"}}, {"id": "s"}, {}, _resolve)
    assert out == {}


def test_with_assignee_keeps_an_empty_resolution_for_the_activity_to_refuse():
    out = aa.with_assignee({}, {"approver_from": "${monitor_name}"}, {}, _resolve)
    assert out[aa.ASSIGNEE_KEY]["value"] == ""


@pytest.mark.parametrize("vars_", [{}, {"monitor": ""}, {"monitor": "  "}, {"monitor": None}])
def test_an_optional_approver_left_empty_keeps_the_role_based_inbox(vars_):
    """``${monitor?}`` empty ⇒ no hand-off key (role-based); red if the optional marker
    is ignored (the activity would then fail the run on a chat-started request)."""
    out = aa.with_assignee({"summary": "x"}, {"approver_from": "${monitor?}"}, vars_, _resolve)
    assert out == {"summary": "x"}


def test_an_optional_approver_given_is_assigned_like_a_required_one():
    out = aa.with_assignee({}, {"approver_from": "${monitor?}"}, {"monitor": MONITOR}, _resolve)
    assert out[aa.ASSIGNEE_KEY] == {"expr": "${monitor?}", "value": MONITOR}


def test_only_a_whole_optional_ref_is_optional():
    out = aa.with_assignee({}, {"approver_from": "x${monitor?}"}, {}, _resolve)
    assert out[aa.ASSIGNEE_KEY]["value"] == "x"
    out = aa.with_assignee({}, {"approver_from": "${a?}${b}"}, {}, _resolve)
    assert out[aa.ASSIGNEE_KEY]["value"] == ""


# -- the activity check -------------------------------------------------------

def _lookup(table):
    return lambda who: table.get(who)


@pytest.mark.parametrize("spec,table,needle", [
    ({"expr": "${monitor_name}", "value": ""}, {}, "${monitor_name}"),
    ({"expr": "${m}", "value": "ghost"}, {}, "ghost"),
    # cross-tenant-staff R-7: the same sentence as every other cross-tenant refusal
    ({"expr": "${m}", "value": MONITOR}, {MONITOR: ({"ams.approver"}, "longchau")},
     "chưa được làm việc ở đơn vị"),
    ({"expr": "${m}", "value": MONITOR}, {MONITOR: ({"finance.approver"}, TENANT)},
     "ams.approver"),
])
def test_resolve_assignee_fails_loud_naming_the_person(spec, table, needle):
    with pytest.raises(aa.ApproverMissing) as exc:
        aa.resolve_assignee(run_tenant=TENANT, role="ams.approver", spec=spec,
                            lookup=_lookup(table))
    assert needle in str(exc.value)


def test_resolve_assignee_returns_the_subject():
    who = aa.resolve_assignee(run_tenant=TENANT, role="ams.approver",
                              spec={"expr": "${m}", "value": MONITOR},
                              lookup=_lookup({MONITOR: ({"ams.approver"}, TENANT)}))
    assert who == MONITOR


def test_a_label_role_is_not_enforced_like_the_decide_gate():
    assert aa.resolve_assignee(run_tenant=TENANT, role="quản lý",
                               spec={"expr": "${m}", "value": MONITOR},
                               lookup=_lookup({MONITOR: (set(), TENANT)})) == MONITOR


def test_an_email_approver_resolves_to_its_directory_username(monkeypatch):
    """R-15: ``approver_from`` carrying a Jira Monitor's EMAIL decides as the AgentOS user
    holding it (``directory_subject.subject_of``), not as the raw email."""
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "find_enabled_user_by_email",
                        lambda e: {"username": MONITOR} if e == "m@fpt.com" else None)
    who = aa.resolve_assignee(run_tenant=TENANT, role="ams.approver",
                              spec={"expr": "${m}", "value": "m@fpt.com"},
                              lookup=_lookup({MONITOR: ({"ams.approver"}, TENANT)}))
    assert who == MONITOR


def test_an_email_matching_no_single_user_fails_loud(monkeypatch):
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "find_enabled_user_by_email", lambda e: None)
    with pytest.raises(aa.ApproverMissing) as exc:
        aa.resolve_assignee(run_tenant=TENANT, role="ams.approver",
                            spec={"expr": "${m}", "value": "ghost@fpt.com"},
                            lookup=_lookup({MONITOR: ({"ams.approver"}, TENANT)}))
    assert "ghost@fpt.com" in str(exc.value)


class _FakeStore:
    def __init__(self):
        self.steps, self.audits = [], []

    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": TENANT}

    def step_finished(self, sid, status, **kw):
        self.steps.append((sid, status, kw))

    def audit(self, **kw):
        self.audits.append(kw)


def test_assign_or_fail_records_reason_metric_and_raises_non_retryable():
    from temporalio.exceptions import ApplicationError

    store, before = _FakeStore(), _missing_count()
    with pytest.raises(ApplicationError) as exc:
        aa.assign_or_fail(store, sid=7, run_id="r1", step_id="s03", role="ams.approver",
                          spec={"expr": "${m}", "value": "ghost"}, lookup=_lookup({}))
    assert exc.value.non_retryable and exc.value.type == "ApproverMissing"
    assert "ghost" in str(exc.value)
    assert store.steps[0][:2] == (7, "failed")
    assert store.audits[0]["event_type"] == "approval.approver_missing"
    assert _missing_count() == before + 1


def test_assign_or_fail_without_approver_from_is_none():
    assert aa.assign_or_fail(_FakeStore(), sid=1, run_id="r", step_id="s", role=None,
                             spec=None) is None


# -- the rule (no DB: an assignee row never reaches the worker lookup) ---------

def test_only_the_assigned_subject_may_decide():
    assert mb.may_decide(None, P(MONITOR), assigned_sub=MONITOR).via == "assigned_sub"
    denied = mb.may_decide(None, P(OTHER), assigned_sub=MONITOR)
    assert not denied.allowed and denied.via == "not_assigned_sub"
    assert MONITOR in denied.reason
    admin = P("ops", roles=("platform.admin",), is_admin=True)
    assert mb.may_decide(None, admin, assigned_sub=MONITOR).allowed


def test_visible_approvals_agrees_with_may_decide():
    rows = [{"approval_id": "a1", "run_id": "", "assigned_sub": MONITOR},
            {"approval_id": "a2", "run_id": "", "assigned_sub": OTHER}]
    for who in (MONITOR, OTHER):
        seen = {r["approval_id"] for r in mb.visible_approvals(None, P(who), rows)}
        assert seen == {"a1" if who == MONITOR else "a2"}
        for r in rows:
            assert (r["approval_id"] in seen) is mb.may_decide(
                None, P(who), assigned_sub=r["assigned_sub"]).allowed


def test_assigned_subject_passes_the_role_gate_like_an_assigned_approver():
    from services.api.routes_approvals import approver_role_required

    appr = {"approver_role": "ams.approver"}
    assert approver_role_required(appr, P(MONITOR, roles=()), via="assigned_sub") == ""


# -- the route + the column, on the real schema (PG) ---------------------------

def _seed_run(store, run_id):
    ts = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) VALUES (?, ?, ?, 'published') ON CONFLICT (id) DO NOTHING", ("wf_as", TENANT, "Assigned sub"))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, started_at) VALUES (?, ?, 'wf_as', 'running', ?, ?)", (run_id, TENANT, "requester", ts))


def test_create_approval_stamps_assigned_sub(pg_store):
    _seed_run(pg_store, "run_as1")
    appr_id = pg_store.create_approval("run_as1", "s03", "ams.approver", {"summary": "x"},
                                       assigned_sub=MONITOR)
    assert pg_store.get_approval(appr_id)["assigned_sub"] == MONITOR
    legacy = pg_store.create_approval("run_as1", "s04", "ams.approver", {})
    assert pg_store.get_approval(legacy)["assigned_sub"] is None


def test_route_inbox_and_decide_gate_admit_only_the_monitor(pg_store, monkeypatch):
    from services.api import routes_approvals
    from services.api.errors import AppException

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: pg_store)
    _seed_run(pg_store, "run_as2")
    appr_id = pg_store.create_approval("run_as2", "s03", "ams.approver", {},
                                       assigned_sub=MONITOR)
    rows = pg_store.list_approvals(run_id="run_as2")
    assert routes_approvals._only_assigned(rows, P(OTHER)) == []
    kept = routes_approvals._only_assigned(rows, P(MONITOR))
    assert [r["approval_id"] for r in kept] == [appr_id]
    with pytest.raises(AppException) as exc:
        routes_approvals._assert_assigned_approver(pg_store, "run_as2", P(OTHER), appr_id,
                                                   MONITOR)
    assert exc.value.definition.status == 403
    assert routes_approvals._assert_assigned_approver(
        pg_store, "run_as2", P(MONITOR), appr_id, MONITOR) == "assigned_sub"


def test_assignee_migration_is_idempotent(pg_store):
    from services.runtime.migrations.approvals_assignee import apply_postgres

    with pg_store._conn() as c:
        apply_postgres(c)
        apply_postgres(c)
