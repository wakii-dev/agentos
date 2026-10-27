"""Person-PAT calls, early-review fixes (spec mcp-aegis-jira-confluence, stage 4).

Same harness as ``test_mcp_person_pat.py`` (its fixtures are reused): real PostgreSQL clone,
real DDL, the in-memory vault double, the wire stubbed at ``mcp_wire._post_once``. Red when
reverted:
  * P1-1 stale bearer ⇒ wait      → ``test_runner_with_an_expired_bearer_waits_before_the_network``,
                                    ``test_activity_parks_an_expired_session_for_that_person``
  * P1-1 mock like aegis          → ``test_the_mock_gateway_refuses_an_expired_bearer_like_aegis``
  * P1-1 401 ≠ 403                → ``test_gateway_401_is_a_session_wait``,
                                    ``test_upstream_401_and_403_read_differently``
  * P1-1 re-login resumes         → ``test_sign_in_refills_the_runner_slot_and_resumes_only_theirs``,
                                    ``test_sign_in_refills_an_approver_slot_only_for_the_approver``,
                                    ``test_auth_me_is_the_sign_in_moment``
  * P1-2 usage_id not authorable  → ``test_a_definition_may_not_author_usage_id_or_borrow_a_step_id``,
                                    ``test_an_authored_usage_id_cannot_borrow_another_steps_approval``
  * P2 refusal audit acting_as    → ``test_refusal_audit_names_the_approver``
  * P2 no self-widened binding    → ``test_person_pat_binding_is_written_once``,
                                    ``test_newest_binding_session_pick_skips_machine_credentials``
"""
from __future__ import annotations

import base64
import json
import time
from types import SimpleNamespace

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import http_gateway, mcp_wire
from services.runtime.tools.mcp_person_pat import PersonPatMissing
from services.runtime.tools.mcp_person_session import (
    PersonSessionExpired,
    bearer_expired,
    session_message,
)
from services.runtime.tools.mcp_user_token import (
    load_approver_token,
    load_user_token,
    store_approver_token,
)

from ._mcp_credentials_support import OWNER, REQUESTER, RUN, SERVER, TENANT, WORKER, WORKFLOW
from ._mcp_credentials_support import vault  # noqa: F401 - pytest fixture
from .test_mcp_person_pat import (  # noqa: F401 - pytest fixtures + helpers
    ADMIN,
    APPROVER,
    HEADER,
    PAT_APPROVER,
    PAT_OWNER,
    PAT_RUNNER,
    _approve,
    _call,
    _ctx,
    _register,
    _step,
    db,
    wire,
)


def _jwt(exp: float) -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(exp), 'sub': 'x'})}.sig"


LIVE, DEAD = _jwt(time.time() + 3600), _jwt(time.time() - 60)


def test_bearer_expiry_reads_the_unverified_exp_with_a_small_skew():
    now = 1_000_000.0
    assert bearer_expired(None) and bearer_expired("")
    assert bearer_expired(_jwt(now - 1), now=now)
    assert bearer_expired(_jwt(now + 10), now=now)            # inside the 30 s skew
    assert not bearer_expired(_jwt(now + 600), now=now)
    assert not bearer_expired("runner-jwt", now=now)           # opaque: the gateway judges
    assert not bearer_expired("a.!!!.c", now=now)


def test_the_mock_gateway_refuses_an_expired_bearer_like_aegis():
    """R-14: the kind mock answers an expired JWT with 401 (exp read, signature never
    checked), so a stale-session bug cannot pass on kind; ``test-token`` still works."""
    from tools.mcp_mock.contract import expired_bearer

    assert expired_bearer(DEAD) and not expired_bearer(LIVE)
    assert not expired_bearer("test-token") and not expired_bearer("")


# ── P1-1: before the call / gateway 401 / upstream 401 vs 403 ───────────────

@pytest.mark.asyncio
async def test_runner_with_an_expired_bearer_waits_before_the_network(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    with pytest.raises(PersonSessionExpired) as caught:
        await _call(db, vault, principal_token=DEAD)
    assert (caught.value.person, caught.value.approval_id) == (REQUESTER, None)
    assert str(caught.value) == (
        f"Phiên đăng nhập của anh/chị {REQUESTER} đã hết hạn. Đăng nhập lại Portal/Cowork "
        "để quy trình chạy tiếp từ bước này.")
    assert not getattr(caught.value, "final", False) and wire[0] == []
    await _call(db, vault, principal_token=LIVE)               # a live one goes out
    assert wire[0][0]["Authorization"] == f"Bearer {LIVE}"


@pytest.mark.asyncio
async def test_gateway_401_is_a_session_wait(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    wire[1]["status"] = 401
    with pytest.raises(PersonSessionExpired) as caught:
        await _call(db, vault)
    assert caught.value.person == REQUESTER and "không có quyền" not in str(caught.value)
    _register(db, vault, APPROVER, PAT_APPROVER)
    _approve(db)
    store_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                         token="approver-jwt", worker_id=WORKER)
    with pytest.raises(PersonSessionExpired) as caught:  # the approver's slot is named
        await _call(db, vault, server=ADMIN, usage="s_grant")
    assert (caught.value.person, caught.value.approval_id) == (APPROVER, "appr_t1")


@pytest.mark.parametrize(("status", "expected"), [(401, PersonPatMissing), (403, None)])
@pytest.mark.asyncio
async def test_upstream_401_and_403_read_differently(db, vault, monkeypatch, status, expected):
    """aegis forwards an upstream refusal as a tool error ``call failed, status: <n>``: 401 =
    the system did not accept the PAT itself ⇒ register it again (a wait); 403 = this PAT
    has no permission ⇒ the final named refusal (R-11 b)."""
    from services.runtime.tools.mcp_client_hub import McpCallError

    async def _post_once(endpoint, body, headers, *, timeout_s):
        text = f"call failed, status: {status}, response: {{\"message\":\"nope\"}}"
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "isError": True, "content": [{"type": "text", "text": text}]}}).encode())

    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    _register(db, vault, REQUESTER, PAT_RUNNER)
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault)
    if expected is PersonPatMissing:
        assert isinstance(caught.value, PersonPatMissing)
        assert caught.value.person == REQUESTER and not getattr(caught.value, "final", False)
    else:
        assert getattr(caught.value, "final", False)
        assert "không có quyền" in str(caught.value) and PAT_RUNNER not in str(caught.value)


# ── P1-1: through the activity — park, then a sign-in refills + resumes ─────

async def _park(pg_store, vault, *, step_id: str = "s_read", server: str = SERVER,
                token: str = DEAD) -> None:
    from services.runtime.operations.base import AwaitingLoginError

    ctx = {**_ctx(pg_store, vault), "principal_token": token}
    with pytest.raises(AwaitingLoginError):
        await mcp_call_mod.mcp_call(ctx, run_id=RUN, step_id=step_id, server=server,
                                    tool="search", arguments={"q": "x"}, idempotency="none")


def _task(pg_store) -> dict:
    with pg_store._conn() as conn:
        return dict(pg_store._fetchone(
            conn, "SELECT assignee, source_system, step_id, title, description, input_fields, "
                  "status FROM human_tasks WHERE run_id = ? ORDER BY created_at DESC LIMIT 1",
            (RUN,)))


@pytest.mark.asyncio
async def test_activity_parks_an_expired_session_for_that_person(pg_store, db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    await _park(pg_store, vault)
    task = _task(pg_store)
    assert (task["assignee"], task["source_system"], task["step_id"]) == (
        REQUESTER, "mcp-session", "s_read")
    fields = task["input_fields"]
    fields = json.loads(fields) if isinstance(fields, str) else fields
    assert fields[0]["target_url"] == f"/login?next=/runs/{RUN}"
    with pg_store._conn() as conn:
        run = pg_store._fetchone(conn, "SELECT status, error FROM runs WHERE run_id = ?",
                                 (RUN,))
    assert run["status"] == "awaiting_login" and wire[0] == []


@pytest.fixture
def signals(monkeypatch, pg_store, vault):
    from services.api import app as app_mod
    from services.api import routes_sessions, routes_sessions_resume

    sent: list[str] = []

    async def _signal(run_id, *, payload):
        sent.append(run_id)

    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", _signal)
    return sent


@pytest.mark.asyncio
async def test_sign_in_refills_the_runner_slot_and_resumes_only_theirs(
        pg_store, db, vault, wire, signals):
    from services.api.routes_sessions_resume import resume_session_waits
    from services.runtime.session_resume import pending_login_waits

    _register(db, vault, REQUESTER, PAT_RUNNER)
    await _park(pg_store, vault)
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=OWNER,
                                      token=LIVE) == []            # somebody else
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=REQUESTER,
                                      token=DEAD) == []            # a dead token
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) is None
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=REQUESTER,
                                      token=LIVE) == [RUN]
    assert signals == [RUN]
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) == LIVE
    assert pending_login_waits(pg_store, tenant_id=TENANT, assignee=REQUESTER) == []


@pytest.mark.asyncio
async def test_sign_in_refills_an_approver_slot_only_for_the_approver(
        pg_store, db, vault, wire, signals):
    from services.api.routes_sessions_resume import resume_session_waits

    _register(db, vault, APPROVER, PAT_APPROVER)
    _approve(db)
    await _park(pg_store, vault, step_id="s_grant", server=ADMIN, token=LIVE)
    task = _task(pg_store)
    assert (task["assignee"], task["source_system"]) == (APPROVER, "mcp-session:approver:appr_t1")
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=REQUESTER,
                                      token=LIVE) == []
    assert load_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                               worker_id=WORKER) is None
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=APPROVER,
                                      token=LIVE) == [RUN]
    assert load_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                               worker_id=WORKER) == LIVE
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) is None


@pytest.mark.asyncio
async def test_a_wait_is_not_refilled_once_its_person_no_longer_approves(
        pg_store, db, vault, wire, signals):
    """The approver slot is refilled only while that person is STILL the approver of the
    approval gating the parked step (e.g. not after a newer decision by someone else)."""
    from services.api.routes_sessions_resume import resume_session_waits

    _register(db, vault, APPROVER, PAT_APPROVER)
    _approve(db)
    await _park(pg_store, vault, step_id="s_grant", server=ADMIN, token=LIVE)
    with db.cursor() as cur:
        cur.execute("UPDATE approvals SET decided_by = %s WHERE approval_id = 'appr_t1'",
                    (OWNER,))
    db.commit()
    assert await resume_session_waits(pg_store, tenant_id=TENANT, actor=APPROVER,
                                      token=LIVE) == []
    assert load_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                               worker_id=WORKER) is None


@pytest.mark.asyncio
async def test_auth_me_is_the_sign_in_moment(pg_store, db, vault, wire, signals, monkeypatch):
    """The BFF fetches ``/auth/me`` with the fresh token on every sign-in (and the Portal on
    load): that is when a parked step gets the person's live bearer back."""
    from services.api import routes_auth

    monkeypatch.setattr(routes_auth, "_get_store", lambda: pg_store)
    _register(db, vault, REQUESTER, PAT_RUNNER)
    await _park(pg_store, vault)
    principal = SimpleNamespace(username=REQUESTER, email=None, name=None, roles=[],
                                groups=[], tenant_id=TENANT, identity_provider=None)
    me = await routes_auth.auth_me(p=principal, creds=SimpleNamespace(credentials=LIVE))
    assert me["username"] == REQUESTER and signals == [RUN]
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) == LIVE


# ── P1-2: whose approval a call uses comes from its OWN step ────────────────

def test_a_definition_may_not_author_usage_id_or_borrow_a_step_id():
    from services.runtime.tools.mcp_gate import McpGateError, _assert_no_reserved_inputs

    step = _step("s_grant", ADMIN)
    _assert_no_reserved_inputs({"steps": [step]})
    for extra in ({"usage_id": "s_other"}, {"step_id": "s_other"}):
        bad = {**step, "inputs": {**step["inputs"], **extra}}
        with pytest.raises(McpGateError):
            _assert_no_reserved_inputs({"steps": [bad]})


@pytest.mark.asyncio
async def test_an_authored_usage_id_cannot_borrow_another_steps_approval(pg_store, db, vault,
                                                                        wire):
    """Two approvals: X approves ``s_grant``, the owner approves ``s_grant2``. A ``s_grant``
    call that names ``usage_id: s_grant2`` (bypassing the gate) still acts as X."""
    definition = {"steps": [
        {"id": "s_ok", "type": "approval"}, _step("s_grant", ADMIN, ["s_ok"]),
        {"id": "s_ok2", "type": "approval"}, _step("s_grant2", ADMIN, ["s_ok2"])]}
    with db.cursor() as cur:
        cur.execute("UPDATE workflows SET definition_json = %s::jsonb WHERE id = %s",
                    (json.dumps(definition), WORKFLOW))
        cur.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json,"
                    " decided_by, decided_at, created_at) VALUES ('appr_t2', %s, 's_ok2', "
                    " 'approved', '{}'::jsonb, %s, NOW(), NOW())", (RUN, OWNER))
    db.commit()
    _approve(db)
    _register(db, vault, APPROVER, PAT_APPROVER)
    _register(db, vault, OWNER, PAT_OWNER)
    for approval, token in (("appr_t1", "approver-jwt"), ("appr_t2", "owner-jwt")):
        store_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id=approval,
                             token=token, worker_id=WORKER)
    await mcp_call_mod.mcp_call(_ctx(pg_store, vault), run_id=RUN, step_id="s_grant",
                                usage_id="s_grant2", server=ADMIN, tool="search",
                                arguments={"q": "x"}, idempotency="none")
    assert wire[0][-1][HEADER] == PAT_APPROVER
    assert wire[0][-1]["Authorization"] == "Bearer approver-jwt"


# ── P2: refusal audit, vault binding ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_refusal_audit_names_the_approver(pg_store, db, vault, wire):
    from services.runtime.operations.base import AwaitingLoginError

    _approve(db)  # the approver has no PAT ⇒ the step waits; the audit says for whom
    with pytest.raises(AwaitingLoginError):
        await mcp_call_mod.mcp_call(_ctx(pg_store, vault), run_id=RUN, step_id="s_grant",
                                    server=ADMIN, tool="search", arguments={"q": "x"},
                                    idempotency="none")
    with pg_store._conn() as conn:
        row = pg_store._fetchone(conn, "SELECT payload_json FROM audit_events WHERE run_id = ? "
                                 "AND event_type = 'tool.call.failed'", (RUN,))
    payload = row["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert (payload["token_strategy"], payload["acting_as"]) == ("approver_pat", APPROVER)


@pytest.mark.asyncio
async def test_person_pat_binding_is_written_once(db, vault, wire, monkeypatch):
    """Review P2: reading a person's PAT no longer re-stamps a vault binding on every call
    (its ``bound_at`` drove the legacy newest-binding pick)."""
    _register(db, vault, REQUESTER, PAT_RUNNER)
    binds: list[str] = []
    real = vault.bind_worker

    def _bind(key, worker_id, **kw):
        binds.append(key)
        return real(key, worker_id, **kw)

    monkeypatch.setattr(vault, "bind_worker", _bind)
    await _call(db, vault)
    await _call(db, vault)
    assert len(binds) == 1 and len(wire[0]) == 2
    assert session_message("a") .startswith("Phiên đăng nhập của anh/chị a")


def test_newest_binding_session_pick_skips_machine_credentials(pg_store):
    """A worker bound to a person's PAT key (``api_cred:``) AFTER its login session still
    resolves the login session — never the PAT (review P2, ``PERSONAL_SESSION_KEY_SQL``)."""
    from services.runtime.session_preflight import browser_recording_bindings
    from services.runtime.workflow_session_bindings import snapshot_bindings_on_activate

    from .test_d4_workflow_scoped_bindings import (
        _TENANT as D4_TENANT,
    )
    from .test_d4_workflow_scoped_bindings import (
        _WORKER as D4_WORKER,
    )
    from .test_d4_workflow_scoped_bindings import (
        _browser_defn,
        _seed_binding,
        _seed_worker,
    )

    _seed_worker(pg_store, D4_WORKER)
    _seed_binding(pg_store, key="ss_login", worker_id=D4_WORKER, tenant=D4_TENANT,
                  bound_at="2026-07-01")
    _seed_binding(pg_store, key=f"api_cred:{D4_TENANT}:mcp_cred.x:token", worker_id=D4_WORKER,
                  tenant=D4_TENANT, bound_at="2026-08-01")
    assert browser_recording_bindings(pg_store, _browser_defn(), D4_TENANT) == {
        "ss_login": D4_WORKER}
    assert snapshot_bindings_on_activate(
        pg_store, workflow_id="wf_d4", tenant_id=D4_TENANT, session_id="",
        recording_bindings={D4_WORKER: "rec_test_123"}) == 1
    with pg_store._conn() as conn:
        row = pg_store._fetchone(conn, "SELECT session_key FROM workflow_session_bindings "
                                 "WHERE workflow_id = 'wf_d4'", ())
    assert row["session_key"] == "ss_login"
