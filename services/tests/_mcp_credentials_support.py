"""Shared fixtures for the ``skill_owner_secret`` tests (mcp-enabler T-4/T-5, R-12).

Real PostgreSQL clone (``pg_store`` / ``pg_conn``), real DDL, the in-memory vault
double (policy = production ``service_read_denied``). The only stub is the canonical
outbound door ``http_gateway.fetch``.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.migrations.mcp_credentials import apply_postgres as apply_credentials
from services.runtime.migrations.worker_service_grants import apply_postgres as apply_grants
from services.runtime.tools import http_gateway, mcp_policy
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
SERVER = "tracker"
HEADER = "X-Upstream-Token"
OWNER = "owner.sub"
NEW_OWNER = "next.owner"
REQUESTER = "requester.sub"
WORKER = "wk_cred_test"
WORKFLOW = "wf_cred_test"
RUN = "run_cred_test"
CONSENT = "consent-v1"
#: Synthetic, test-only "PAT" values (not secrets).
PAT = "pat-owner-AAAA1111BBBB2222"
PAT_2 = "pat-owner-CCCC3333DDDD4444"

IN_SCHEMA = {"type": "object", "properties": {"q": {"type": "string"}}}
OUT_SCHEMA = {"type": "object", "required": ["items"],
              "properties": {"items": {"type": "array"}}}


def mcp_step(step_id: str, tool: str, skill_id: str) -> dict:
    """A compiled MCP step (the stored shape ``ai.mcp_step.compile_mcp_step`` emits)."""
    return {"id": step_id, "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": step_id, "server": SERVER, "tool": tool,
                       "idempotency": "none", "compiled_effects": "read",
                       "arguments": {}},
            "mcp_for": {"skill_id": skill_id, "skill_type": "fetch", "op_id": "o1",
                        "op_kind": "fetch"}}


#: Two usages of the SAME shared skill definition, one of another skill.
DEFINITION = {"steps": [mcp_step("s_search_a", "search", "tracker-search"),
                        mcp_step("s_search_b", "search", "tracker-search"),
                        {"id": "s_note", "type": "activity", "activity": "notify"}]}


def future(days: int = 30) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=days)


def seed(conn, *, headers: dict | None = None, strategy: str = "skill_owner_secret",
         definition: dict | None = None) -> None:
    apply_hub(conn)
    apply_grants(conn)
    apply_credentials(conn)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers) "
            "VALUES ('mcps_tr', %s, %s, 'Tracker', 'http://tracker.svc.cluster.local:8000', "
            " %s, 'L0', 30, %s::jsonb)",
            (TENANT, SERVER, strategy, json.dumps({HEADER: "secret"} if headers is None
                                                  else headers)))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_tr', %s, %s, 'search', %s::jsonb, %s::jsonb, 'read', 'L0', "
            " 'none')", (TENANT, SERVER, json.dumps(IN_SCHEMA), json.dumps(OUT_SCHEMA)))
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub) "
                    "VALUES (%s, %s, 'An Tra Cứu', %s)", (WORKER, TENANT, OWNER))
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, "
            " definition_json) VALUES (%s, %s, 'Tra cứu', %s, %s, %s::jsonb)",
            (WORKFLOW, TENANT, WORKER, OWNER, json.dumps(definition or DEFINITION)))
        cur.execute(
            "INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, "
            " initiator) VALUES (%s, %s, %s, %s, 'running', %s)",
            (RUN, TENANT, WORKFLOW, WORKER, f"user:{REQUESTER}"))
    conn.commit()
    mcp_policy.invalidate_policy_cache()


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.fixture
def cred_db(pg_conn):
    seed(pg_conn)
    return pg_conn


@pytest.fixture
def captured(monkeypatch):
    """Record what the hub sent through the canonical door."""
    calls: list[dict] = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        calls.append({"url": url, "headers": dict(headers or {}), "policy": policy})
        return HttpFetchResult(status_code=200, body=b'{"items": []}')

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls
