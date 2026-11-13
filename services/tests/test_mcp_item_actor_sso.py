"""``item_actor_sso`` — per-item person's own SSO bearer (spec ams-inc-03-1-aegis R-3/R-4,
ADR-0103). Real PostgreSQL clone + real DDL (``seed``), the in-memory vault double. Red when
reverted:
  * no person named           → ``test_no_item_actor_is_a_final_error``
  * no / expired session      → ``test_absent_session_waits_for_that_person``,
                                ``test_expired_session_waits_for_that_person``
  * refill only by that person→ ``test_that_person_signing_in_refills_their_slot``,
                                ``test_another_person_signing_in_refills_nothing``
  * park on the ACTOR's slot  → ``test_park_waits_on_the_actor_slot_and_only_that_person_refills``
  * L0 reads only             → ``test_non_l0_tool_is_refused_by_policy``
  * 401 / 403 at the gateway  → ``test_gateway_401_is_a_session_wait_403_the_r4_sentence``
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import replace

import pytest

from services.runtime import directory_subject, session_resume
from services.runtime.tools import mcp_policy
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_gateway_deny import GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED
from services.runtime.tools.mcp_item_actor_sso import (
    ITEM_ACTOR_SSO,
    item_actor_sso_identity,
    refused_for_item_actor,
)
from services.runtime.tools.mcp_person_session import (
    PersonSessionExpired,
    refill_waits,
    wait_source,
)
from services.runtime.tools.mcp_user_token import load_actor_token, store_actor_token

from ._mcp_credentials_support import RUN, SERVER, TENANT, WORKER, seed
from ._mcp_credentials_support import vault  # noqa: F401 - pytest fixture

MONITOR = "monitor.sub"
OTHER = "someone.else"


def _jwt(exp: float) -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(exp), 'sub': 'x'})}.sig"


LIVE, DEAD = _jwt(time.time() + 3600), _jwt(time.time() - 60)


@pytest.fixture
def db(pg_conn, monkeypatch):
    seed(pg_conn, strategy=ITEM_ACTOR_SSO)
    monkeypatch.setattr(directory_subject, "subject_of", lambda ref: ref)
    return pg_conn


def _policy(conn):
    mcp_policy.invalidate_policy_cache()
    return mcp_policy.resolve_tool_policy(conn, tenant_id=TENANT, server_key=SERVER,
                                          tool_name="search")


def _usage(person: str | None = MONITOR) -> dict:
    return {"run_id": RUN, "usage_id": "s_read", "item_actor_sub": person}


def _identity(db, vault, person: str | None = MONITOR, policy=None):  # noqa: F811
    return item_actor_sso_identity(policy or _policy(db), vault=vault, worker_id=WORKER,
                                   conn=db, usage=_usage(person))


def test_no_item_actor_is_a_final_error(db, vault):  # noqa: F811
    with pytest.raises(McpCallError) as caught:
        _identity(db, vault, person="")
    assert getattr(caught.value, "final", False)
    assert "người đứng tên" in str(caught.value) and f"{SERVER}.search" in str(caught.value)


def test_absent_session_waits_for_that_person(db, vault):  # noqa: F811
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=OTHER, token=LIVE,
                      worker_id=WORKER)  # another person's slot is never read
    with pytest.raises(PersonSessionExpired) as caught:
        _identity(db, vault)
    assert caught.value.person == MONITOR and caught.value.item_actor
    assert caught.value.source == f"mcp-session:actor:{MONITOR}" == wait_source(
        item_actor=MONITOR)


def test_expired_session_waits_for_that_person(db, vault):  # noqa: F811
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=DEAD,
                      worker_id=WORKER)
    with pytest.raises(PersonSessionExpired) as caught:
        _identity(db, vault)
    assert caught.value.person == MONITOR


def _waits(monkeypatch, assignee: str) -> None:
    rows = [{"id": "t1", "run_id": RUN, "step_id": "s_read", "worker_id": WORKER,
             "assignee": assignee, "source_system": wait_source(item_actor=MONITOR)}]
    monkeypatch.setattr(session_resume, "pending_login_waits",
                        lambda store, *, tenant_id, assignee: [
                            r for r in rows if r["assignee"] == assignee])


def test_that_person_signing_in_refills_their_slot(db, vault, monkeypatch):  # noqa: F811
    _waits(monkeypatch, MONITOR)
    assert refill_waits(None, db, vault, tenant_id=TENANT, person=MONITOR,
                        token=LIVE) == [f"mcp-session:actor:{MONITOR}"]
    identity = _identity(db, vault)  # the resumed step reads it
    assert (identity.kind, identity.sub, identity.token) == ("user", MONITOR, LIVE)


def test_another_person_signing_in_refills_nothing(db, vault, monkeypatch):  # noqa: F811
    _waits(monkeypatch, MONITOR)
    assert refill_waits(None, db, vault, tenant_id=TENANT, person=OTHER, token=LIVE) == []
    # even a wait wrongly assigned to OTHER cannot fill MONITOR's slot
    _waits(monkeypatch, OTHER)
    assert refill_waits(None, db, vault, tenant_id=TENANT, person=OTHER, token=LIVE) == []
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR,
                            worker_id=WORKER) is None
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=OTHER,
                            worker_id=WORKER) is None


def test_non_l0_tool_is_refused_by_policy(db, vault):  # noqa: F811
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=LIVE,
                      worker_id=WORKER)
    for policy in (replace(_policy(db), delegation_level="L2"),
                   replace(_policy(db), effects="write")):
        with pytest.raises(McpCallError) as caught:
            _identity(db, vault, policy=policy)
        assert caught.value.reason == "policy"


def test_gateway_401_is_a_session_wait_403_the_r4_sentence(db, vault):  # noqa: F811
    policy, who = _policy(db), CallIdentity(kind="user", sub=MONITOR, token=LIVE)
    expired = refused_for_item_actor(
        McpCallError("x", reason="auth", code=GATEWAY_UNAUTHENTICATED), db, policy, who)
    assert isinstance(expired, PersonSessionExpired) and expired.person == MONITOR
    denied = refused_for_item_actor(
        McpCallError("x", reason="auth", code=GATEWAY_FORBIDDEN), db, policy, who)
    assert getattr(denied, "final", False) and denied.reason == "not_permitted"
    assert str(denied) == (f"Monitor {MONITOR} không có quyền xem đơn trên Tracker. "
                           "Nhờ cấp quyền hoặc đổi Monitor cho ticket.")
    other = McpCallError("x", reason="auth", code=GATEWAY_FORBIDDEN)  # other strategy: as-is
    assert refused_for_item_actor(other, db, replace(policy, token_strategy="user"),
                                  who) is other


# ── through the real park path: park → wait names the actor → only they refill ──

def _login_task(pg_store) -> dict:
    with pg_store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return dict(pg_store._fetchone(  # noqa: SLF001
            conn, "SELECT assignee, source_system, step_id, status FROM human_tasks "
                  "WHERE run_id = ? ORDER BY created_at DESC LIMIT 1", (RUN,)))


@pytest.mark.asyncio
async def test_park_waits_on_the_actor_slot_and_only_that_person_refills(
        pg_store, db, vault):  # noqa: F811
    """Red when ``park_if_person_wait`` derives the source from the runner/approver slot
    instead of ``exc.source``: the wait would read ``mcp-session`` (the RUNNER's slot), the
    Monitor's sign-in would refill the runner slot, and the resumed step would wait again."""
    from services.runtime.operations.base import AwaitingLoginError
    from services.runtime.tools.mcp_person_pat import park_if_person_wait

    with pytest.raises(PersonSessionExpired) as caught:  # no slot yet for the Monitor
        _identity(db, vault)
    with pytest.raises(AwaitingLoginError):
        await park_if_person_wait(caught.value, pg_store, run_id=RUN, tenant_id=TENANT,
                                  step_id="s_read", worker_id=WORKER)
    task = _login_task(pg_store)
    assert (task["assignee"], task["source_system"], task["step_id"], task["status"]) == (
        MONITOR, f"mcp-session:actor:{MONITOR}", "s_read", "pending")

    # somebody else signing in (even with a live token) refills nothing
    assert refill_waits(pg_store, db, vault, tenant_id=TENANT, person=OTHER,
                        token=LIVE) == []
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR,
                            worker_id=WORKER) is None

    # the Monitor signs in: their slot is refilled and the resumed step reads it
    assert refill_waits(pg_store, db, vault, tenant_id=TENANT, person=MONITOR,
                        token=LIVE) == [f"mcp-session:actor:{MONITOR}"]
    identity = _identity(db, vault)
    assert (identity.kind, identity.sub, identity.token) == ("user", MONITOR, LIVE)
