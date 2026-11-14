"""spec cross-tenant-staff T-2 — the two bugs B asked to fix, reproduced first (G4.3).

Every test here was written BEFORE the fix and asserts the FIXED behaviour; the
red-before evidence (trace commands + output) is in
``docs/_handoff/cross-tenant-staff-stage-1-t2.md`` and the Failure / Root / Why rows in the
spec §Design. No database: the waits, the directory and the grant table are stubbed at the
module seams the production code reads them through, so the tests pin the DECISION logic.

(a) Login / PAT registration in the HOME tenant never clears a wait in another tenant
    (``resume_session_waits`` / ``registered`` looked only at the caller's tenant).
    → ``test_a_login_in_home_refills_and_resumes_the_wait_in_a_granted_tenant``
    → ``test_a_pat_registered_in_home_resumes_the_pat_wait_in_a_granted_tenant``
    guard (green before and after): ``test_a_without_a_grant_the_other_tenant_is_untouched``
(b) Automatic doors authorise a subject without its roles or home tenant
    (``may_run_as_subject`` got ``subject_roles=()`` and ``tenant_id`` = the workflow's).
    → ``test_b_admin_owner_of_an_automatic_firing_keeps_the_admin_bypass``
    → ``test_b_subject_from_another_home_tenant_needs_a_grant``
    → ``test_b_directory_down_is_a_deployment_fault_not_a_silent_pass``
"""
from __future__ import annotations

import asyncio
import base64
import json
import sys
import time
import types

import pytest

HOME, TARGET = "fptshop", "long_chau"
PERSON = "monitor.x"
RUN = "run_lc_1"
WORKER = "wk_lc"


def _jwt(exp: float) -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(exp), 'chain': HOME})}.sig"


LIVE = _jwt(time.time() + 3600)


def _grant(status: str = "active"):
    from services.runtime.workers.cross_tenant_staff import Access, Grant

    g = Grant(id="xts_1", tenant_id=HOME, person_sub=PERSON, target_tenant=TARGET,
              status=status, dept_key="ams", source="lead", granted_by="lead.ams",
              granted_at=None, revoked_by=None, revoked_at=None, revoke_note=None)
    return Access("active" if status == "active" else "revoked", g)


class _Store:
    def _conn(self):
        class _C:
            def __enter__(self):
                return object()

            def __exit__(self, *a):
                return False
        return _C()


@pytest.fixture
def seams(monkeypatch):
    """One parked wait for PERSON in TARGET; grants / vault / signal stubbed."""
    from services.api import routes_sessions, routes_sessions_resume
    from services.runtime import session_resume
    from services.runtime.tools.mcp_person_session import wait_source
    from services.runtime.workers import cross_tenant_staff as xts
    from services.tests._session_vault_double import TestSessionVault

    vault = TestSessionVault()
    state = {"grants": {}, "signalled": [], "cleared": []}
    waits = {TARGET: [
        {"id": "t_session", "run_id": RUN, "step_id": "s_read", "worker_id": WORKER,
         "assignee": PERSON, "source_system": wait_source(item_actor=PERSON)},
        {"id": "t_pat", "run_id": RUN, "step_id": "s_note", "worker_id": WORKER,
         "assignee": PERSON, "source_system": "mcp-pat:jira"}]}

    def pending(store, *, tenant_id, assignee, source_system=None):
        return [w for w in waits.get(tenant_id, []) if w["assignee"] == assignee
                and (source_system is None or w["source_system"] == source_system)]

    async def resolve(store, task_id, *, run_id, resolved_by, session_key=None):
        state["cleared"].append(task_id)
        return True

    async def signal(run_id, *, payload):
        state["signalled"].append(run_id)

    monkeypatch.setattr(session_resume, "pending_login_waits", pending)
    monkeypatch.setattr(session_resume, "resolve_login_wait", resolve)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", signal)
    monkeypatch.setattr(routes_sessions, "_get_vault", lambda: vault)
    monkeypatch.setattr(xts, "target_tenants", lambda conn, *, person_sub: sorted(
        t for (p, t), a in state["grants"].items() if p == person_sub and a.active))
    monkeypatch.setattr(xts, "access", lambda conn, *, person_sub, target_tenant: state[
        "grants"].get((person_sub, target_tenant), xts.Access("none")))
    monkeypatch.setattr(xts, "home_identity", lambda sub: ({"ams.operator"}, HOME))
    state["vault"] = vault
    return state


def test_a_login_in_home_refills_and_resumes_the_wait_in_a_granted_tenant(seams):
    from services.api.routes_sessions_resume import resume_session_waits
    from services.runtime.tools.mcp_user_token import load_actor_token

    seams["grants"][(PERSON, TARGET)] = _grant()
    resumed = asyncio.run(resume_session_waits(_Store(), tenant_id=HOME, actor=PERSON,
                                               token=LIVE))
    assert resumed == [RUN] and seams["cleared"] == ["t_session"]
    assert load_actor_token(seams["vault"], tenant_id=TARGET, run_id=RUN, person=PERSON,
                            worker_id=WORKER) == LIVE  # the slot the parked step reads


def test_a_without_a_grant_the_other_tenant_is_untouched(seams):
    from services.api.routes_sessions_resume import resume_session_waits
    from services.runtime.tools.mcp_user_token import load_actor_token

    assert asyncio.run(resume_session_waits(_Store(), tenant_id=HOME, actor=PERSON,
                                            token=LIVE)) == []
    seams["grants"][(PERSON, TARGET)] = _grant("revoked")
    assert asyncio.run(resume_session_waits(_Store(), tenant_id=HOME, actor=PERSON,
                                            token=LIVE)) == []
    assert seams["cleared"] == [] and seams["signalled"] == []
    assert load_actor_token(seams["vault"], tenant_id=TARGET, run_id=RUN, person=PERSON,
                            worker_id=WORKER) is None


def test_a_pat_registered_in_home_resumes_the_pat_wait_in_a_granted_tenant(seams, monkeypatch):
    from services.api import _mcp_credentials_view as view
    from services.runtime.tools import mcp_person_pat

    seams["grants"][(PERSON, TARGET)] = _grant()
    monkeypatch.setitem(sys.modules, "services.api.app",
                        types.SimpleNamespace(get_store=lambda: _Store()))
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, *, tenant_id, server_key:
                        "jira")
    monkeypatch.setattr(view, "credential_out", lambda row: {"id": row["id"]})
    asyncio.run(view.registered({"id": "mcpc_1", "tenant_id": HOME, "owner_sub": PERSON,
                                 "server_key": "jira"}))
    assert seams["cleared"] == ["t_pat"] and seams["signalled"] == [RUN]


# ── (b) automatic doors ─────────────────────────────────────────────────────

@pytest.fixture
def door(monkeypatch):
    """A worker with a roster in TARGET whose only member is PERSON (user member)."""
    from services.runtime.workers import cross_tenant_staff as xts
    from services.runtime.workers import membership

    state = {"identity": ({"ams.operator"}, TARGET), "grant": xts.Access("none"),
             "member": True}
    monkeypatch.setattr(membership, "principal_unit_refs", lambda t, p, *, tenant_id: ())
    monkeypatch.setattr(membership, "_probe", lambda t, *, worker_id, sub, units: {
        "has_roster": True, "user_member": state["member"] and sub == PERSON,
        "unit_member": False})

    def identity(sub):
        value = state["identity"]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(xts, "home_identity", identity)
    monkeypatch.setattr(xts, "access", lambda conn, *, person_sub, target_tenant:
                        state["grant"])
    return state


ROW = {"id": "wf_lc", "tenant_id": TARGET, "worker_id": WORKER, "visibility": "tenant"}


def test_b_admin_owner_of_an_automatic_firing_keeps_the_admin_bypass(door):
    from services.runtime.workers.membership import may_run_as_subject

    door.update(identity=({"platform.admin"}, TARGET), member=False)
    decision = may_run_as_subject(_Store(), subject_sub="admin.x", workflow_row=ROW)
    assert decision.allowed and decision.via == "admin"  # the HTTP door's rule


def test_b_subject_from_another_home_tenant_needs_a_grant(door):
    from services.runtime.workers.membership import may_run_as_subject

    door["identity"] = ({"ams.operator"}, HOME)
    refused = may_run_as_subject(_Store(), subject_sub=PERSON, workflow_row=ROW)
    assert not refused.allowed and HOME in refused.reason and TARGET in refused.reason
    door["grant"] = _grant()
    assert may_run_as_subject(_Store(), subject_sub=PERSON, workflow_row=ROW).allowed
    door["grant"] = _grant("revoked")
    gone = may_run_as_subject(_Store(), subject_sub=PERSON, workflow_row=ROW)
    assert not gone.allowed and "đã bị gỡ quyền" in gone.reason


def test_b_same_home_tenant_member_is_unchanged(door):
    from services.runtime.workers.membership import may_run_as_subject

    decision = may_run_as_subject(_Store(), subject_sub=PERSON, workflow_row=ROW)
    assert decision.allowed and decision.via == "member_user"


def test_b_directory_down_is_a_deployment_fault_not_a_silent_pass(door):
    from services.runtime.keycloak_client import DirectoryUnavailableError
    from services.runtime.workers.membership import may_run_as_subject

    door["identity"] = DirectoryUnavailableError("keycloak down")
    with pytest.raises(DirectoryUnavailableError):
        may_run_as_subject(_Store(), subject_sub=PERSON, workflow_row=ROW)
