"""Run access isolation (security fix — cross-user run history/download leak).

A run is accessible only to its INITIATOR (owner) — except admin (all, cross-tenant)
and an approver-class role (review/approve a run it did not start, within its tenant).
A co-tenant peer must NOT see/open/download another user's run.
"""
from __future__ import annotations

from types import SimpleNamespace

from services.api.routes_runs_views import _run_owner_access


def _p(username, tenant, roles=(), is_admin=False):
    return SimpleNamespace(username=username, tenant_id=tenant, roles=list(roles), is_admin=is_admin)


def _run(initiator, chain="fptshop"):
    return {"initiator": initiator, "inputs_json": {"chain": chain}}


class TestRunOwnerAccess:
    def test_owner_can_access_own_run(self):
        assert _run_owner_access(_run("alice"), _p("alice", "fptshop")) is True

    def test_co_tenant_peer_cannot_access_others_run(self):
        # THE LEAK: bob (same tenant, non-admin, not approver) must NOT see alice's run.
        assert _run_owner_access(_run("alice"), _p("bob", "fptshop")) is False

    def test_admin_sees_any_run_cross_tenant(self):
        admin = _p("admin.platform", "long_chau", roles=["platform.admin"], is_admin=True)
        assert _run_owner_access(_run("alice", chain="fptshop"), admin) is True

    def test_approver_can_access_co_tenant_run_for_review(self):
        approver = _p("carol", "fptshop", roles=["finance.approver"])
        assert _run_owner_access(_run("alice", chain="fptshop"), approver) is True

    def test_auditor_can_access_co_tenant_run_for_audit(self):
        auditor = _p("dave", "fptshop", roles=["finance.auditor"])
        assert _run_owner_access(_run("alice", chain="fptshop"), auditor) is True

    def test_approver_cannot_access_other_tenant_run(self):
        approver = _p("carol", "fptshop", roles=["finance.approver"])
        assert _run_owner_access(_run("alice", chain="long_chau"), approver) is False

    def test_foreign_tenant_peer_denied_even_if_same_username(self):
        # tenant boundary is the outer guard (defense in depth)
        assert _run_owner_access(_run("alice", chain="long_chau"), _p("alice", "fptshop")) is False

    def test_legacy_run_no_chain_still_owner_scoped_for_non_admin(self):
        # legacy run (no chain) is NO LONGER visible to everyone: only its owner / admin.
        legacy = {"initiator": "alice", "inputs_json": {}}
        assert _run_owner_access(legacy, _p("alice", "fptshop")) is True
        assert _run_owner_access(legacy, _p("bob", "fptshop")) is False


def test_factory_trigger_runs_belong_to_the_workflow_owner():
    """E2E-1 (kind): a ticket poll / handoff starts the run for the workflow owner, so
    the owner — not a person called 'ticket_poll' — owns it (detail, list, notify)."""
    from services.runtime.activities import handoff
    from services.runtime.run_owner import is_person_initiator, run_owner
    from services.runtime.triggers import ticket_poll

    for initiator in (ticket_poll.INITIATOR, handoff.INITIATOR):
        run = {"initiator": initiator, "workflow_id": "wf_x"}
        assert not is_person_initiator(run)
        assert run_owner(run, {"owner_sub": "finance.lead"}) == "finance.lead"


def test_the_holder_of_an_approval_role_of_the_run_may_open_it(pg_store, monkeypatch):
    """E2E-4 (kind): wf_hr_07's QHLĐ step is decided by ``hr.lead`` — not an ``*.approver``
    role — and the decide route answered 403 "run belongs to another user"."""
    from services.api import routes_runs_views as views

    monkeypatch.setattr(views, "_get_store", lambda: pg_store)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status) "
                             "VALUES ('wf_hr_x', 'fptshop', 'x', 'published')")
    run_id = pg_store.create_run("wf_hr_x", "1", {"chain": "fptshop"}, "default",
                                 initiator="hr.operator")
    pg_store.create_approval(run_id, "s05_approval", "hr.lead", {})
    run = {**pg_store.get_run(run_id), "initiator": "hr.operator"}
    assert views._run_owner_access(run, _p("lan", "fptshop", roles=["hr.lead"])) is True
    assert views._run_owner_access(run, _p("minh", "fptshop", roles=["hr.operator"])) is False
    assert views._run_owner_access(run, _p("lan", "long_chau", roles=["hr.lead"])) is False
