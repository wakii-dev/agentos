"""spec cross-tenant-staff T-4 — resume across tenants + waking the waits of a revoked grant.

Pure (waits, grants, signal stubbed at the module seams the code reads them through).
The red-before-fix reproduction of bug (a) lives in ``test_cross_tenant_staff_regressions``.
Red when reverted:
  * revoke leaves the run parked     → ``test_wake_revoked_waits_wakes_only_that_persons_waits``
  * refill without a grant re-check  → ``test_refill_in_another_tenant_rechecks_the_grant``
"""
from __future__ import annotations

import asyncio
import base64
import json
import time

import pytest

HOME, TARGET = "fptshop", "long_chau"
PERSON, OTHER, LEAD = "monitor.x", "someone.else", "lead.ams"


def _jwt() -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(time.time()) + 3600})}.sig"


@pytest.fixture
def waits(monkeypatch):
    from services.api import routes_sessions_resume
    from services.runtime import session_resume

    rows = {TARGET: [
        {"id": "t1", "run_id": "r1", "assignee": PERSON, "source_system": "mcp-pat:jira"},
        {"id": "t2", "run_id": "r1", "assignee": OTHER, "source_system": "mcp-pat:jira"},
        {"id": "t3", "run_id": "r2", "assignee": PERSON,
         "source_system": f"mcp-session:actor:{PERSON}"}],
        HOME: [{"id": "t9", "run_id": "r9", "assignee": PERSON, "source_system": "x"}]}
    state = {"cleared": [], "signalled": []}

    def pending(store, *, tenant_id, assignee, source_system=None):
        return [w for w in rows.get(tenant_id, []) if w["assignee"] == assignee]

    async def resolve(store, task_id, *, run_id, resolved_by, session_key=None):
        state["cleared"].append((task_id, resolved_by))
        return True

    async def signal(run_id, *, payload):
        state["signalled"].append((run_id, payload["status"]))

    monkeypatch.setattr(session_resume, "pending_login_waits", pending)
    monkeypatch.setattr(session_resume, "resolve_login_wait", resolve)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", signal)
    return state


def test_wake_revoked_waits_wakes_only_that_persons_waits(waits):
    from services.api.routes_sessions_resume import wake_revoked_waits

    woken = asyncio.run(wake_revoked_waits(None, tenant_id=TARGET, person=PERSON,
                                           revoked_by=LEAD))
    assert woken == ["r1", "r2"]
    assert waits["cleared"] == [("t1", LEAD), ("t3", LEAD)]  # OTHER's t2 untouched
    assert [s for _r, s in waits["signalled"]] == ["session_ready", "session_ready"]


def test_wake_revoked_waits_one_stuck_run_does_not_block_the_rest(waits, monkeypatch):
    from services.api import routes_sessions_resume
    from services.api.routes_sessions_resume import wake_revoked_waits

    async def flaky(run_id, *, payload):
        if run_id == "r1":
            raise RuntimeError("temporal down")
        waits["signalled"].append((run_id, payload["status"]))

    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", flaky)
    assert asyncio.run(wake_revoked_waits(None, tenant_id=TARGET, person=PERSON,
                                          revoked_by=LEAD)) == ["r2"]


def test_refill_in_another_tenant_rechecks_the_grant(monkeypatch):
    from services.runtime import session_resume
    from services.runtime.tools.mcp_person_session import refill_waits
    from services.runtime.workers import cross_tenant_staff as xts
    from services.tests._session_vault_double import TestSessionVault

    monkeypatch.setattr(session_resume, "pending_login_waits", lambda store, *, tenant_id,
                        assignee: [{"id": "t3", "run_id": "r2", "worker_id": "wk",
                                    "assignee": PERSON,
                                    "source_system": f"mcp-session:actor:{PERSON}"}])
    state = {"access": xts.Access("none")}
    monkeypatch.setattr(xts, "access", lambda conn, **kw: state["access"])
    vault, token = TestSessionVault(), _jwt()
    assert refill_waits(None, None, vault, tenant_id=TARGET, person=PERSON, token=token,
                        home_tenant=HOME) == []
    state["access"] = xts.Access("active", None)
    assert refill_waits(None, None, vault, tenant_id=TARGET, person=PERSON, token=token,
                        home_tenant=HOME) == [f"mcp-session:actor:{PERSON}"]
    state["access"] = xts.Access("none")  # same tenant as the sign-in: no grant needed
    assert refill_waits(None, None, vault, tenant_id=TARGET, person=PERSON, token=token,
                        home_tenant=TARGET) == [f"mcp-session:actor:{PERSON}"]
