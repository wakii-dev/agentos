"""``item_actor_sso`` — per-item person's own SSO bearer (spec ams-inc-03-1-aegis R-3/R-4,
ADR-0103). Real PostgreSQL clone + real DDL (``seed``), the in-memory vault double. Red when
reverted:
  * no person named           → ``test_no_item_actor_is_a_final_error``
  * no local verdict on exp   → ``test_expired_bearer_is_sent_not_judged`` (#2244 R-1),
                                ``test_absent_bearer_is_dialled_without_one``
  * the gateway's 401 waits   → ``test_gateway_401_on_a_sent_bearer_waits_for_that_person``
    for THAT person (R-2)
  * refill only by that person→ ``test_that_person_signing_in_refills_their_slot``,
                                ``test_another_person_signing_in_refills_nothing``
  * park on the ACTOR's slot  → ``test_park_waits_on_the_actor_slot_and_only_that_person_refills``
  * L0 reads only             → ``test_non_l0_tool_is_refused_by_policy``
  * 401 / 403 at the gateway  → ``test_gateway_401_is_a_session_wait_403_the_r4_sentence``
  * #3070 the wait records WHY → ``test_park_records_which_sign_in_clears_the_wait``,
                                ``test_a_403_with_its_own_reason_is_not_a_sign_in_wait``
  * #3070 a reload (live bearer) leaves a company-sign-in wait parked, a bearer wait
    resumes as before         → ``test_reload_does_not_resume_a_company_sign_in_wait``,
                                ``test_reload_still_resumes_a_bearer_wait``,
                                ``test_reload_clears_only_the_bearer_wait_of_the_same_slot``
  * #3070 a new company sign-in resumes it, once
                              → ``test_company_sign_in_resumes_the_wait_exactly_once``
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import replace

import pytest

from services.runtime import directory_subject, session_resume
from services.runtime.tools import http_gateway, mcp_client_hub, mcp_policy, mcp_wire
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_gateway_deny import GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED
from services.runtime.tools.mcp_item_actor_sso import (
    BEARER_SENT,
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
    # refresh off unless a test turns it on (#2207): the run-slot path stays the baseline
    monkeypatch.delenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", raising=False)
    monkeypatch.delenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET", raising=False)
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


def _sent(local: str) -> float:
    return BEARER_SENT.labels(local)._value.get()  # noqa: SLF001 - prometheus test read


def test_absent_bearer_is_dialled_without_one(db, vault):  # noqa: F811
    """#2244 OQ-1 (B): no token at all is still the gateway's call to refuse."""
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=OTHER, token=LIVE,
                      worker_id=WORKER)  # another person's slot is never read
    before = _sent("none")
    identity = _identity(db, vault)
    assert (identity.kind, identity.sub, identity.token) == ("user", MONITOR, "")
    assert _sent("none") == before + 1


def test_expired_bearer_is_sent_not_judged(db, vault):  # noqa: F811
    """Red when ``item_actor_sso_identity`` judges ``exp`` itself again (#2244 R-1): the
    gateway accepts a token to ``exp + 15 s`` and exchanges it for the company SSO token."""
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=DEAD,
                      worker_id=WORKER)
    before = _sent("stale")
    assert _identity(db, vault).token == DEAD
    assert _sent("stale") == before + 1


@pytest.fixture
def gateway(monkeypatch):
    """The wire answers like aegis refusing the bearer (401); records what was sent."""
    sent: list[dict] = []

    async def _post_once(endpoint, body, headers, *, timeout_s):
        sent.append(dict(headers))
        return http_gateway.HttpFetchResult(status_code=401, content_type="application/json",
                                            body=b'{"error":"unauthorized"}')

    # ``mcp_wire`` is the gateway path; the code default ``AGENTOS_MCP_TRANSPORT`` is
    # ``legacy_http`` (config_integrations.get_mcp_transport), which dials the row's own URL
    # instead — pin the switch as the sibling suites do (test_mcp_credentials_call).
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return sent


@pytest.mark.parametrize("slot", [DEAD, None], ids=["stale-bearer", "no-bearer"])
@pytest.mark.asyncio
async def test_gateway_401_on_a_sent_bearer_waits_for_that_person(
        db, vault, gateway, slot):  # noqa: F811
    """#2244 R-2 through the hub: the call goes out (with the stale bearer, or with no
    Authorization at all) and only the gateway's 401 parks the step on THAT person."""
    if slot:
        store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=slot,
                          worker_id=WORKER)
    with pytest.raises(PersonSessionExpired) as caught:
        await mcp_client_hub.call_tool(
            db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={"q": "x"},
            vault=vault, run_id=RUN, usage_id="s_read", worker_id=WORKER,
            item_actor_sub=MONITOR)
    assert len(gateway) == 1  # dialled once: the gateway decided, not a local guess
    assert gateway[0].get("Authorization") == (f"Bearer {slot}" if slot else None)
    assert caught.value.person == MONITOR and caught.value.item_actor
    assert caught.value.source == f"mcp-session:actor:{MONITOR}" == wait_source(
        item_actor=MONITOR)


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

    # no slot yet for the Monitor: the gateway's 401 is what the step parks on (#2244)
    refused = refused_for_item_actor(
        McpCallError("x", reason="auth", code=GATEWAY_UNAUTHENTICATED), db, _policy(db),
        _identity(db, vault))
    with pytest.raises(AwaitingLoginError):
        await park_if_person_wait(refused, pg_store, run_id=RUN, tenant_id=TENANT,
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


# ── #2207: the bearer minted from the person's SSO refresh token ──────────────────────────

def _refresh_on(monkeypatch, answer) -> list[dict]:
    """Configure the refresh client and stub Keycloak behind the ONE outbound door."""
    from services.runtime.tools import http_gateway
    from services.runtime.tools import mcp_actor_token_refresh as refresh
    from services.runtime.tools.http_gateway import HttpFetchResult

    monkeypatch.setenv("AGENTOS_KEYCLOAK_INTERNAL_URL", "http://kc.test/realms/ain-dev")
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID", "agentos-bff")
    monkeypatch.setenv("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET", "test-secret-not-real")
    monkeypatch.setattr(refresh, "RETRY_BASE_DELAY_S", 0.0)
    calls: list[dict] = []

    async def fake_fetch(client, method, url, *, data=None, **_kw):
        calls.append(dict(data or {}))
        status, body = answer
        return HttpFetchResult(status_code=status, body=json.dumps(body).encode())

    monkeypatch.setattr(http_gateway, "fetch", fake_fetch)
    return calls


def _store_refresh(vault, person: str = MONITOR) -> None:  # noqa: F811
    from services.runtime.tools.mcp_actor_token_refresh import store_refresh_token

    store_refresh_token(vault, tenant_id=TENANT, person=person,
                        refresh_token=_jwt(time.time() + 1800))


def test_refreshed_bearer_is_used_without_any_run_slot(db, vault, monkeypatch):  # noqa: F811
    """Red when ``item_actor_sso_identity`` reads only the per-run slot: the Monitor whose
    5-minute token died would wait for a sign-in although the SSO session is alive."""
    calls = _refresh_on(monkeypatch, (200, {"access_token": LIVE, "expires_in": 300}))
    _store_refresh(vault)

    identity = _identity(db, vault)
    assert (identity.kind, identity.sub, identity.token) == ("user", MONITOR, LIVE)
    assert len(calls) == 1 and calls[0]["grant_type"] == "refresh_token"


def test_refreshed_bearer_wins_over_a_dead_run_slot(db, vault, monkeypatch):  # noqa: F811
    _refresh_on(monkeypatch, (200, {"access_token": LIVE, "expires_in": 300}))
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=DEAD,
                      worker_id=WORKER)
    _store_refresh(vault)

    assert _identity(db, vault).token == LIVE


def test_another_persons_refresh_token_is_never_used(db, vault, monkeypatch):  # noqa: F811
    calls = _refresh_on(monkeypatch, (200, {"access_token": LIVE, "expires_in": 300}))
    _store_refresh(vault, person=OTHER)

    identity = _identity(db, vault)
    assert (identity.sub, identity.token) == (MONITOR, "") and calls == []


def test_ended_sso_session_leaves_the_verdict_to_the_gateway(db, vault, monkeypatch):  # noqa: F811
    """``invalid_grant`` drops the slot; the dead run-slot token is still sent (#2244) and
    the gateway's refusal is what parks the step (``test_gateway_401_on_a_sent_bearer…``)."""
    _refresh_on(monkeypatch, (400, {"error": "invalid_grant"}))
    _store_refresh(vault)
    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=DEAD,
                      worker_id=WORKER)

    assert _identity(db, vault).token == DEAD


def test_keycloak_down_uses_a_live_run_slot_else_is_retryable(db, vault, monkeypatch):  # noqa: F811
    """An outage is never a sign-in wait: a live run slot still serves; without one the
    step fails retryable (``timeout``), not ``PersonSessionExpired``."""
    _refresh_on(monkeypatch, (503, {}))
    _store_refresh(vault)

    with pytest.raises(McpCallError) as caught:
        _identity(db, vault)
    assert not isinstance(caught.value, PersonSessionExpired)
    assert caught.value.reason == "timeout" and caught.value.retryable

    store_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR, token=LIVE,
                      worker_id=WORKER)
    assert _identity(db, vault).token == LIVE


def test_relogin_sentence_asks_for_a_sign_in_not_a_sign_out(db):
    from services.runtime.tools.mcp_person_session import LOGIN_PATH

    policy, who = _policy(db), CallIdentity(kind="user", sub=MONITOR, token=LIVE)
    refused = McpCallError("x", reason="auth", code=GATEWAY_FORBIDDEN,
                           gateway_reason="token exchange failed")
    expired = refused_for_item_actor(refused, db, policy, who)
    assert isinstance(expired, PersonSessionExpired) and expired.person == MONITOR
    text = str(expired)
    assert "đăng xuất" not in text.lower()
    assert "đăng nhập lại" in text and "tài khoản công ty" in text and LOGIN_PATH in text


# ── #3070: WHY the step parked decides which sign-in resumes it ───────────────────────────

#: The one reason aegis authz-svc gives when it could not use the person's company sign-in
#: (``mcp_gateway_deny.UNUSABLE_SIGN_IN_REASONS``; dev EKS 2026-12-11 audit of the #3070 run).
UNUSABLE = "token exchange failed"
ACTOR_SLOT = f"mcp-session:actor:{MONITOR}"


def _refuse(monkeypatch, status: int, reason: str | None = None) -> None:
    """The wire answers as the gateway refuses: 401 (the bearer), or 403 with authz-svc's
    reason ONLY in ``x-authz-reason`` and the generic ``{"error":"forbidden"}`` body — the
    shape ``mcp_gateway_deny.gateway_reason`` parses (header first), never a pre-built
    ``McpCallError``."""
    async def _post_once(endpoint, body, headers, *, timeout_s):
        return http_gateway.HttpFetchResult(
            status_code=status, content_type="application/json",
            body=b'{"error":"forbidden"}' if status == 403 else b'{"error":"unauthorized"}',
            headers={"x-authz-reason": reason} if reason else {})

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)


async def _call_refused(db, vault):  # noqa: F811
    with pytest.raises(McpCallError) as caught:
        await mcp_client_hub.call_tool(
            db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={"q": "x"},
            vault=vault, run_id=RUN, usage_id="s_read", worker_id=WORKER,
            item_actor_sub=MONITOR)
    db.rollback()
    return caught.value


async def _park_refused(pg_store, db, vault, monkeypatch, status: int,  # noqa: F811
                        reason: str | None = None, step_id: str = "s_read"):
    """Hub call refused by the gateway → the REAL park path (``park_if_person_wait``)."""
    from services.runtime.operations.base import AwaitingLoginError
    from services.runtime.tools.mcp_person_pat import park_if_person_wait

    _refuse(monkeypatch, status, reason)
    refused = await _call_refused(db, vault)
    assert isinstance(refused, PersonSessionExpired), refused
    with pytest.raises(AwaitingLoginError):
        await park_if_person_wait(refused, pg_store, run_id=RUN, tenant_id=TENANT,
                                  step_id=step_id, worker_id=WORKER)
    return refused


def _pending(pg_store) -> list[tuple]:
    from services.runtime.session_resume import pending_login_waits

    return [(w["step_id"], w["source_system"], w["wait_cause"]) for w in pending_login_waits(
        pg_store, tenant_id=TENANT, assignee=MONITOR)]


def _run_status(pg_store) -> str:
    with pg_store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return pg_store._fetchone(  # noqa: SLF001
            conn, "SELECT status FROM runs WHERE run_id = ?", (RUN,))["status"]


@pytest.fixture
def signals(monkeypatch, pg_store, vault):  # noqa: F811
    from services.api import routes_sessions, routes_sessions_resume

    sent: list[str] = []

    async def _signal(run_id, *, payload):
        sent.append(run_id)

    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", _signal)
    return sent


@pytest.mark.parametrize(("status", "reason", "cause", "column"), [
    (401, None, "bearer", None), (403, UNUSABLE, "broker_token", "broker_token")],
    ids=["401-bearer", "403-company-sign-in"])
@pytest.mark.asyncio
async def test_park_records_which_sign_in_clears_the_wait(
        pg_store, db, vault, monkeypatch, status, reason, cause, column):  # noqa: F811
    """Red when the park drops the cause: every wait would read as ``bearer`` and a Portal
    reload would resume (and burn) the wait of a stale company sign-in again."""
    refused = await _park_refused(pg_store, db, vault, monkeypatch, status, reason)
    assert (refused.cause, refused.source) == (cause, ACTOR_SLOT)
    assert _pending(pg_store) == [("s_read", ACTOR_SLOT, column)]  # slot key unchanged
    with pg_store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        rows = pg_store._fetchall(  # noqa: SLF001
            conn, "SELECT payload_json FROM audit_events WHERE run_id = ? "
                  "AND event_type = 'run.awaiting_login'", (RUN,))
    payloads = [json.loads(r["payload_json"]) if isinstance(r["payload_json"], str)
                else r["payload_json"] for r in rows]
    # the park writes one row per writer (status line + the wait itself): the wait's row
    parked = [p for p in payloads if "source_system" in p]
    assert [(p["wait_cause"], p["source_system"]) for p in parked] == [(column, ACTOR_SLOT)]


@pytest.mark.parametrize("reason", [
    f"{UNUSABLE}: client_pat_missing: x-upstream-token", "UC-LC-001 not allowed on tools x",
    None], ids=["exchange-with-own-reason", "grant-denial", "no-reason"])
@pytest.mark.asyncio
async def test_a_403_with_its_own_reason_is_not_a_sign_in_wait(
        db, vault, monkeypatch, reason):  # noqa: F811
    """The fake is as strict as the real parse: only the WHOLE reason is a sign-in wait."""
    _refuse(monkeypatch, 403, reason)
    refused = await _call_refused(db, vault)
    assert not isinstance(refused, PersonSessionExpired)
    assert getattr(refused, "final", False) and refused.reason == "not_permitted"


@pytest.mark.asyncio
async def test_reload_does_not_resume_a_company_sign_in_wait(
        pg_store, db, vault, monkeypatch, signals):  # noqa: F811
    """#3070 as measured: every ``GET /auth/me`` (a Portal reload) resumed the run, the step
    read the same SSO session, failed the same way and used up ``MAX_LOGIN_WAITS``. Red when
    ``refill_waits`` refills a ``broker_token`` wait from a mere live bearer."""
    from services.api.routes_sessions_resume import resume_session_waits

    await _park_refused(pg_store, db, vault, monkeypatch, 403, UNUSABLE)
    for _ in range(3):  # three reloads: nothing moves
        assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=MONITOR,
                                          token=LIVE) == []
    assert signals == [] and _run_status(pg_store) == "awaiting_login"
    assert _pending(pg_store) == [("s_read", ACTOR_SLOT, "broker_token")]
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR,
                            worker_id=WORKER) is None  # the per-run slot is untouched
    with pg_store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        assert pg_store._fetchone(  # noqa: SLF001
            conn, "SELECT 1 AS x FROM audit_events WHERE run_id = ? "
                  "AND event_type = 'run.login_resolved'", (RUN,)) is None


@pytest.mark.asyncio
async def test_reload_still_resumes_a_bearer_wait(
        pg_store, db, vault, monkeypatch, signals):  # noqa: F811
    """Regression guard: a 401 wait (the AgentOS bearer died) behaves exactly as before."""
    from services.api.routes_sessions_resume import resume_session_waits

    await _park_refused(pg_store, db, vault, monkeypatch, 401)
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=OTHER,
                                      token=LIVE) == []
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=MONITOR,
                                      token=LIVE) == [RUN]
    assert signals == [RUN] and _run_status(pg_store) == "running"
    assert _pending(pg_store) == []
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR,
                            worker_id=WORKER) == LIVE


@pytest.mark.asyncio
async def test_reload_clears_only_the_bearer_wait_of_the_same_slot(
        pg_store, db, vault, monkeypatch, signals):  # noqa: F811
    """Two steps wait on the SAME actor slot for different causes. Red when the resume
    matches on ``source_system`` alone: the bearer's resume would also clear the wait that
    needs a new company sign-in."""
    from services.api.routes_sessions_resume import resume_session_waits

    await _park_refused(pg_store, db, vault, monkeypatch, 403, UNUSABLE)
    await _park_refused(pg_store, db, vault, monkeypatch, 401, step_id="s_other")
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=MONITOR,
                                      token=LIVE) == [RUN]
    assert signals == [RUN]
    assert _pending(pg_store) == [("s_read", ACTOR_SLOT, "broker_token")]


@pytest.mark.asyncio
async def test_company_sign_in_resumes_the_wait_exactly_once(
        pg_store, db, vault, monkeypatch, signals):  # noqa: F811
    """The refresh-token handoff's resume, on real rows: only the named person, only
    ``broker_token`` waits (a bearer wait is ``/auth/me``'s), and only once."""
    from services.api.routes_sessions_resume import resume_company_sign_in_waits

    new_rt = _jwt(time.time() + 1800)
    await _park_refused(pg_store, db, vault, monkeypatch, 403, UNUSABLE)
    await _park_refused(pg_store, db, vault, monkeypatch, 401, step_id="s_other")
    assert await resume_company_sign_in_waits(
        pg_store, tenant_id=TENANT, actor=OTHER, token=LIVE, refresh_token=new_rt) == []
    assert await resume_company_sign_in_waits(
        pg_store, tenant_id=TENANT, actor=MONITOR, token=LIVE, refresh_token=new_rt) == [RUN]
    assert signals == [RUN] and _run_status(pg_store) == "running"
    assert _pending(pg_store) == [("s_other", ACTOR_SLOT, None)]
    assert load_actor_token(vault, tenant_id=TENANT, run_id=RUN, person=MONITOR,
                            worker_id=WORKER) == LIVE
    assert await resume_company_sign_in_waits(
        pg_store, tenant_id=TENANT, actor=MONITOR, token=LIVE, refresh_token=new_rt) == []
    assert signals == [RUN]
