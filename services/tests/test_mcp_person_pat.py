"""Per-person PAT (BYOT for PATs) — spec mcp-aegis-jira-confluence R-11 / R-12.

Real PostgreSQL clone + real DDL + the in-memory vault double (production policy); the
only stub is the wire (``mcp_wire._post_once``). Red when reverted:
  * hub branch / acting person   → ``test_runner_pat_presents_the_runners_own_pat``
  * approver lookup              → ``test_approver_pat_presents_the_approvers_pat_and_bearer``
  * no fallback to anyone else   → ``test_runner_without_pat_never_borrows_another_persons``,
                                   ``test_approver_without_pat_never_borrows_the_runners``
  * one connection per system    → ``test_one_connection_serves_every_server_of_the_system``
  * missing PAT ⇒ resolvable wait → ``test_activity_parks_the_run_for_the_person_without_pat``
  * 403 ⇒ final, named           → ``test_system_refusal_stops_the_step_naming_system_and_person``
  * other strategies unchanged   → test_mcp_credentials_call.py (skill_owner_secret), this
                                   file's ``test_server_without_system_keeps_its_own_connection``
"""
from __future__ import annotations

import json

import pytest

from services.runtime.activities import mcp_call as mcp_call_mod
from services.runtime.tools import http_gateway, mcp_client_hub, mcp_policy, mcp_wire
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_person_pat import PersonPatMissing, vault_approver_bearer
from services.runtime.tools.mcp_user_token import store_approver_token

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    HEADER,
    OWNER,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    future,
    mcp_step,
    seed,
    vault,
)

APPROVER = "approver.sub"
SYSTEM = "tracker"
WRITE, ADMIN, LONE = "tracker-write", "tracker-admin", "lone"
#: Synthetic, test-only "PAT" values (not secrets).
PAT_RUNNER = "pat-runner-RRRR1111RRRR2222"
PAT_APPROVER = "pat-approver-AAAA3333AAAA4444"
PAT_OWNER = "pat-owner-OOOO5555OOOO6666"


def _step(step_id: str, server: str, depends_on: list[str] | None = None) -> dict:
    step = mcp_step(step_id, "search", "tracker-search")
    step["inputs"]["server"] = server
    if depends_on:
        step["depends_on"] = depends_on
    return step


DEFINITION = {"steps": [
    _step("s_read", SERVER),
    {"id": "s_ok", "type": "approval", "depends_on": ["s_read"]},
    _step("s_grant", ADMIN, ["s_ok"]),
    _step("s_note", WRITE, ["s_grant"]),
    _step("s_lone", LONE),
]}


def _add_server(cur, key: str, strategy: str, system: str | None) -> None:
    cur.execute(
        "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
        " token_strategy, delegation_level, timeout_s, credential_headers, transport, "
        " credential_system) VALUES (%s, %s, %s, %s, 'http://tracker.svc.cluster.local:8000',"
        " %s, 'L0', 30, %s::jsonb, 'aegis', %s)",
        (f"mcps_{key}", TENANT, key, key.title(), strategy, json.dumps({HEADER: "secret"}),
         system))
    cur.execute(
        "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema, "
        " output_schema, effects, delegation_level, idempotency) SELECT %s, tenant_id, %s, "
        " tool_name, input_schema, output_schema, effects, delegation_level, idempotency "
        " FROM mcp_server_tools WHERE tenant_id = %s AND server_key = %s",
        (f"mcpt_{key}", key, TENANT, SERVER))


@pytest.fixture
def db(pg_conn):
    seed(pg_conn, strategy="runner_pat", definition=DEFINITION)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = 'aegis', credential_system = %s "
                    "WHERE tenant_id = %s AND server_key = %s", (SYSTEM, TENANT, SERVER))
        _add_server(cur, WRITE, "runner_pat", SYSTEM)
        _add_server(cur, ADMIN, "approver_pat", SYSTEM)
        _add_server(cur, LONE, "runner_pat", None)
    pg_conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_conn


@pytest.fixture
def wire(monkeypatch):
    """What reached the (stubbed) aegis endpoint; ``status`` lets a test answer 403."""
    sent: list[dict] = []
    answer = {"status": 200}

    async def _post_once(endpoint, body, headers, *, timeout_s):
        sent.append(dict(headers))
        if answer["status"] != 200:
            return http_gateway.HttpFetchResult(status_code=answer["status"], body=b"{}")
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return sent, answer


def _register(conn, vault, person: str, secret: str, server: str = SERVER) -> str:
    return mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=person, server_key=server, secret=secret,
        expires_at=future(), consent_text_version=CONSENT, actor=person)["id"]


def _approve(conn, decided_by: str = APPROVER, approval_id: str = "appr_t1") -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
            " decided_by, decided_at, created_at) VALUES (%s, %s, 's_ok', 'approved', "
            " '{}'::jsonb, %s, NOW(), NOW())", (approval_id, RUN, decided_by))
    conn.commit()


async def _call(conn, vault, *, server: str = SERVER, usage: str = "s_read", **kw):
    args = dict(tenant_id=TENANT, server_key=server, tool_name="search",
                arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id=usage,
                principal_token="runner-jwt", principal_sub=REQUESTER, worker_id=WORKER)
    args.update(kw)
    return await mcp_client_hub.call_tool(conn, **args)


@pytest.mark.asyncio
async def test_runner_pat_presents_the_runners_own_pat(db, vault, wire):
    _register(db, vault, OWNER, PAT_OWNER)            # someone else's PAT, same system
    cred = _register(db, vault, REQUESTER, PAT_RUNNER)
    outcome = await _call(db, vault)
    sent = wire[0][0]
    assert sent[HEADER] == PAT_RUNNER and sent["Authorization"] == "Bearer runner-jwt"
    assert (outcome.identity.kind, outcome.identity.sub,
            outcome.identity.credential_id) == ("user", REQUESTER, cred)
    assert PAT_RUNNER not in repr(outcome)


@pytest.mark.asyncio
async def test_runner_without_pat_never_borrows_another_persons(db, vault, wire):
    _register(db, vault, OWNER, PAT_OWNER)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault)
    assert caught.value.person == REQUESTER and caught.value.system == SYSTEM
    assert caught.value.reason == "auth" and "Kết nối của tôi" in str(caught.value)
    assert wire[0] == []                              # refused before the network


@pytest.mark.asyncio
async def test_one_connection_serves_every_server_of_the_system(db, vault, wire):
    cred = _register(db, vault, REQUESTER, PAT_RUNNER, server=WRITE)  # any server of it
    await _call(db, vault, server=SERVER)
    await _call(db, vault, server=WRITE, usage="s_note")
    assert [h[HEADER] for h in wire[0]] == [PAT_RUNNER, PAT_RUNNER]
    mc.revoke_credential(db, vault, tenant_id=TENANT, credential_id=cred, actor=REQUESTER)
    for server, usage in ((SERVER, "s_read"), (WRITE, "s_note")):
        with pytest.raises(PersonPatMissing):
            await _call(db, vault, server=server, usage=usage)
    assert len(wire[0]) == 2


@pytest.mark.asyncio
async def test_server_without_system_keeps_its_own_connection(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)       # a tracker-system connection
    with pytest.raises(PersonPatMissing):
        await _call(db, vault, server=LONE, usage="s_lone")
    _register(db, vault, REQUESTER, PAT_OWNER, server=LONE)
    await _call(db, vault, server=LONE, usage="s_lone")
    assert wire[0][-1][HEADER] == PAT_OWNER


@pytest.mark.asyncio
async def test_approver_pat_presents_the_approvers_pat_and_bearer(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    cred = _register(db, vault, APPROVER, PAT_APPROVER)
    _approve(db)
    store_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                         token="approver-jwt", worker_id=WORKER)
    outcome = await _call(db, vault, server=ADMIN, usage="s_grant")
    sent = wire[0][0]
    assert sent[HEADER] == PAT_APPROVER and sent["Authorization"] == "Bearer approver-jwt"
    assert (outcome.identity.sub, outcome.identity.credential_id) == (APPROVER, cred)


@pytest.mark.asyncio
async def test_approver_without_pat_never_borrows_the_runners(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    _approve(db)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault, server=ADMIN, usage="s_grant")
    assert caught.value.person == APPROVER and wire[0] == []


@pytest.mark.parametrize("decider", [None, "system:policy"])
@pytest.mark.asyncio
async def test_approver_step_without_a_human_approval_is_refused(db, vault, wire, decider):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    if decider:
        _approve(db, decided_by=decider)
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault, server=ADMIN, usage="s_grant")
    assert caught.value.reason == "not_permitted" and getattr(caught.value, "final", False)
    assert wire[0] == []


@pytest.mark.asyncio
async def test_approver_step_without_approver_bearer_waits_for_the_approver(db, vault, wire):
    """Review P1-1: no live approver bearer is a WAIT for the approver to sign in again
    (their slot of THIS approval), never a final stop and never someone else's bearer."""
    from services.runtime.tools.mcp_person_session import PersonSessionExpired

    _register(db, vault, APPROVER, PAT_APPROVER)
    _approve(db)
    with pytest.raises(PersonSessionExpired) as caught:
        await _call(db, vault, server=ADMIN, usage="s_grant")
    assert (caught.value.person, caught.value.approval_id) == (APPROVER, "appr_t1")
    assert not getattr(caught.value, "final", False) and wire[0] == []


def _auto_approve(conn, on_behalf_of: str = APPROVER, approval_id: str = "appr_t1") -> None:
    """An auto-approve rule decided this gate (spec auto-approve R-A4): decided_by is
    ``system:auto``, the person is ``payload_json.on_behalf_of`` (the enabler)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
            " decided_by, decided_at, created_at) VALUES (%s, %s, 's_ok', 'approved', "
            " %s::jsonb, 'system:auto', NOW(), NOW())",
            (approval_id, RUN, json.dumps({"on_behalf_of": on_behalf_of})))
    conn.commit()


@pytest.mark.asyncio
async def test_auto_approved_step_uses_the_service_jwt_not_the_absent_approver_bearer(
        db, vault, wire, monkeypatch):
    """Spec auto-approve R-A5/R-A6 + issue #1802: an auto-approved ``approver_pat`` gate has
    NO human sign-in, so no approver bearer is ever vaulted. The step must still run — on the
    enabler's PAT (attribution stays the enabler) + the platform SERVICE JWT for the gateway
    hop — never wait forever for a login that an auto-approved run never gets.
    Red when reverted: the old code raised PersonSessionExpired here."""
    from services.runtime.tools import mcp_gateway_identity

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt-" + tenant)
    _register(db, vault, REQUESTER, PAT_RUNNER)
    cred = _register(db, vault, APPROVER, PAT_APPROVER)   # the enabler's own PAT
    _auto_approve(db, on_behalf_of=APPROVER)              # system:auto, NO store_approver_token
    outcome = await _call(db, vault, server=ADMIN, usage="s_grant")
    sent = wire[0][0]
    # enabler's PAT scopes the write (R-A5); service JWT carries the gateway hop (R-A6: never
    # another person's bearer).
    assert sent[HEADER] == PAT_APPROVER
    assert sent["Authorization"] == "Bearer svc-jwt-" + TENANT
    assert (outcome.identity.sub, outcome.identity.credential_id) == (APPROVER, cred)
    assert PAT_APPROVER not in repr(outcome)


@pytest.mark.asyncio
async def test_auto_approved_step_without_the_enablers_pat_still_never_borrows(
        db, vault, wire, monkeypatch):
    """R-A6: auto-approve without the enabler's PAT is still a missing-PAT wait, never a
    borrow and never a silent service-identity write under nobody."""
    from services.runtime.tools import mcp_gateway_identity

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt")
    _register(db, vault, REQUESTER, PAT_RUNNER)           # only the runner has a PAT
    _auto_approve(db, on_behalf_of=APPROVER)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault, server=ADMIN, usage="s_grant")
    assert caught.value.person == APPROVER and wire[0] == []


@pytest.mark.asyncio
async def test_system_refusal_stops_the_step_naming_system_and_person(db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    wire[1]["status"] = 403
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault)
    text = str(caught.value)
    assert caught.value.reason == "auth" and getattr(caught.value, "final", False)
    assert "Tài khoản Tracker của anh/chị requester.sub không có quyền" in text
    assert PAT_RUNNER not in text and len(wire[0]) == 1   # read not repeated on a 403
    assert "Phiên đăng nhập" not in text                  # a 403 is never a session wait


# ── through the activity: park on a missing PAT, final 403 ───────────────────

def _ctx(pg_store, vault) -> dict:
    return {"store": pg_store, "run_id": RUN, "vars": {"chain": TENANT}, "vault": vault,
            "inputs": {"initiator": REQUESTER, "worker_id": WORKER},
            "principal_token": "runner-jwt"}


@pytest.mark.asyncio
async def test_activity_parks_the_run_for_the_person_without_pat(pg_store, db, vault, wire):
    from services.runtime.operations.base import AwaitingLoginError

    with pytest.raises(AwaitingLoginError) as caught:
        await mcp_call_mod.mcp_call(_ctx(pg_store, vault), run_id=RUN, step_id="s_read",
                                    server=SERVER, tool="search", arguments={"q": "x"},
                                    idempotency="none")
    # What the person reads (step row, inbox): the instruction. #2327 H-27: str() — what
    # Temporal logs — names nobody; the person's words ride on user_message.
    from services.runtime.workflow_step_policy import step_error_text
    assert "Vào Kết nối của tôi → Tracker để đăng ký" in step_error_text(caught.value)
    assert REQUESTER not in str(caught.value)
    with pg_store._conn() as conn:
        task = pg_store._fetchone(conn, "SELECT assignee, source_system, step_id, title "
                                  "FROM human_tasks WHERE run_id = ?", (RUN,))
        run = pg_store._fetchone(conn, "SELECT status FROM runs WHERE run_id = ?", (RUN,))
    assert (task["assignee"], task["source_system"], task["step_id"]) == (
        REQUESTER, f"mcp-pat:{SYSTEM}", "s_read")
    assert task["title"] == "Cần đăng ký PAT Tracker" and run["status"] == "awaiting_login"
    # ... and the existing post-login resume clears exactly that wait
    from services.runtime.session_resume import pending_login_waits
    assert len(pending_login_waits(pg_store, tenant_id=TENANT, assignee=REQUESTER,
                                   source_system=f"mcp-pat:{SYSTEM}")) == 1
    assert pending_login_waits(pg_store, tenant_id=TENANT, assignee=OWNER) == []


@pytest.mark.asyncio
async def test_activity_refusal_is_not_retried(pg_store, db, vault, wire):
    _register(db, vault, REQUESTER, PAT_RUNNER)
    wire[1]["status"] = 403
    with pytest.raises(mcp_call_mod.McpCallActivityError) as caught:
        await mcp_call_mod.mcp_call(_ctx(pg_store, vault), run_id=RUN, step_id="s_read",
                                    server=SERVER, tool="search", arguments={"q": "x"},
                                    idempotency="none")
    assert caught.value.non_retryable and PAT_RUNNER not in str(caught.value)


def test_approver_bearer_is_vaulted_only_for_a_run_that_presents_it(db, vault):
    _approve(db)
    assert vault_approver_bearer(db, vault, run_id=RUN, approval_id="appr_t1",
                                 token="approver-jwt", actor=APPROVER)
    _approve(db, approval_id="appr_t2")
    with db.cursor() as cur:  # no approver_pat usage left ⇒ nothing at rest
        cur.execute("UPDATE mcp_servers SET token_strategy = 'runner_pat' "
                    "WHERE tenant_id = %s", (TENANT,))
    db.commit()
    assert not vault_approver_bearer(db, vault, run_id=RUN, approval_id="appr_t2",
                                     token="approver-jwt", actor=APPROVER)


def test_approver_bearer_is_kept_only_when_the_approval_gates_an_approver_step(db, vault):
    """Review P2: the tenant HAS an ``approver_pat`` server (tracker-admin), but this run's
    workflow never calls it — its approval keeps no bearer at rest (was: every approval
    of every workflow of the tenant)."""
    from services.runtime.tools.mcp_user_token import load_approver_token

    unrelated = {"steps": [_step("s_read", SERVER),
                           {"id": "s_ok", "type": "approval", "depends_on": ["s_read"]},
                           _step("s_note", WRITE, ["s_ok"])]}
    with db.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, "
                    " definition_json) VALUES ('wf_other', %s, 'Khác', %s, %s, %s::jsonb)",
                    (TENANT, WORKER, OWNER, json.dumps(unrelated)))
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, "
                    " initiator) VALUES ('run_other', %s, 'wf_other', %s, 'running', %s)",
                    (TENANT, WORKER, REQUESTER))
        cur.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json,"
                    " decided_by, decided_at, created_at) VALUES ('appr_o', 'run_other', "
                    " 's_ok', 'approved', '{}'::jsonb, %s, NOW(), NOW())", (APPROVER,))
    db.commit()
    assert not vault_approver_bearer(db, vault, run_id="run_other", approval_id="appr_o",
                                     token="approver-jwt", actor=APPROVER)
    assert load_approver_token(vault, tenant_id=TENANT, run_id="run_other",
                               approval_id="appr_o", worker_id=WORKER) is None


def test_an_approval_that_gates_no_approver_step_keeps_no_bearer(db, vault):
    """Same workflow HAS an ``approver_pat`` step, but this approval comes AFTER it (it gates
    only the runner's note): nothing to present ⇒ nothing at rest."""
    late = {"steps": [_step("s_read", SERVER),
                      {"id": "s_ok", "type": "approval", "depends_on": ["s_read"]},
                      _step("s_grant", ADMIN, ["s_ok"]),
                      {"id": "s_late", "type": "approval", "depends_on": ["s_grant"]},
                      _step("s_note", WRITE, ["s_late"])]}
    with db.cursor() as cur:
        cur.execute("UPDATE workflows SET definition_json = %s::jsonb WHERE id = %s",
                    (json.dumps(late), WORKFLOW))
        cur.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json,"
                    " decided_by, decided_at, created_at) VALUES ('appr_late', %s, 's_late', "
                    " 'approved', '{}'::jsonb, %s, NOW(), NOW())", (RUN, APPROVER))
    db.commit()
    _approve(db)
    assert not vault_approver_bearer(db, vault, run_id=RUN, approval_id="appr_late",
                                     token="approver-jwt", actor=APPROVER)
    assert vault_approver_bearer(db, vault, run_id=RUN, approval_id="appr_t1",
                                 token="approver-jwt", actor=APPROVER)


def test_every_run_records_its_worker_at_start_and_the_slot_follows_it(pg_store, db, vault):
    """Review P2 root cause: ``create_run`` (every door) stamps ``runs.worker_id`` from the
    workflow at start, so decide (``runs.worker_id``) and the activity (the dispatch-stamped
    ``inputs.worker_id``) read ONE answer — a later worker transfer changes neither."""
    from services.runtime.tools.mcp_user_token import load_approver_token

    run_id = pg_store.create_run(workflow_id=WORKFLOW, workflow_version="",
                                 inputs={"chain": TENANT},
                                 workspace="", initiator=REQUESTER)
    with db.cursor() as cur:
        cur.execute("SELECT worker_id FROM runs WHERE run_id = %s", (run_id,))
        assert cur.fetchone()["worker_id"] == WORKER
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub) "
                    "VALUES ('wk_new', %s, 'Mới', %s)", (TENANT, OWNER))
        cur.execute("UPDATE workflows SET worker_id = 'wk_new' WHERE id = %s", (WORKFLOW,))
        cur.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json,"
                    " decided_by, decided_at, created_at) VALUES ('appr_w', %s, 's_ok', "
                    " 'approved', '{}'::jsonb, %s, NOW(), NOW())", (run_id, APPROVER))
    db.commit()
    assert vault_approver_bearer(db, vault, run_id=run_id, approval_id="appr_w",
                                 token="approver-jwt", actor=APPROVER)
    assert load_approver_token(vault, tenant_id=TENANT, run_id=run_id, approval_id="appr_w",
                               worker_id=WORKER) == "approver-jwt"


def test_registrable_servers_offer_one_entry_per_system(db):
    from services.api._mcp_credentials_view import registrable_servers

    servers = registrable_servers(db, TENANT)
    assert sorted(servers) == [LONE, SERVER]
    assert servers[SERVER]["credential_system"] == SYSTEM


def test_ddl_is_idempotent_and_widens_the_strategy_checks(db):
    from services.runtime.tools.mcp_credentials_ddl import apply_to as apply_creds
    from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

    for _ in range(2):
        apply_hub(db)
        apply_creds(db)
    with db.cursor() as cur:
        cur.execute("INSERT INTO mcp_usage_strategies (tenant_id, workflow_id, server_key, "
                    " token_strategy, updated_by) VALUES (%s, %s, %s, 'approver_pat', 't')",
                    (TENANT, WORKFLOW, SERVER))
    db.commit()
    with pytest.raises(Exception), db.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_system = 'Bad System' "
                    "WHERE tenant_id = %s AND server_key = %s", (TENANT, SERVER))
    db.rollback()


def test_pack_declares_the_credential_system_of_a_server(pg_store, db):
    """Stage-2 contract: ``mcp_servers[].credential_system`` (+ ``token_strategy``) of a pack
    land on the row; a silent pack keeps the row's; a non-slug is refused."""
    from services.runtime.workforce_seed import writers
    from services.runtime.workforce_seed.pack_v2 import SCHEMA_V2

    def _seed(server: dict) -> None:
        with pg_store._conn() as conn:
            writers._seed_servers(pg_store, conn, {"schema": SCHEMA_V2, "pack_id": "t",
                                                   "mcp_servers": [server]}, TENANT, {})
            conn.commit()

    def _system() -> str | None:
        with pg_store._conn() as conn:
            return pg_store._fetchone(conn, "SELECT credential_system FROM mcp_servers "
                                      "WHERE tenant_id = ? AND server_key = ?",
                                      (TENANT, LONE))["credential_system"]

    _seed({"server_key": LONE, "token_strategy": "runner_pat", "credential_system": "lone-sys"})
    assert _system() == "lone-sys"
    _seed({"server_key": LONE, "token_strategy": "runner_pat"})
    assert _system() == "lone-sys"
    with pytest.raises(Exception, match="credential_system"):
        _seed({"server_key": LONE, "credential_system": "Not A Slug"})


@pytest.mark.asyncio
async def test_registering_a_pat_resumes_only_that_persons_wait(pg_store, db, vault, wire,
                                                                monkeypatch):
    """R-11 a: the register route's tail (``view.registered``) clears the PAT wait of THAT
    person + system through the existing post-login resume path."""
    from services.api import _mcp_credentials_view as view
    from services.api import app as app_mod
    from services.api import routes_sessions_resume
    from services.runtime.operations.base import AwaitingLoginError
    from services.runtime.session_resume import pending_login_waits

    with pytest.raises(AwaitingLoginError):
        await mcp_call_mod.mcp_call(_ctx(pg_store, vault), run_id=RUN, step_id="s_read",
                                    server=SERVER, tool="search", arguments={"q": "x"},
                                    idempotency="none")
    signalled: list[str] = []

    async def _signal(run_id, *, payload):
        signalled.append(run_id)

    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions_resume, "_signal_run_login_ready", _signal)
    other = mc.register_credential(db, vault, tenant_id=TENANT, owner_sub=OWNER,
                                   server_key=WRITE, secret=PAT_OWNER, expires_at=future(),
                                   consent_text_version=CONSENT, actor=OWNER)
    await view.registered(other)                       # somebody else's PAT: no resume
    assert signalled == []
    mine = mc.register_credential(db, vault, tenant_id=TENANT, owner_sub=REQUESTER,
                                  server_key=WRITE, secret=PAT_RUNNER, expires_at=future(),
                                  consent_text_version=CONSENT, actor=REQUESTER)
    out = await view.registered(mine)
    assert signalled == [RUN] and PAT_RUNNER not in json.dumps(out)
    assert pending_login_waits(pg_store, tenant_id=TENANT, assignee=REQUESTER) == []


def test_decide_door_vaults_the_approvers_bearer(pg_store, db, vault, monkeypatch):
    """``POST /approvals/{id}/decide`` keeps the approver's bearer for this run + approval
    (what an ``approver_pat`` step presents); the worker reads it back, nobody else's slot."""
    from types import SimpleNamespace

    from services.api import routes_approvals, routes_sessions
    from services.runtime.tools.mcp_user_token import load_approver_token, load_user_token

    monkeypatch.setattr(routes_sessions, "_vault_instance", vault)
    _approve(db)
    routes_approvals._vault_approver_bearer(
        pg_store, RUN, "appr_t1", SimpleNamespace(credentials="approver-jwt"), APPROVER)
    assert load_approver_token(vault, tenant_id=TENANT, run_id=RUN, approval_id="appr_t1",
                               worker_id=WORKER) == "approver-jwt"
    assert load_user_token(vault, tenant_id=TENANT, run_id=RUN, worker_id=WORKER) is None


# ── T-20 (access-request-chat-self-service): reads made before / beside a run ─────────

@pytest.mark.asyncio
async def test_a_choices_source_presents_the_persons_pat_via_the_runtime_vault(
        db, vault, wire, monkeypatch):
    """The approval card / chat choices door (``mcp_options.load_options``) gives the hub
    the RUNTIME vault and the worker the read is made for. Red when either is dropped:
    the hub refuses "Không có kết nối dữ liệu/vault…" (vault) or "Không xác định được
    nhân viên số…" (worker) before any byte reaches the system."""
    from services.runtime import session_vault
    from services.runtime.tools.mcp_options import OptionsSourceError, load_options, parse_source

    _register(db, vault, REQUESTER, PAT_RUNNER)
    monkeypatch.setattr(session_vault, "runtime_vault", lambda: vault)
    source = parse_source({"server": SERVER, "tool": "search", "items": "/items",
                           "value": "id", "label": "name"}, default_server=None)
    with pytest.raises(OptionsSourceError, match="không trả về"):  # the stub lists nothing
        await load_options(db, tenant_id=TENANT, source=source, principal_token="runner-jwt",
                           principal_sub=REQUESTER, worker_id=WORKER)
    assert wire[0][0][HEADER] == PAT_RUNNER  # the person's own PAT reached the system


@pytest.mark.asyncio
async def test_a_link_read_in_chat_goes_through_the_same_read_door(db, vault, wire, monkeypatch):
    """``slot_derive.call_read_tool`` is the same door: runtime vault + worker ⇒ the
    requester's PAT (red when it calls the hub without them again)."""
    from services.runtime import session_vault
    from services.runtime.intent.slot_derive import ToolStep, call_read_tool

    _register(db, vault, REQUESTER, PAT_RUNNER)
    monkeypatch.setattr(session_vault, "runtime_vault", lambda: vault)
    output = await call_read_tool(db, ToolStep(SERVER, "search", (), "/items"), {},
                                  tenant_id=TENANT, principal_token="runner-jwt",
                                  principal_sub=REQUESTER, worker_id=WORKER)
    assert output == {"items": []} and wire[0][0][HEADER] == PAT_RUNNER


def test_a_chat_read_is_made_for_the_workers_own_workflow(db):
    from services.runtime.intent.slot_options import workflow_worker

    assert workflow_worker(db, f"workflow:{WORKFLOW}", tenant_id=TENANT) == WORKER
    assert workflow_worker(db, "workflow:wf_nope", tenant_id=TENANT) is None
    assert workflow_worker(db, f"workflow:{WORKFLOW}", tenant_id="other") is None


def _unattended(conn, initiator: str = "handoff") -> None:
    """The run was minted by a trigger/handoff (#2473): it acts for REQUESTER, nobody signed in."""
    with conn.cursor() as cur:
        cur.execute("UPDATE runs SET initiator = %s WHERE run_id = %s", (initiator, RUN))
    conn.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("initiator", ["handoff", "ticket_poll", "scheduler"])
async def test_unattended_runner_uses_own_pat_and_the_service_jwt(
        db, vault, wire, monkeypatch, initiator):
    """Spec runner-pat-unattended R-1: a ``runner_pat`` step of a run nobody started by hand
    presents the acting person's OWN PAT + the service JWT, never waits on a Portal login.
    Red when reverted: the expired runner bearer raised PersonSessionExpired."""
    from services.runtime.tools import mcp_gateway_identity, mcp_person_pat

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt-" + tenant)
    monkeypatch.setattr(mcp_person_pat, "bearer_expired", lambda token: token == "stale-jwt")
    _register(db, vault, OWNER, PAT_OWNER)
    cred = _register(db, vault, REQUESTER, PAT_RUNNER)
    _unattended(db, initiator)
    outcome = await _call(db, vault, principal_token="stale-jwt")
    sent = wire[0][0]
    assert sent[HEADER] == PAT_RUNNER and sent["Authorization"] == "Bearer svc-jwt-" + TENANT
    assert (outcome.identity.sub, outcome.identity.credential_id) == (REQUESTER, cred)


@pytest.mark.asyncio
async def test_unattended_runner_never_uses_a_personal_only_pat(db, vault, wire, monkeypatch):
    """R-2: a PAT registered under the personal-only consent is not used on an unattended run —
    a resolvable missing-PAT wait for that person, nothing sent, nobody else's PAT."""
    from services.runtime.tools import mcp_gateway_identity

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt")
    _register(db, vault, OWNER, PAT_OWNER)
    cred = _register(db, vault, REQUESTER, PAT_RUNNER)
    with db.cursor() as cur:
        cur.execute("UPDATE mcp_credentials SET consent_text_version = %s WHERE id = %s",
                    (mc.PERSONAL_PAT_CONSENT_VERSION, cred))
    db.commit()
    _unattended(db)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault)
    assert caught.value.person == REQUESTER and wire[0] == []


@pytest.mark.asyncio
async def test_attended_runner_still_needs_their_own_session(db, vault, wire, monkeypatch):
    """R-3: a run a person started keeps presenting THEIR bearer — an expired one is the
    existing sign-in wait, never the service JWT."""
    from services.runtime.tools import mcp_person_pat
    from services.runtime.tools.mcp_person_session import PersonSessionExpired

    monkeypatch.setattr(mcp_person_pat, "bearer_expired", lambda token: token == "stale-jwt")
    _register(db, vault, REQUESTER, PAT_RUNNER)
    with pytest.raises(PersonSessionExpired):
        await _call(db, vault, principal_token="stale-jwt")
    assert wire[0] == []
