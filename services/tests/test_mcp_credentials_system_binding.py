"""Owner binding across servers sharing one ``credential_system`` (spec
owner-binding-credential-system, R-12).

Red when reverted:
  * writer rule → ``test_credential_of_server_a_binds_usage_of_server_b_same_system``
  * other system / NULL stays refused → ``test_other_system_is_server_mismatch`` /
    ``test_null_system_matches_only_its_own_server``
  * readiness rule → ``test_bound_usage_of_server_b_is_ready``
  * run time → ``test_call_sends_server_b_header``
"""
from __future__ import annotations

import json

import pytest

from services.runtime.tools import mcp_client_hub
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.mcp_credentials_resolve import missing_credentials, serves_server

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    HEADER,
    OWNER,
    PAT,
    REQUESTER,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    captured,
    future,
    mcp_step,
    seed,
    vault,
)

SERVER_B = "tracker-write"
HEADER_B = "X-Write-Token"


def _step_b(step_id: str) -> dict:
    step = mcp_step(step_id, "search", "tracker-write")
    step["inputs"]["server"] = SERVER_B
    return step


@pytest.fixture
def sys_db(pg_conn):
    seed(pg_conn, definition={"steps": [mcp_step("s_a", "search", "tracker-search"),
                                        _step_b("s_b")]})
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) "
            "VALUES ('mcps_trw', %s, %s, 'Tracker ghi', 'http://tracker.svc.cluster.local:8000',"
            " 'skill_owner_secret', 'L0', 30, %s::jsonb)",
            (TENANT, SERVER_B, json.dumps({HEADER_B: "secret"})))
        cur.execute("INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                    " input_schema, output_schema, effects, delegation_level, idempotency) "
                    "SELECT 'mcpt_trw', tenant_id, %s, tool_name, input_schema, output_schema, "
                    " effects, delegation_level, idempotency FROM mcp_server_tools "
                    "WHERE id = 'mcpt_tr'", (SERVER_B,))
    pg_conn.commit()
    return pg_conn


def _systems(conn, a: str | None, b: str | None) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_system = %s WHERE server_key = %s",
                    (a, SERVER))
        cur.execute("UPDATE mcp_servers SET credential_system = %s WHERE server_key = %s",
                    (b, SERVER_B))
    conn.commit()


def _cred(conn, vault) -> str:
    return mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)["id"]


def _bind_b(conn, vault, cred_id):
    return mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                              usage_id="s_b", server_key=SERVER_B, credential_id=cred_id,
                              actor=OWNER)


def test_rule_table():
    assert serves_server("a", None, "a", None)
    assert serves_server("a", "jira", "b", "jira")
    assert not serves_server("a", "jira", "b", "conf")
    assert not serves_server("a", None, "b", None)


def test_credential_of_server_a_binds_usage_of_server_b_same_system(sys_db, vault):
    _systems(sys_db, "tracker", "tracker")
    assert _bind_b(sys_db, vault, _cred(sys_db, vault))["server_key"] == SERVER_B
    bound = mc.bind_credential_for_server(sys_db, vault, tenant_id=TENANT, worker_id=WORKER,
                                          server_key=SERVER_B, credential_id=_cred(sys_db, vault),
                                          actor=OWNER)
    assert [b["usage_id"] for b in bound] == ["s_b"]


def test_other_system_is_server_mismatch(sys_db, vault):
    _systems(sys_db, "tracker", "other")
    with pytest.raises(mc.CredentialRefused, match="server_mismatch"):
        _bind_b(sys_db, vault, _cred(sys_db, vault))


def test_null_system_matches_only_its_own_server(sys_db, vault):
    _systems(sys_db, None, None)
    cred = _cred(sys_db, vault)
    with pytest.raises(mc.CredentialRefused, match="server_mismatch"):
        _bind_b(sys_db, vault, cred)
    sys_db.rollback()
    mc.bind_credential(sys_db, vault, tenant_id=TENANT, workflow_id=WORKFLOW, usage_id="s_a",
                       server_key=SERVER, credential_id=cred, actor=OWNER)


def test_bound_usage_of_server_b_is_ready(sys_db, vault):
    _systems(sys_db, "tracker", "tracker")
    _bind_b(sys_db, vault, _cred(sys_db, vault))
    with sys_db.cursor() as cur:
        cur.execute("SELECT definition_json FROM workflows WHERE id = %s", (WORKFLOW,))
        definition = cur.fetchone()["definition_json"]
    gaps = {r["usage_id"] for r in missing_credentials(
        sys_db, tenant_id=TENANT, workflow_id=WORKFLOW, definition=definition)}
    assert gaps == {"s_a"}
    _systems(sys_db, "tracker", "other")  # system moved apart ⇒ readiness refuses
    assert {r["usage_id"]: r["reason"] for r in missing_credentials(
        sys_db, tenant_id=TENANT, workflow_id=WORKFLOW, definition=definition)}["s_b"] == \
        "server_mismatch"


@pytest.mark.asyncio
async def test_call_sends_server_b_header(sys_db, vault, captured):
    _systems(sys_db, "tracker", "tracker")
    cred = _cred(sys_db, vault)
    _bind_b(sys_db, vault, cred)
    out = await mcp_client_hub.call_tool(
        sys_db, tenant_id=TENANT, server_key=SERVER_B, tool_name="search",
        arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_b",
        principal_token="requester-jwt", principal_sub=REQUESTER)
    sent = captured[0]["headers"]
    assert sent[HEADER_B] == PAT and HEADER not in sent
    assert out.identity.credential_id == cred
