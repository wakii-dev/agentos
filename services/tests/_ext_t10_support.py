"""Shared fixtures of the T-10 hub tests (spec mcp-external-gateway): a tenant with the
``meta-pages`` vendor server in the external zone, its seed profile, one vendor connection
bound to two skill usages (a read and a write), a workflow + run whose definition has an
approval between the read and the write.

Real PostgreSQL clone + real DDL/writers, the in-memory vault double (production vault
policy), the guard model doubled at its LLM seam. The only network stand-in is
``mcp_wire.call_tool`` (the ONE MCP wire), which records what the hub sent.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.migrations.mcp_credentials import apply_postgres as apply_credentials
from services.runtime.migrations.vendor_oauth import apply_postgres as apply_oauth
from services.runtime.migrations.vendor_profiles import apply_postgres as apply_profiles
from services.runtime.migrations.worker_service_grants import apply_postgres as apply_grants
from services.runtime.tools import mcp_policy, mcp_wire
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools import vendor_oauth_store as vstore
from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub

TENANT = "fptshop"
SERVER = "meta-pages"
OWNER = "owner.ext10"
REQUESTER = "requester.ext10"
WORKER = "wk_ext10"
WORKFLOW = "wf_ext10"
RUN = "run_ext10"
EXT_URL = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"
#: Synthetic, test-only values (never real).
VENDOR_TOKEN = "SAMPLE-T10-PAGE-TOKEN-aaaa1111bbbb"
EXT_BEARER = "SAMPLE-T10-EXT-BEARER-cccc2222"
ACCOUNT = "1000200030004000"
ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "tools/mcp_mock/fixtures/meta-pages.json").read_text("utf-8"))
MARKETING = "Cảm ơn anh chị đã quan tâm! Tuần này giảm 10% cho phụ kiện tại cửa hàng."
WRITE_ARGS = {"comment_id": "CMT-1001_2002", "text": MARKETING}


def _step(step_id: str, tool: str, effects: str, **extra) -> dict:
    return {"id": step_id, "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": step_id, "server": SERVER, "tool": tool,
                       "idempotency": "run_step" if effects == "write" else "none",
                       "compiled_effects": effects, "arguments": {}},
            "mcp_for": {"skill_id": f"pages-{tool}", "skill_type": "fetch",
                        "op_id": "o1", "op_kind": "tool_call" if effects == "write"
                        else "fetch"}, **extra}


#: read comments → approval → reply (the R-7 shape: a person between read and write).
DEFINITION = {"steps": [
    _step("read", "list_comments", "read"),
    {"id": "approve", "type": "approval", "depends_on": ["read"]},
    _step("reply", "reply_comment", "write", depends_on=["approve"],
          data_classes=["marketing_public"]),
]}


def seed(conn, *, definition: dict | None = None, data_classes=("customer_contact",)) -> str:
    """Schema + rows; returns the vendor credential id (bound to ``read`` and ``reply``)."""
    from services.runtime.tools.vendor_profiles import seed_profiles

    for apply in (apply_hub, apply_grants, apply_credentials, apply_profiles, apply_oauth):
        apply(conn)
    seed_profiles(conn, ROOT / "services/runtime/workforce_seed/vendor_profiles")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers, zone) "
            "VALUES ('mcps_ext10', %s, %s, 'Meta Pages', %s, 'skill_owner_secret', 'L0', 30, "
            " %s::jsonb, 'external')",
            (TENANT, SERVER, EXT_URL, json.dumps({"X-Vendor-Token": "secret"})))
        for tool in FIXTURE["tools"]:
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                " input_schema, output_schema, effects, delegation_level, idempotency, "
                " annotations) VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, "
                " %s::jsonb)",
                (f"mcpt_ext10_{tool['name']}", TENANT, SERVER, tool["name"],
                 json.dumps(tool["input_schema"]), json.dumps(tool["output_schema"]),
                 tool["effects"], tool.get("delegation_level") or "L3",
                 "run_step" if tool["effects"] == "write" else "none",
                 json.dumps(tool.get("annotations") or {})))
        cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub) "
                    "VALUES (%s, %s, 'An CSKH', %s)", (WORKER, TENANT, OWNER))
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, "
            " definition_json, data_classes) VALUES (%s, %s, 'Trả lời bình luận', %s, %s, "
            " %s::jsonb, %s::jsonb)",
            (WORKFLOW, TENANT, WORKER, OWNER, json.dumps(definition or DEFINITION),
             json.dumps(list(data_classes))))
        cur.execute(
            "INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, "
            " initiator) VALUES (%s, %s, %s, %s, 'running', %s)",
            (RUN, TENANT, WORKFLOW, WORKER, f"user:{REQUESTER}"))
    conn.commit()
    mcp_policy.invalidate_policy_cache()
    return ""


def connect(conn, vault, usages=("read", "reply")) -> str:
    cred_id, _ = vstore.upsert_connection(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER,
        account={"account_ref": ACCOUNT, "account_kind": "page", "display_name": "Trang test",
                 "access_token": VENDOR_TOKEN, "refresh_token": None, "expires_in": None,
                 "scopes": ["pages_read_engagement"]},
        label="Trang test", consent_text_version="vendor-oauth-consent-v1", actor=OWNER)
    conn.commit()
    for usage in usages:
        mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                           usage_id=usage, server_key=SERVER, credential_id=cred_id,
                           actor=OWNER)
    return cred_id


def approve(conn, *, arguments: dict, decided_by: str = "cskh.lead",
            step_id: str = "reply", external: bool = True) -> None:
    from services.runtime.tools.mcp_egress_bindings import bound_account
    from services.runtime.tools.mcp_egress_guard import BINDINGS_KEY, approval_binding

    # T-13 A7: the hash binds the vendor connection the write is sent as (as bindings_for).
    account = bound_account(conn, tenant_id=TENANT, server_key=SERVER, usage_id=step_id,
                            run_id=RUN)
    binding = approval_binding(step_id=step_id, server_key=SERVER, tool_name="reply_comment",
                               arguments=arguments,
                               untrusted_sources=("read",) if external else (),
                               account=account)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            " payload_json, decided_by, decided_at, created_at) VALUES ('ap-ext10', %s, "
            " 'approve', 'lead', 'approved', %s::jsonb, %s, NOW(), NOW())",
            (RUN, json.dumps({BINDINGS_KEY: [binding]}), decided_by))
    conn.commit()


class Wire:
    """Stand-in for ``mcp_wire.call_tool``: records every call, answers per tool."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.answers: dict[str, object] = {}

    async def __call__(self, endpoint, name, arguments, *, token, timeout_s, repeatable,
                       idempotency_key=None, extra_headers=None):
        self.calls.append({"endpoint": endpoint, "name": name, "arguments": dict(arguments),
                           "token": token, "repeatable": repeatable,
                           "idempotency_key": idempotency_key,
                           "headers": dict(extra_headers or {})})
        answer = self.answers.get(name)
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        if name.endswith("list_comments"):
            return {"provenance": "external_untrusted", "comments": []}
        return {"reply_id": "R-1"}


class GuardLLM:
    def __init__(self) -> None:
        self.calls = 0

    def complete(self, **_kw):
        self.calls += 1
        return SimpleNamespace(text='{"label":"allow","category":"none"}', model="test-guard",
                               provider="openai_compat")


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.fixture
def wire(monkeypatch):
    from services.runtime.ai.guard import engine
    from services.runtime.tools import mcp_external_identity

    double = Wire()
    monkeypatch.setattr(mcp_wire, "call_tool", double)
    monkeypatch.setattr(mcp_external_identity, "external_bearer", lambda tenant: EXT_BEARER)
    monkeypatch.setattr(engine, "_llm_service", lambda: GuardLLM())
    monkeypatch.setattr(engine, "_redis", lambda: None)
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", EXT_URL)
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL",
                       "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp")
    return double


def ctx(store, vault) -> dict:
    return {"store": store, "run_id": RUN, "vars": {"chain": TENANT}, "vault": vault,
            "inputs": {"initiator": REQUESTER, "worker_id": WORKER}}
