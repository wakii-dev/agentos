"""Approval-card pickers read a ``skill_owner_secret`` source with the workflow OWNER's
bound credential (spec approver-executor-split R-3 / D-3), never the approver's bearer.

Real PostgreSQL clone + real DDL + the real hub (``mcp_client_hub.call_tool``); the only
stub is the canonical outbound door ``http_gateway.fetch``.

Red when reverted (``owner_usage`` not passed down / not gated-only):
  * ``test_owner_bound_source_loads_with_the_owner_credential``
  * ``test_an_ungated_binding_is_never_borrowed_the_card_says_why``
  * ``test_an_approval_gating_no_step_of_the_system_degrades_with_a_reason``
Unchanged for other strategies: ``test_a_non_owner_source_keeps_the_approver_identity``.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from services.api import _approval_options as ao
from services.runtime import approval_amendments as am
from services.runtime.tools import http_gateway, mcp_client_hub
from services.runtime.tools import mcp_credentials as mc
from services.runtime.tools.http_gateway import HttpFetchResult
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_options import OptionsSourceError, owner_usage
from services.runtime.workers import membership

from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    CONSENT,
    HEADER,
    OWNER,
    PAT,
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

APPROVER = "ams.approver.sub"
APPROVER_BEARER = "approver-jwt"
SOURCE = {"server": SERVER, "tool": "search", "items": "/items", "value": "key",
          "label": "name"}


def _step(step_id: str, depends_on: list[str]) -> dict:
    return {**mcp_step(step_id, "search", "tracker-search"), "depends_on": depends_on}


#: s_before runs BEFORE the card (an ancestor, not gated); s_after is gated by it.
DEFINITION = {"steps": [
    _step("s_before", []),
    {"id": "appr", "type": "approval", "depends_on": ["s_before"]},
    _step("s_after", ["appr"]),
]}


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
        body = {"items": [{"key": "g1", "name": "Nhóm 1"}, {"key": "g2", "name": "Nhóm 2"}]}
        return HttpFetchResult(status_code=200, body=json.dumps(body).encode())

    monkeypatch.setattr(http_gateway, "fetch", _fake_fetch)
    return calls


def _bind(conn, vault, *usages: str) -> None:
    cred = mc.register_credential(
        conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=SERVER, secret=PAT,
        expires_at=future(), consent_text_version=CONSENT, actor=OWNER)
    for usage in usages:
        mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=WORKFLOW,
                           usage_id=usage, server_key=SERVER, credential_id=cred["id"],
                           actor=OWNER)


class _Store:
    """The two store doors ``_approval_options`` reads (a real PG connection)."""

    def __init__(self, conn) -> None:
        self.conn = conn

    @contextmanager
    def _conn(self):
        yield self.conn


RUN_ROW = {"run_id": RUN, "workflow_id": WORKFLOW, "tenant_id": TENANT}


def _choices(db, monkeypatch, vault, definition: dict = DEFINITION) -> dict:
    """``_approval_options.choices`` for the card ``appr`` (context + vault doubled)."""
    from services.runtime import session_vault

    monkeypatch.setattr(ao, "_context", lambda store, appr: (RUN_ROW, definition))
    monkeypatch.setattr(am, "editable_inputs", lambda d, step: {
        "group": ({"name": "group", "x-agentos-options-from": SOURCE}, {"name": "group"})})
    monkeypatch.setattr(membership, "worker_of_run", lambda store, run_id: WORKER)
    monkeypatch.setattr(session_vault, "runtime_vault", lambda: vault)
    return asyncio.run(ao.choices(_Store(db), {"step_id": "appr", "run_id": RUN}, "group",
                                  query="", token=APPROVER_BEARER, sub=APPROVER))


def test_owner_usage_is_the_first_gated_step_of_the_system(db):
    got = owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                      definition=DEFINITION, approval_step="appr", server=SERVER)
    assert got == {"run_id": RUN, "workflow_id": WORKFLOW, "usage_id": "s_after",
                   "usage_server": SERVER}  # #2511: the server its binding is keyed by


def test_owner_bound_source_loads_with_the_owner_credential(db, vault, sent, monkeypatch):
    _bind(db, vault, "s_after")
    out = _choices(db, monkeypatch, vault)
    assert out["reason"] is None
    assert [(o["value"], o["label"]) for o in out["items"]] == [("g1", "Nhóm 1"),
                                                                ("g2", "Nhóm 2")]
    assert len(sent) == 1 and sent[0]["headers"][HEADER] == PAT  # the OWNER's PAT


def test_the_owner_identity_reaches_the_hub(db, vault, sent):
    _bind(db, vault, "s_after")
    usage = owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                        definition=DEFINITION, approval_step="appr", server=SERVER)
    outcome = asyncio.run(mcp_client_hub.call_tool(
        db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={},
        principal_token=APPROVER_BEARER, principal_sub=APPROVER, worker_id=WORKER,
        vault=vault, compiled_effects="read", **usage))
    assert outcome.identity.kind == "owner" and outcome.identity.sub == OWNER


def test_an_ungated_binding_is_never_borrowed_the_card_says_why(db, vault, sent,
                                                               monkeypatch):
    _bind(db, vault, "s_before")  # bound, but the card does not gate it
    out = _choices(db, monkeypatch, vault)
    assert out["items"] == [] and out["reason"].startswith("Không tải được danh sách:")
    assert sent == []  # refused before any byte left — no approver bearer fallback


def test_an_approval_gating_no_step_of_the_system_degrades_with_a_reason(
        db, vault, sent, monkeypatch):
    _bind(db, vault, "s_before", "s_after")
    lone = {"steps": [_step("s_before", []),
                      {"id": "appr", "type": "approval", "depends_on": ["s_before"]}]}
    with pytest.raises(OptionsSourceError, match="chủ sở hữu"):
        owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                    definition=lone, approval_step="appr", server=SERVER)
    out = _choices(db, monkeypatch, vault, definition=lone)
    assert out["items"] == [] and "chủ sở hữu" in out["reason"]
    assert sent == []


def test_a_non_owner_source_keeps_the_approver_identity(pg_conn, monkeypatch):
    seed(pg_conn, strategy="user", definition=DEFINITION)
    assert owner_usage(pg_conn, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                       definition=DEFINITION, approval_step="appr", server=SERVER) is None
    seen: list[dict] = []

    async def _call(conn, **kw):
        seen.append(kw)
        return SimpleNamespace(output={"items": [{"key": "g1", "name": "Nhóm 1"}]})

    monkeypatch.setattr(mcp_client_hub, "call_tool", _call)
    pairs = asyncio.run(ao._tool_choices(
        _Store(pg_conn), SOURCE, tenant_id=TENANT, query="", token=APPROVER_BEARER,
        sub=APPROVER, worker_id=WORKER,
        owner_of={"run": RUN_ROW, "definition": DEFINITION, "approval_step": "appr"}))
    assert [p.value for p in pairs] == ["g1"]
    call = seen[0]
    assert call["principal_token"] == APPROVER_BEARER and call["principal_sub"] == APPROVER
    assert not {"run_id", "usage_id", "workflow_id"} & set(call)  # unchanged call shape


def test_a_missing_binding_is_the_hubs_loud_refusal(db, vault, sent):
    usage = owner_usage(db, tenant_id=TENANT, workflow_id=WORKFLOW, run_id=RUN,
                        definition=DEFINITION, approval_step="appr", server=SERVER)
    with pytest.raises(McpCallError):
        asyncio.run(mcp_client_hub.call_tool(
            db, tenant_id=TENANT, server_key=SERVER, tool_name="search", arguments={},
            principal_token=APPROVER_BEARER, principal_sub=APPROVER, worker_id=WORKER,
            vault=vault, compiled_effects="read", **usage))
    assert sent == []
