"""#2511 (vận hành 26/11, WF-W1-01 phiếu «Chạy tiếp ticket … và chọn Monitor?») — an approval-card
choices source on a READ server (``jira``) borrows the owner credential of the gated step of the
same connection system, which is BOUND on the sibling write server (``jira-write``).

Before: ``owner_usage`` chose the gated step (``credential_serves``) but the hub looked its binding
up by the READ server ⇒ «Kỹ năng … chưa có kết nối Jira — chủ sở hữu cần đăng ký» although the
workflow was fully connected.

Red when reverted:
  * ``owner_usage`` names the server the usage is bound on (``usage_server``);
  * the choices load with the OWNER's credential through that binding;
  * the binding is still the usage's own (R-7) and its credential must serve the read server
    (R-12): a sibling of ANOTHER system is refused ``server_mismatch``, nothing sent.
Real PostgreSQL + real hub; the only stub is ``http_gateway.fetch``.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.runtime.tools import http_gateway, mcp_client_hub
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_options import call_read, owner_usage

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    HEADER,
    IN_SCHEMA,
    OUT_SCHEMA,
    OWNER,
    PAT,
    RUN,
    SERVER,
    TENANT,
    WORKER,
    WORKFLOW,
    future,
    seed,
    vault,
)

WRITE = "tracker-write"
SYSTEM = "trackersys"


def _write_step(step_id: str, depends_on: list[str]) -> dict:
    return {"id": step_id, "type": "activity", "activity": "mcp_call", "depends_on": depends_on,
            "inputs": {"step_id": step_id, "server": WRITE, "tool": "add_comment",
                       "idempotency": "none", "compiled_effects": "write", "arguments": {}},
            "mcp_for": {"skill_id": "tracker-comment", "skill_type": "action", "op_id": "o1",
                        "op_kind": "write"}}


DEFINITION = {"steps": [{"id": "appr", "type": "approval", "depends_on": []},
                        _write_step("s_comment", ["appr"])]}


def _sibling(conn, *, system: str = SYSTEM) -> None:
    """``tracker`` (read) + ``tracker-write`` of ``system``; the read server stays in SYSTEM."""
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_system = %s WHERE tenant_id = %s "
                    "AND server_key = %s", (SYSTEM, TENANT, SERVER))
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, delegation_level, timeout_s, credential_headers, credential_system) "
            "VALUES ('mcps_trw', %s, %s, 'Tracker ghi', 'http://tracker.svc.cluster.local:8000', "
            " 'skill_owner_secret', 'L3', 30, %s::jsonb, %s)",
            (TENANT, WRITE, json.dumps({HEADER: "secret"}), system))
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
            " input_schema, output_schema, effects, delegation_level, idempotency) "
            "VALUES ('mcpt_trw', %s, %s, 'add_comment', %s::jsonb, %s::jsonb, 'write', 'L3', "
            " 'run_step')", (TENANT, WRITE, json.dumps(IN_SCHEMA), json.dumps(OUT_SCHEMA)))
    conn.commit()


@pytest.fixture
def db(pg_conn):
    seed(pg_conn, definition=DEFINITION)
    return pg_conn


@pytest.fixture
def sent(monkeypatch):
    calls: list[dict] = []

    async def _fake_fetch(client, method, url, *, cap, policy=None, headers=None,
                          params=None, json_body=None, data=None, auth=None):
        calls.append({"url": url, "headers": dict(headers or {})})
        return HttpFetchResult(status_code=200, body=json.dumps(
            {"items": [{"key": "PL1.1", "name": "PL1.1"}]}).encode())

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls


def _bind_write(conn, vault) -> None:
    cred = mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=WRITE, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW, usage_id="s_comment",
                       server_key=WRITE, credential_id=cred["id"], actor=OWNER)


def _read(db, vault, usage):
    return asyncio.run(mcp_client_hub.call_tool(
        db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={},
        principal_token="approver-jwt", principal_sub="approver.sub", worker_id=WORKER,
        vault=vault, compiled_effects="read", **usage))


def test_owner_usage_names_the_server_the_gated_step_is_bound_on(db):
    _sibling(db)
    got = owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                      definition=DEFINITION, approval_step="appr", server=SERVER)
    assert got == {"run_id": RUN, "workflow_id": WORKFLOW, "usage_id": "s_comment",
                   "usage_server": WRITE}


def test_a_read_of_the_sibling_server_uses_the_step_s_own_binding(db, vault, sent):
    _sibling(db)
    _bind_write(db, vault)
    usage = owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                        definition=DEFINITION, approval_step="appr", server=SERVER)
    outcome = _read(db, vault, usage)
    assert outcome.identity.kind == "owner" and outcome.identity.sub == OWNER
    assert len(sent) == 1 and sent[0]["headers"][HEADER] == PAT


def test_call_read_hands_the_bound_server_to_the_hub(db):
    """``call_read`` is the door the approval card uses: it must forward ``usage_server``."""
    got: dict = {}

    async def _hub(conn, **kw):
        got.update(kw)
        return "outcome"

    usage = {"run_id": RUN, "workflow_id": WORKFLOW, "usage_id": "s_comment", "usage_server": WRITE}
    out = asyncio.run(call_read(
        db, tenant_id=TENANT, server=SERVER, tool="search", arguments={},
        principal_token="approver-jwt", principal_sub="approver.sub", worker_id=WORKER,
        vault=object(), resolve=lambda *a, **k: SimpleNamespace(effects="read", delegation_level="L0"),
        call=_hub, usage=usage))
    assert out == "outcome" and got["usage_server"] == WRITE and got["usage_id"] == "s_comment"


def test_without_the_bound_server_the_read_is_refused_as_before(db, vault, sent):
    _sibling(db)
    _bind_write(db, vault)
    usage = {"run_id": RUN, "workflow_id": WORKFLOW, "usage_id": "s_comment"}
    with pytest.raises(McpCallError, match="chưa có kết nối"):
        _read(db, vault, usage)  # every other caller: keyed by the server it calls
    assert sent == []


def test_a_sibling_of_another_system_never_lends_its_credential(db, vault, sent):
    _sibling(db, system="othersys")
    _bind_write(db, vault)
    usage = {"run_id": RUN, "workflow_id": WORKFLOW, "usage_id": "s_comment",
             "usage_server": WRITE}
    with pytest.raises(McpCallError, match="gắn nhầm kết nối"):
        _read(db, vault, usage)
    assert sent == []
