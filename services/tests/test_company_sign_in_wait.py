"""#3310 — a run whose company sign-in ran out waits, and a new sign-in (Cowork or Portal)
resumes it from the step that stopped. Real PostgreSQL clone, the real activity, hub, park
and resume; only the wire answer and the Temporal signal are stubbed. The gateway answers as
measured on CI (run_0adf211700974fbd): 403, ``x-authz-reason: token exchange failed:
lc_sso_expired``. Red when reverted:
  * the run waits, not fails      → ``test_an_expired_company_sign_in_parks_the_run``
  * in a loop too                 → ``test_a_loop_item_parks_the_run`` / a loop that reads its
                                    item errors keeps them → ``test_a_loop_that_reads_...``
  * doors without a run unchanged → ``test_the_hub_still_answers_a_final_refusal``
  * Cowork's sign-in resumes      → ``test_cowork_sign_in_resumes_every_waiting_run_once``
  * only that person, company,    → ``test_who_and_what_does_not_resume``
    and waits older than it       → ``test_a_wait_that_began_after_the_sign_in_stays``
  * an approver's old session     → ``test_the_refused_stored_sign_in_is_dropped_...``
  * a dead bearer (401) waits too → ``test_a_bearer_the_gateway_refuses_parks_the_run``
  * Temporal does not retry a wait→ ``test_a_parked_step_is_not_retried``
"""
from __future__ import annotations

import base64
import json
import time
from types import SimpleNamespace

import pytest

from services.runtime import directory_subject
from services.runtime.activities import mcp_call as activity
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_resume import park_login_wait, pending_login_waits
from services.runtime.tools import (
    http_gateway, mcp_actor_token_refresh as refresh, mcp_client_hub, mcp_policy, mcp_wire,
)
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_person_session import BROKER_TOKEN_CAUSE, wait_source
from services.runtime.tools.mcp_user_token import load_user_token

from ._mcp_credentials_support import REQUESTER, RUN, SERVER, TENANT, WORKER, WORKFLOW, mcp_step
from ._mcp_credentials_support import seed
from ._mcp_credentials_support import vault  # noqa: F401 - pytest fixture

EXPIRED = "token exchange failed: lc_sso_expired"
LOOP = {**mcp_step("s_loop", "search", "tracker-search"), "for_each": {"over": "${x.rows}"}}
TOLERANT = {**mcp_step("s_soft", "search", "tracker-search"),
            "for_each": {"over": "${x.rows}", "on_item_error": "continue"}}
DEFINITION = {"steps": [mcp_step("s_read", "search", "tracker-search"), LOOP, TOLERANT]}


def _jwt(*, idp: str | None = "frt-identity-lc", issued: float | None = None) -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    at = time.time() if issued is None else issued
    claims = {"sub": "x", "iat": int(at), "exp": int(time.time() + 3600),
              **({"identity_provider": idp} if idp else {})}
    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


@pytest.fixture
def db(pg_conn, monkeypatch):
    seed(pg_conn, strategy="user", definition=DEFINITION)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = 'aegis'")
    pg_conn.commit()
    mcp_policy.invalidate_policy_cache()
    monkeypatch.setattr(directory_subject, "subject_of", lambda ref: ref)
    return pg_conn


@pytest.fixture
def gateway(monkeypatch):
    """What aegis says, and every bearer it was shown. ``says = None`` = it accepts."""
    state = SimpleNamespace(says=EXPIRED, bearers=[], dead=False)

    async def _post_once(endpoint, body, headers, *, timeout_s):
        state.bearers.append(headers["Authorization"].removeprefix("Bearer "))
        if state.dead:
            return http_gateway.HttpFetchResult(
                status_code=401, content_type="application/json", body=b'{"error":"unauthorized"}')
        if state.says is not None:
            return http_gateway.HttpFetchResult(
                status_code=403, content_type="application/json", body=b'{"error":"forbidden"}',
                headers={"x-authz-reason": state.says})
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return state


@pytest.fixture
def signals(monkeypatch, pg_store, vault):  # noqa: F811
    from services.api import routes_auth, routes_sessions, routes_sessions_resume

    sent: list[str] = []

    async def _signal(run_id, *, payload):
        sent.append(run_id)

    monkeypatch.setattr(routes_auth, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", _signal)
    return sent


async def _step(pg_store, vault, step_id: str = "s_read", *, run: str = RUN,  # noqa: F811
                token: str | None = None):
    ctx = {"store": pg_store, "run_id": run, "vars": {"chain": TENANT}, "vault": vault,
           "inputs": {"initiator": REQUESTER, "worker_id": WORKER}, "principal_token": token}
    return await activity.mcp_call(ctx, run_id=run, step_id=step_id, server=SERVER,
                                   tool="search", arguments={"q": "x"}, idempotency="none",
                                   compiled_effects="read")


def _waits(pg_store, person: str = REQUESTER) -> list[tuple]:
    return [(w["run_id"], w["step_id"], w["source_system"], w["wait_cause"])
            for w in pending_login_waits(pg_store, tenant_id=TENANT, assignee=person)]


def _one(pg_store, sql: str, *params):
    with pg_store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return pg_store._fetchone(conn, sql, params)  # noqa: SLF001


async def _sign_in(token: str, *, person: str = REQUESTER, idp: str | None = "frt-identity-lc",
                   kind: str = "human", tenant: str | None = TENANT) -> int:
    from services.api.routes_auth import company_sign_in

    who = SimpleNamespace(username=person, kind=kind, identity_provider=idp, tenant_id=tenant)
    return (await company_sign_in(p=who, creds=SimpleNamespace(credentials=token)))["resumed"]


@pytest.mark.asyncio
async def test_an_expired_company_sign_in_parks_the_run(pg_store, db, vault, gateway):  # noqa: F811
    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, token=_jwt())
    assert _waits(pg_store) == [(RUN, "s_read", wait_source(), BROKER_TOKEN_CAUSE)]
    run = _one(pg_store, "SELECT status, error FROM runs WHERE run_id = ?", RUN)
    assert run["status"] == "awaiting_login"
    assert "đăng nhập lại" in run["error"] and "chạy tiếp" in run["error"]
    # the ledger still says what happened: a person must act, never "the system is down"
    row = _one(pg_store, "SELECT error_reason FROM tool_invocations WHERE run_id = ?", RUN)
    assert row["error_reason"] == "sso_relogin"


@pytest.mark.asyncio
async def test_a_bearer_the_gateway_refuses_parks_the_run(
        pg_store, db, vault, gateway, signals):  # noqa: F811
    """The access token dies before the company session does. Cowork never calls
    ``/auth/me``, so its own sign-in call has to clear this cause as well."""
    gateway.dead = True
    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, token=_jwt())
    assert _waits(pg_store) == [(RUN, "s_read", wait_source(), None)]
    assert await _sign_in(_jwt()) == 1 and signals == [RUN]


@pytest.mark.parametrize("activity_name", ["mcp_call", "folder_transfer", "fetch_cqt_sources"])
def test_a_parked_step_is_not_retried(activity_name):
    """A retry parks again; ``folder_transfer`` retries without end and never gets to wait."""
    from services.runtime.workflow_step_policy import _retry_policy_for

    assert AwaitingLoginError.__name__ in _retry_policy_for(
        activity_name).non_retryable_error_types


@pytest.mark.asyncio
async def test_a_loop_item_parks_the_run(pg_store, db, vault, gateway):  # noqa: F811
    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, "s_loop[0]", token=_jwt())
    assert [w[1] for w in _waits(pg_store)] == ["s_loop[0]"]


@pytest.mark.asyncio
async def test_a_loop_that_reads_its_item_errors_keeps_them(
        pg_store, db, vault, gateway):  # noqa: F811
    with pytest.raises(activity.McpCallActivityError) as caught:
        await _step(pg_store, vault, "s_soft[0]", token=_jwt())
    assert caught.value.reason == "sso_relogin" and _waits(pg_store) == []


@pytest.mark.parametrize("says", [
    "token exchange failed: lc_sso_wrong_issuer", "UC-AO-001 not allowed on tools tracker"])
@pytest.mark.asyncio
async def test_what_a_sign_in_cannot_fix_still_fails(
        pg_store, db, vault, gateway, says):  # noqa: F811
    gateway.says = says
    with pytest.raises(activity.McpCallActivityError):
        await _step(pg_store, vault, token=_jwt())
    assert _waits(pg_store) == []


@pytest.mark.asyncio
async def test_the_hub_still_answers_a_final_refusal(db, vault, gateway):  # noqa: F811
    """A chat read or an approval preview has no run to park: the same sentence as before."""
    with pytest.raises(McpCallError) as caught:
        await mcp_client_hub.call_tool(
            db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={"q": "x"},
            vault=vault, principal_token=_jwt(), principal_sub=REQUESTER)
    assert caught.value.reason == "sso_relogin" and caught.value.final is True
    gateway.dead = True
    with pytest.raises(McpCallError) as caught:
        await mcp_client_hub.call_tool(
            db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={"q": "x"},
            vault=vault, principal_token=_jwt(), principal_sub=REQUESTER)
    assert (caught.value.reason, caught.value.code) == ("auth", "unauthenticated")


@pytest.mark.asyncio
async def test_cowork_sign_in_resumes_every_waiting_run_once(
        pg_store, db, vault, gateway, signals):  # noqa: F811
    with db.cursor() as cur:
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, "
                    "initiator) VALUES ('run_two', %s, %s, %s, 'running', %s)",
                    (TENANT, WORKFLOW, WORKER, f"user:{REQUESTER}"))
    db.commit()
    for run in (RUN, "run_two"):
        with pytest.raises(AwaitingLoginError):
            await _step(pg_store, vault, run=run, token=_jwt())
    new = _jwt()
    assert await _sign_in(new) == 2
    assert sorted(signals) == sorted([RUN, "run_two"]) and _waits(pg_store) == []
    # the step that runs again is shown the bearer of THIS sign-in, and the run goes on
    gateway.says = None
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) == new
    assert (await _step(pg_store, vault))["output"] == {"items": []}
    assert gateway.bearers[-1] == new
    assert await _sign_in(_jwt()) == 0 and len(signals) == 2  # nothing left to resume


@pytest.mark.asyncio
async def test_who_and_what_does_not_resume(pg_store, db, vault, gateway, signals):  # noqa: F811
    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, token=_jwt())
    assert await _sign_in(_jwt(), person="someone.else") == 0
    assert await _sign_in(_jwt(idp=None), idp=None) == 0           # password sign-in
    assert await _sign_in(_jwt(), kind="service") == 0
    assert await _sign_in(_jwt(), tenant=None) == 0
    assert await _sign_in("opaque") == 0                            # says nothing of when
    assert signals == [] and len(_waits(pg_store)) == 1
    from services.api.routes_auth import auth_me  # a page load of the old session (#3070)

    me = SimpleNamespace(username=REQUESTER, email=None, name=None, roles=[], groups=[],
                         tenant_id=TENANT, identity_provider="frt-identity-lc")
    await auth_me(p=me, creds=SimpleNamespace(credentials=_jwt()))
    assert signals == [] and len(_waits(pg_store)) == 1


@pytest.mark.asyncio
async def test_a_wait_that_began_after_the_sign_in_stays(
        pg_store, db, vault, gateway, signals):  # noqa: F811
    """That sign-in is the one the gateway refused: resuming would only use up a wait."""
    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, token=_jwt())
    assert await _sign_in(_jwt(issued=time.time() - 600)) == 0
    assert signals == [] and len(_waits(pg_store)) == 1
    # the signalling half asks too: an older wait on the same slot must not carry this one along
    from services.api.routes_sessions_resume import resume_shifts_awaiting_login

    assert await resume_shifts_awaiting_login(
        pg_store, tenant_id=TENANT, actor=REQUESTER, source_system=wait_source(),
        session_key="", signed_in_at=time.time() - 600) == []


@pytest.mark.parametrize(("retryable", "outcome"), [(True, 503), (False, 1)])
@pytest.mark.asyncio
async def test_an_email_username_the_directory_does_not_resolve(
        pg_store, db, vault, gateway, signals, monkeypatch, retryable, outcome):  # noqa: F811
    from fastapi import HTTPException

    from services.runtime.tools import mcp_actor_subject

    with pytest.raises(AwaitingLoginError):
        await _step(pg_store, vault, token=_jwt())

    def unresolved(_ref):
        raise McpCallError("x", reason="timeout" if retryable else "auth", retryable=retryable)

    monkeypatch.setattr(mcp_actor_subject, "actor_subject", unresolved)
    if outcome == 503:
        with pytest.raises(HTTPException) as caught:
            await _sign_in(_jwt())
        assert caught.value.status_code == 503 and signals == []
    else:
        assert await _sign_in(_jwt()) == outcome


def test_the_route_is_served_and_needs_a_bearer():
    from fastapi.testclient import TestClient

    from services.api.app import app

    assert TestClient(app).post("/auth/company-sign-in").status_code == 401


@pytest.mark.parametrize(("source", "kept"), [
    (wait_source(), True), (wait_source(item_actor=REQUESTER), False)],
    ids=["runner-slot", "stored-sign-in"])
@pytest.mark.asyncio
async def test_the_refused_stored_sign_in_is_dropped_only_when_a_step_used_it(
        pg_store, db, vault, signals, source, kept):  # noqa: F811
    """A step that acts through the stored sign-in would mint from the refused session again;
    a runner's own wait says nothing about it, and other runs still rely on it."""
    stored = _jwt()
    assert refresh.store_refresh_token(vault, tenant_id=TENANT, person=REQUESTER,
                                       refresh_token=stored)
    await park_login_wait(pg_store, run_id=RUN, tenant_id=TENANT, step_id="s_read",
                          on_behalf_of=REQUESTER, source_system=source, target_url="/login",
                          worker_id=WORKER, wait_cause=BROKER_TOKEN_CAUSE)
    assert await _sign_in(_jwt()) == 1 and signals == [RUN]
    left = refresh._load(vault, tenant_id=TENANT, person=REQUESTER,  # noqa: SLF001
                         variant=refresh.REFRESH_VARIANT)
    assert (left == stored) is kept
