"""spec cross-tenant-staff T-3 — a person's HOME credential on another tenant's run.

``*_pg``: real PostgreSQL clone + real DDL + the in-memory vault double, through the real hub
(only the wire is stubbed) — R-5 (home PAT under a grant), AD-1 (the run tenant's PAT wins),
R-4 / R-7 (revoked / never granted), R-8 (one audit event per cross-tenant use), R-6 (an SSO
bearer of the home tenant). Pure: the bearer-tenant guard and the R-11 park refusal.
Red when reverted:
  * no home PAT fallback        → ``test_home_pat_under_a_grant_serves_the_run_tenant_pg``
  * run tenant PAT not first    → ``test_pat_in_the_run_tenant_still_wins_pg``
  * revoke not enforced per call→ ``test_revoked_grant_is_a_final_refusal_pg``
  * bearer tenant not checked   → ``test_session_of_another_tenant_needs_a_grant``
  * a wait nobody can clear     → ``test_park_refuses_a_person_of_another_home_without_grant``
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
from types import SimpleNamespace

import pytest

from services.runtime.workers import cross_tenant_staff as xts

HOME, RUN_TENANT = "long_chau", "fptshop"   # the seed's run lives in fptshop
PERSON = "monitor.lc"
LEAD = "lead.ams"
PAT_HOME = "pat-home-HHHH1111HHHH2222"     # synthetic, test-only
PAT_HERE = "pat-here-RRRR3333RRRR4444"


def _jwt(chain: str, exp: float | None = None) -> str:
    """A synthetic, unsigned JWT-shaped string (test-only, not a credential)."""
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    claims = {"exp": int(exp or time.time() + 3600), "sub": PERSON,
              "groups": [f"/chains/{chain}"]}
    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


def _grant_obj(status: str = "active") -> xts.Grant:
    return xts.Grant(id="xts_g", tenant_id=HOME, person_sub=PERSON, target_tenant=RUN_TENANT,
                     status=status, dept_key="ams", source="lead", granted_by=LEAD,
                     granted_at=None, revoked_by=LEAD if status == "revoked" else None,
                     revoked_at=None, revoke_note=None)


# ── pure: the bearer tenant guard (R-6) ─────────────────────────────────────

def test_bearer_tenant_reads_the_single_chain_group():
    from services.runtime.tools.mcp_person_pat_home import bearer_tenant

    assert bearer_tenant(_jwt(HOME)) == HOME
    assert bearer_tenant("opaque-dev-token") is None and bearer_tenant(None) is None


def test_session_of_another_tenant_needs_a_grant(monkeypatch):
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_person_pat_home import guard_session

    policy = SimpleNamespace(tenant_id=RUN_TENANT, server_key="aegis", tool_name="get_issue")
    used: list = []
    monkeypatch.setattr(xts, "record_use", lambda conn, **kw: used.append(kw))
    state = {"access": xts.Access("none")}
    monkeypatch.setattr(xts, "access", lambda conn, **kw: state["access"])
    usage = {"run_id": "r1", "usage_id": "s1"}

    guard_session(None, policy, person=PERSON, bearer=_jwt(RUN_TENANT), usage=usage)
    guard_session(None, policy, person=PERSON, bearer="opaque", usage=usage)
    assert used == []  # same tenant / unreadable: nothing to check (AD-4)
    with pytest.raises(McpCallError) as never:
        guard_session(None, policy, person=PERSON, bearer=_jwt(HOME), usage=usage)
    assert getattr(never.value, "final", False) and xts.SCREEN_LABEL in str(never.value)
    state["access"] = xts.Access("revoked", _grant_obj("revoked"))
    with pytest.raises(McpCallError) as gone:
        guard_session(None, policy, person=PERSON, bearer=_jwt(HOME), usage=usage)
    assert "đã bị gỡ quyền" in str(gone.value)
    state["access"] = xts.Access("active", _grant_obj())
    guard_session(None, policy, person=PERSON, bearer=_jwt(HOME), usage=usage)
    assert [u["kind"] for u in used] == ["session"] and used[0]["run_id"] == "r1"
    assert _jwt(HOME) not in repr(used)  # never the token


# ── pure: R-11 a wait only for a person who can clear it ────────────────────

class _Store:
    def _conn(self):
        class _C:
            def __enter__(self):
                return object()

            def __exit__(self, *a):
                return False
        return _C()


@pytest.fixture
def park(monkeypatch):
    from services.runtime import session_resume

    parked: list = []

    async def _park(store, **kw):
        parked.append(kw)
        raise RuntimeError("AwaitingLoginError")

    monkeypatch.setattr(session_resume, "park_and_raise_awaiting_login", _park)
    state = {"identity": ({"ams.operator"}, HOME), "access": xts.Access("none")}
    monkeypatch.setattr(xts, "home_identity", lambda sub: state["identity"])
    monkeypatch.setattr(xts, "access", lambda conn, **kw: state["access"])
    return state, parked


def _missing():
    from services.runtime.tools.mcp_person_pat import PersonPatMissing

    return PersonPatMissing("x", person=PERSON, system="jira", label="Jira")


def _run(exc):
    from services.runtime.tools.mcp_person_pat import park_if_person_wait

    return asyncio.run(park_if_person_wait(exc, _Store(), run_id="r1", tenant_id=RUN_TENANT,
                                           step_id="s1", worker_id="wk"))


def test_park_refuses_a_person_of_another_home_without_grant(park):
    state, parked = park
    refusal = _run(_missing())
    assert refusal is not None and getattr(refusal, "final", False)
    assert HOME in str(refusal) and RUN_TENANT in str(refusal) and parked == []
    state["access"] = xts.Access("revoked", _grant_obj("revoked"))
    assert "đã bị gỡ quyền" in str(_run(_missing())) and parked == []


def test_park_keeps_the_wait_for_a_granted_or_home_person(park):
    from services.runtime.tools.mcp_person_session import PersonSessionExpired

    state, parked = park
    state["access"] = xts.Access("active", _grant_obj())
    with pytest.raises(RuntimeError):
        _run(_missing())  # granted, no PAT anywhere ⇒ the "Cần đăng ký PAT" wait (R-7 c)
    state["identity"] = ({"ams.operator"}, RUN_TENANT)
    state["access"] = xts.Access("none")
    with pytest.raises(RuntimeError):
        _run(PersonSessionExpired(PERSON, item_actor=True))  # home tenant: as before
    state["identity"] = None
    with pytest.raises(RuntimeError):
        _run(_missing())  # not a directory user: the old wait (AD-12)
    assert len(parked) == 3 and parked[0]["source_system"] == "mcp-pat:jira"


def test_park_directory_down_propagates(park, monkeypatch):
    from services.runtime.keycloak_client import DirectoryUnavailableError

    def _down(sub):
        raise DirectoryUnavailableError("keycloak down")

    monkeypatch.setattr(xts, "home_identity", _down)
    with pytest.raises(DirectoryUnavailableError):
        _run(_missing())


# ── PG through the hub ──────────────────────────────────────────────────────

COMMENT = "comment-write"


def _copy_to(cur, table: str, tenant: str, suffix: str) -> None:
    cur.execute(
        f"INSERT INTO {table} SELECT (jsonb_populate_record(NULL::{table}, to_jsonb(t) || "
        "jsonb_build_object('id', t.id || %s::text, 'tenant_id', %s::text))).* FROM "
        f"{table} t WHERE t.tenant_id = %s", (suffix, tenant, RUN_TENANT))


@pytest.fixture
def db(pg_conn, monkeypatch):
    from services.runtime import directory_subject
    from services.runtime.migrations.cross_tenant_staff import apply_postgres
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_person_pat import ITEM_ACTOR_PAT

    from ._mcp_credentials_support import HEADER, SERVER, mcp_step, seed

    step = mcp_step("s_cmt", "search", "tracker-search")
    step["inputs"]["server"] = COMMENT
    seed(pg_conn, strategy="skill_owner_secret", definition={"steps": [step]})
    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers, transport, "
            " credential_system) VALUES (%s, %s, %s, 'Tracker (write)', "
            " 'http://tracker.svc.cluster.local:8000', %s, 'L0', 30, %s::jsonb, "
            " 'aegis', 'tracker')",
            (f"mcps_{COMMENT}", RUN_TENANT, COMMENT, ITEM_ACTOR_PAT,
             json.dumps({HEADER: "secret"})))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema,"
            " output_schema, effects, delegation_level, idempotency) SELECT %s, tenant_id, %s,"
            " tool_name, input_schema, output_schema, effects, delegation_level, idempotency "
            " FROM mcp_server_tools WHERE tenant_id = %s AND server_key = %s",
            (f"mcpt_{COMMENT}", COMMENT, RUN_TENANT, SERVER))
        cur.execute("UPDATE mcp_servers SET credential_system = 'tracker' "
                    "WHERE tenant_id = %s AND server_key = %s", (RUN_TENANT, SERVER))
        _copy_to(cur, "mcp_servers", HOME, "_lc")       # the same system exists at home
        _copy_to(cur, "mcp_server_tools", HOME, "_lc")
    pg_conn.commit()
    mcp_policy.invalidate_policy_cache()
    monkeypatch.setattr(directory_subject, "subject_of", lambda ref: ref)
    return pg_conn


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.fixture
def wire(monkeypatch):
    from services.runtime.tools import http_gateway, mcp_gateway_identity, mcp_wire

    # item_actor_pat presents the platform service JWT on the aegis hop; the harness has no
    # runtime client secret, so stub it exactly like test_mcp_person_pat.py does (hermetic).
    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", lambda tenant: "svc-jwt-" + tenant)
    sent: list[dict] = []

    async def _post_once(endpoint, body, headers, *, timeout_s):
        sent.append(dict(headers))
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return sent


def _register(conn, vault, tenant: str, secret: str, consent: str | None = None) -> str:
    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.tools.mcp_person_pat import AUTO_COMMENT_CONSENT_VERSION

    from ._mcp_credentials_support import SERVER, future

    return mc.register_credential(
        conn, vault, tenant_id=tenant, owner_sub=PERSON, server_key=SERVER, secret=secret,
        expires_at=future(), consent_text_version=consent or AUTO_COMMENT_CONSENT_VERSION,
        actor=PERSON)["id"]


async def _call(conn, vault):
    from services.runtime.tools import mcp_client_hub

    from ._mcp_credentials_support import REQUESTER, RUN, WORKER

    return await mcp_client_hub.call_tool(
        conn, tenant_id=RUN_TENANT, server_key=COMMENT, tool_name="search",
        arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_cmt",
        principal_sub=REQUESTER, worker_id=WORKER, item_actor_sub=PERSON)


def _used(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, payload_json FROM audit_events "
                    "WHERE event_type = 'people.cross_tenant.used' ORDER BY id")
        return [dict(r) for r in cur.fetchall()]


def _give(conn) -> xts.Grant:
    return xts.grant(conn, home_tenant=HOME, person_sub=PERSON, target_tenant=RUN_TENANT,
                     actor=LEAD, dept_key="ams")[0]


@pytest.mark.asyncio
async def test_home_pat_under_a_grant_serves_the_run_tenant_pg(db, vault, wire):
    from ._mcp_credentials_support import HEADER

    cred = _register(db, vault, HOME, PAT_HOME)
    g = _give(db)
    outcome = await _call(db, vault)
    assert wire[0][HEADER] == PAT_HOME
    assert (outcome.identity.sub, outcome.identity.credential_id) == (PERSON, cred)
    used = _used(db)
    assert len(used) == 1 and used[0]["tenant_id"] == RUN_TENANT
    assert used[0]["payload_json"]["grant_id"] == g.id
    assert used[0]["payload_json"]["kind"] == "pat" and PAT_HOME not in json.dumps(used)
    assert set(used[0]["payload_json"]) == {  # ids only — no token, no PII (OQ-12)
        "grant_id", "person_sub", "home_tenant", "server_key", "tool_name", "kind", "run_id",
        "step_id"}
    listed = xts.list_for_lead(db, home_tenant=HOME, people=[PERSON])[PERSON]
    assert listed[0].id == g.id and listed[0].last_used_at is not None  # the lead sees it


@pytest.mark.asyncio
async def test_pat_in_the_run_tenant_still_wins_pg(db, vault, wire):
    from ._mcp_credentials_support import HEADER

    _register(db, vault, HOME, PAT_HOME)
    here = _register(db, vault, RUN_TENANT, PAT_HERE)
    _give(db)
    outcome = await _call(db, vault)
    assert wire[0][HEADER] == PAT_HERE and outcome.identity.credential_id == here
    assert _used(db) == []  # AD-1: not a cross-tenant use


@pytest.mark.asyncio
async def test_no_grant_never_reads_the_home_pat_pg(db, vault, wire):
    from services.runtime.tools.mcp_person_pat import PersonPatMissing

    _register(db, vault, HOME, PAT_HOME)
    with pytest.raises(PersonPatMissing) as caught:
        await _call(db, vault)
    assert xts.SCREEN_LABEL in str(caught.value) and wire == []


@pytest.mark.asyncio
async def test_revoked_grant_is_a_final_refusal_pg(db, vault, wire):
    from services.runtime.tools.mcp_client_hub import McpCallError

    _register(db, vault, HOME, PAT_HOME)
    g = _give(db)
    await _call(db, vault)
    xts.revoke(db, vault, home_tenant=HOME, grant_id=g.id, actor=LEAD, note="hết dự án")
    with pytest.raises(McpCallError) as caught:
        await _call(db, vault)
    assert getattr(caught.value, "final", False) and "đã bị gỡ quyền" in str(caught.value)
    assert LEAD in str(caught.value) and len(wire) == 1  # the next call never went out


@pytest.mark.asyncio
async def test_home_pat_without_auto_consent_is_not_used_unattended_pg(db, vault, wire):
    from services.runtime.tools.mcp_credentials import PERSONAL_PAT_CONSENT_VERSION
    from services.runtime.tools.mcp_person_pat import PersonPatMissing

    _register(db, vault, HOME, PAT_HOME, consent=PERSONAL_PAT_CONSENT_VERSION)
    _give(db)
    with pytest.raises(PersonPatMissing):
        await _call(db, vault)
    assert wire == []


def test_item_actor_sso_bearer_of_home_needs_a_grant_pg(db, vault):
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_item_actor_sso import item_actor_sso_identity
    from services.runtime.tools.mcp_user_token import store_actor_token

    from ._mcp_credentials_support import RUN, SERVER, WORKER

    token = _jwt(HOME)
    store_actor_token(vault, tenant_id=RUN_TENANT, run_id=RUN, person=PERSON, token=token,
                      worker_id=WORKER)
    mcp_policy.invalidate_policy_cache()
    policy = mcp_policy.resolve_tool_policy(db, tenant_id=RUN_TENANT, server_key=SERVER,
                                            tool_name="search")
    usage = {"run_id": RUN, "usage_id": "s_read", "item_actor_sub": PERSON}
    with pytest.raises(McpCallError) as caught:
        item_actor_sso_identity(policy, vault=vault, worker_id=WORKER, conn=db, usage=usage)
    assert getattr(caught.value, "final", False) and HOME in str(caught.value)
    _give(db)
    identity = item_actor_sso_identity(policy, vault=vault, worker_id=WORKER, conn=db,
                                       usage=usage)
    assert (identity.sub, identity.token) == (PERSON, token)
    assert [u["payload_json"]["kind"] for u in _used(db)] == ["session"]
