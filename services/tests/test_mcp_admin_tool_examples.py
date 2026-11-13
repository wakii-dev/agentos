"""IR-1 (spec mcp-enablement R-7 × R-12): every admin catalog write rewrites the tenant's
``action:mcp:*`` chat intent examples through ONE post-write hook
(``mcp_server_admin.admin_write`` → ``after_admin_write`` →
``mcp_tool_examples.refresh_tool_examples_safely``).

Contract pinned here:
  * all five admin writes fire the hook for the TARGET tenant, after the write;
  * a refused write fires nothing;
  * a failing hook is loud (metric + ERROR log) and never rolls back the admin write;
  * end to end: refresh + allow-list leave the router examples for exactly the allowed tools.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.runtime.ai import mcp_tool_examples
from services.runtime.tools import mcp_wire

_ADMIN = "admin.platform"
TENANT = "fptshop"
GW = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
_TOOLS = [
    {"name": "inside_leave_balance", "description": "Số ngày phép còn lại của nhân viên.",
     "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object"}, "outputSchema": {"type": "object"}},
    {"name": "inside_new_hires", "description": "Danh sách nhân viên mới trong tháng.",
     "annotations": {"readOnlyHint": True}, "inputSchema": {"type": "object"}},
]
_NEW = {"tenant_id": TENANT, "server_key": "hrm", "display_name": "HRM",
        "base_url": "https://hrm.example.test/mcp", "reason": "onboard HRM"}


def _hdr() -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(_ADMIN)}"}


@pytest.fixture
def client(monkeypatch):
    async def _list_tools(endpoint, *, token, timeout_s):
        return list(_TOOLS)

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GW)
    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")  # admin endpoint writes: gateway only
    monkeypatch.setattr(mcp_wire, "list_tools", _list_tools)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def hook_calls(monkeypatch):
    calls: list[dict] = []

    def _spy(*, tenant_id, connection):
        calls.append({"tenant_id": tenant_id, "connection": connection})
        return {"removed": 0, "written": 0}

    monkeypatch.setattr(mcp_tool_examples, "refresh_tool_examples_safely", _spy)
    return calls


def _five_writes(client) -> list[int]:
    h = _hdr()
    return [
        client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h).status_code,
        client.put("/admin/mcp/servers/inside/allow-tools",
                   json={"tenant_id": TENANT, "tools": ["leave_balance"],
                         "reason": "only balance"}, headers=h).status_code,
        client.put("/admin/mcp/servers/inside/tools/new_hires/label",
                   json={"tenant_id": TENANT, "delegation_level": "L1",
                         "reason": "low risk read"}, headers=h).status_code,
        client.post("/admin/mcp/servers", json=_NEW, headers=h).status_code,
        client.patch("/admin/mcp/servers/hrm", json={"tenant_id": TENANT, "enabled": False,
                                                     "reason": "incident"},
                     headers=h).status_code,
    ]


def test_every_admin_catalog_write_fires_the_one_post_write_hook(client, hook_calls):
    assert _five_writes(client) == [200, 200, 200, 201, 200]
    assert [c["tenant_id"] for c in hook_calls] == [TENANT] * 5
    assert all(callable(c["connection"]) for c in hook_calls)


def test_a_refused_write_fires_no_hook(client, hook_calls):
    h = _hdr()
    client.post("/admin/mcp/refresh", json={"tenant_id": TENANT}, headers=h)
    hook_calls.clear()
    assert client.put("/admin/mcp/servers/inside/allow-tools",
                      json={"tenant_id": TENANT, "tools": ["nope"], "reason": "narrow"},
                      headers=h).status_code == 422
    assert client.patch("/admin/mcp/servers/nope", json={"tenant_id": TENANT, "enabled": False,
                                                        "reason": "incident"},
                        headers=h).status_code == 422
    assert hook_calls == []


def test_a_failing_hook_is_loud_and_never_rolls_back_the_admin_write(
        client, monkeypatch, caplog):
    from services.runtime.intent.examples import INTENT_EXAMPLES_ERRORS

    def _boom(*_a, **_k):
        raise RuntimeError("embedder down")

    monkeypatch.setattr(mcp_tool_examples, "refresh_tool_examples", _boom)
    metric = INTENT_EXAMPLES_ERRORS.labels(stage="tool_refresh")
    before = metric._value.get()
    h = _hdr()
    with caplog.at_level(logging.ERROR, logger="agentos.runtime.ai.mcp_tool_examples"):
        assert client.post("/admin/mcp/refresh", json={"tenant_id": TENANT},
                           headers=h).status_code == 200
        ok = client.put("/admin/mcp/servers/inside/allow-tools",
                        json={"tenant_id": TENANT, "tools": ["leave_balance"],
                              "reason": "only balance"}, headers=h)
    assert ok.status_code == 200, ok.text
    assert metric._value.get() - before == 2
    assert any("not written" in r.getMessage() for r in caplog.records)
    listing = client.get(f"/admin/mcp/servers?tenant_id={TENANT}", headers=h).json()
    inside = next(s for s in listing["servers"] if s["server_key"] == "inside")
    assert inside["allow_tools"] == ["leave_balance"]  # the write stands


def test_refresh_then_allow_list_leaves_examples_for_exactly_the_allowed_tools(
        client, monkeypatch):
    from services.api.app import get_store
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent import router
    from services.runtime.intent.schema_ddl import apply_to

    dim = get_embedding_dim()
    monkeypatch.setattr(router, "embed", lambda _t: [0.1] * dim)
    with get_store()._conn() as conn:
        apply_to(conn, dim)
        conn.commit()

    def _labels() -> set[str]:
        with get_store()._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT DISTINCT label FROM intent_example WHERE tenant_id = %s "
                        "AND source_ref LIKE 'tool:%%'", (TENANT,))
            return {r["label"] for r in cur.fetchall()}

    h = _hdr()
    assert client.post("/admin/mcp/refresh", json={"tenant_id": TENANT},
                       headers=h).status_code == 200
    assert _labels() == {"action:mcp:inside.leave_balance", "action:mcp:inside.new_hires"}
    assert client.put("/admin/mcp/servers/inside/allow-tools",
                      json={"tenant_id": TENANT, "tools": ["leave_balance"],
                            "reason": "only balance"}, headers=h).status_code == 200
    assert _labels() == {"action:mcp:inside.leave_balance"}


def test_a_catalog_write_re_embeds_only_the_examples_that_changed(client, monkeypatch):
    """E2E-4: every admin catalog write re-embedded every tool of the tenant (2-3 min per
    header PATCH on kind). An unchanged (tool, text) keeps its row and embedding."""
    from services.api.app import get_store
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent import router
    from services.runtime.intent.schema_ddl import apply_to

    dim = get_embedding_dim()
    embedded: list[str] = []
    monkeypatch.setattr(router, "embed", lambda t: embedded.append(t) or [0.1] * dim)
    with get_store()._conn() as conn:
        apply_to(conn, dim)
        conn.commit()
    h = _hdr()
    assert client.post("/admin/mcp/refresh", json={"tenant_id": TENANT},
                       headers=h).status_code == 200
    first = len(embedded)
    assert first > 0
    assert client.put("/admin/mcp/servers/inside/allow-tools",
                      json={"tenant_id": TENANT, "tools": ["leave_balance", "new_hires"],
                            "reason": "same tools again"}, headers=h).status_code == 200
    assert len(embedded) == first  # nothing changed ⇒ nothing re-embedded
    assert client.put("/admin/mcp/servers/inside/allow-tools",
                      json={"tenant_id": TENANT, "tools": ["leave_balance"],
                            "reason": "only balance"}, headers=h).status_code == 200
    assert len(embedded) == first  # a removed tool only deletes rows
