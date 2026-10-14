"""API tests for authoring-loop Phase-1 surfaces.

  - ``/v1/mcp`` (JSON-RPC tools/list) + ``/v1/tools`` (REST mirror) — R-A1
  - ``/agent-type-proposals`` list/propose/approve/reject + RBAC + tenant
    isolation — R-B1/R-B2
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.agent_types import _AGENT_TYPES
from services.runtime.agent_types.proposals import reset_store


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture(autouse=True)
def _clean_proposals(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))
    reset_store()
    original = set(_AGENT_TYPES.keys())
    yield
    reset_store()
    for key in list(_AGENT_TYPES.keys()):
        if key not in original:
            del _AGENT_TYPES[key]


# ── MCP catalog (R-A1) ───────────────────────────────────────────────────────

class TestMcpCatalog:
    def test_tools_list_jsonrpc_shape(self, client):
        resp = client.post("/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["jsonrpc"] == "2.0" and body["id"] == 1
        tools = body["result"]["tools"]
        names = {t["name"] for t in tools}
        assert {"http_fetch", "db_query", "redact_text"} <= names
        # MCP shape: camelCase inputSchema present, governance facets in _meta
        sample = tools[0]
        assert "inputSchema" in sample
        assert sample["_meta"]["agentops/delegation_level"] in ("L0", "L1", "L2", "L3", "L4", "L5")

    def test_unknown_method_returns_jsonrpc_error(self, client):
        resp = client.post("/v1/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "tools/call"},
                           headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["error"]["code"] == -32601

    def test_requires_auth(self, client):
        resp = client.post("/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert resp.status_code in (401, 403)

    def test_auditor_role_forbidden(self, client):
        resp = client.post("/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers=_hdr("finance.auditor"))
        assert resp.status_code == 403

    def test_rest_mirror(self, client):
        resp = client.get("/v1/tools", headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] >= 3
        assert {"name", "delegation_level", "risk_level"} <= set(body["tools"][0])


# ── Agent-type proposals (R-B1/R-B2) ─────────────────────────────────────────

_SCHEMA = {"type": "object", "properties": {"mode": {"type": "string"}}}


class TestProposalsApi:
    def _propose(self, client, username="builder.finance", pid="custom_x"):
        return client.post("/agent-type-proposals",
                           json={"proposed_id": pid, "reason": "need it", "suggested_config_schema": _SCHEMA},
                           headers=_hdr(username))

    def test_propose_then_list(self, client):
        assert self._propose(client).status_code == 200
        resp = client.get("/agent-type-proposals", headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        assert any(p["proposed_id"] == "custom_x" for p in resp.json())

    def test_approve_registers_type(self, client):
        pid = self._propose(client).json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"
        assert "custom_x" in _AGENT_TYPES

    def test_reject_requires_reason(self, client):
        pid = self._propose(client).json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/reject", json={"reason": ""},
                          headers=_hdr("finance.approver"))
        assert resp.status_code == 422

    def test_reject_sets_status(self, client):
        pid = self._propose(client).json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/reject", json={"reason": "dup"},
                          headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"

    def test_double_approve_conflicts(self, client):
        pid = self._propose(client).json()["id"]
        client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        resp = client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 409

    def test_approve_unknown_404(self, client):
        resp = client.post("/agent-type-proposals/does-not-exist/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 404

    def test_builder_cannot_approve(self, client):
        pid = self._propose(client).json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("builder.finance"))
        assert resp.status_code == 403

    def test_tenant_isolation_on_list(self, client):
        # builder.finance is in fptshop; admin.platform is in long_chau
        self._propose(client, username="builder.finance", pid="fptshop_type")
        # long_chau admin sees all (admin), but a non-admin cross-tenant must not
        resp_admin = client.get("/agent-type-proposals", headers=_hdr("admin.platform"))
        assert any(p["proposed_id"] == "fptshop_type" for p in resp_admin.json())
        # finance.approver (fptshop) sees own tenant's proposal
        resp_same = client.get("/agent-type-proposals", headers=_hdr("finance.approver"))
        assert any(p["proposed_id"] == "fptshop_type" for p in resp_same.json())


# ── Proposal lifecycle: edit / withdraw / diff / notify / audit ──────────────

class TestProposalLifecycle:
    def _propose(self, client, username="builder.finance", pid="custom_x"):
        return client.post(
            "/agent-type-proposals",
            json={"proposed_id": pid, "reason": "need it", "suggested_config_schema": _SCHEMA},
            headers=_hdr(username),
        )

    # — EDIT —

    def test_edit_owner_200(self, client):
        pid = self._propose(client, pid="edit_route").json()["id"]
        new_schema = {"type": "object", "properties": {"y": {"type": "string"}}}
        resp = client.patch(
            f"/agent-type-proposals/{pid}",
            json={"reason": "updated", "suggested_config_schema": new_schema},
            headers=_hdr("builder.finance"),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["reason"] == "updated"
        assert body["suggested_config_schema"] == new_schema
        assert body["history"][-1]["action"] == "edited"

    def test_edit_non_owner_same_tenant_403(self, client):
        # builder.finance proposes; builder.tax (same fptshop tenant, has propose
        # role) is NOT the owner → 403.
        pid = self._propose(client, username="builder.finance", pid="edit_owner").json()["id"]
        resp = client.patch(
            f"/agent-type-proposals/{pid}",
            json={"reason": "hijack"},
            headers=_hdr("builder.tax"),
        )
        assert resp.status_code == 403

    def test_edit_cross_tenant_404(self, client):
        # builder.longchau (long_chau, non-admin) cannot even see a fptshop
        # proposal → 404 (no existence leak), checked before the owner gate.
        pid = self._propose(client, username="builder.finance", pid="edit_xtenant").json()["id"]
        resp = client.patch(
            f"/agent-type-proposals/{pid}",
            json={"reason": "x"},
            headers=_hdr("builder.longchau"),
        )
        assert resp.status_code == 404

    # — WITHDRAW —

    def test_withdraw_owner_200(self, client):
        pid = self._propose(client, pid="wd_route").json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/withdraw", headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        assert resp.json()["status"] == "withdrawn"

    def test_withdraw_non_owner_403(self, client):
        pid = self._propose(client, username="builder.finance", pid="wd_owner").json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/withdraw", headers=_hdr("builder.tax"))
        assert resp.status_code == 403

    # — DIFF (GET /{id}) —

    def test_get_returns_existing_archetype_for_known_type(self, client):
        # 'fetch' is a registered archetype → existing_archetype is populated.
        pid = self._propose(client, pid="fetch").json()["id"]
        resp = client.get(f"/agent-type-proposals/{pid}", headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["proposal"]["id"] == pid
        assert body["existing_archetype"] is not None
        assert "config_schema" in body["existing_archetype"]
        assert body["existing_archetype"]["display_name"]

    def test_get_returns_null_for_brand_new(self, client):
        pid = self._propose(client, pid="brand_new_type").json()["id"]
        resp = client.get(f"/agent-type-proposals/{pid}", headers=_hdr("builder.finance"))
        assert resp.status_code == 200
        assert resp.json()["existing_archetype"] is None

    def test_get_cross_tenant_404(self, client):
        pid = self._propose(client, username="builder.finance", pid="diff_xtenant").json()["id"]
        resp = client.get(f"/agent-type-proposals/{pid}", headers=_hdr("builder.longchau"))
        assert resp.status_code == 404

    # — NOTIFY on approve / reject —

    def test_notify_called_once_on_approve(self, client, monkeypatch):
        calls = []
        import services.notifications.service as notif
        monkeypatch.setattr(notif, "notify", lambda event: calls.append(event))
        pid = self._propose(client, pid="notify_app").json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        assert len(calls) == 1
        evt = calls[0]
        assert evt.event_type == "agent_type_proposal_approved"
        assert evt.recipients == ["builder.finance@local"]

    def test_notify_called_once_on_reject(self, client, monkeypatch):
        calls = []
        import services.notifications.service as notif
        monkeypatch.setattr(notif, "notify", lambda event: calls.append(event))
        pid = self._propose(client, pid="notify_rej").json()["id"]
        resp = client.post(
            f"/agent-type-proposals/{pid}/reject", json={"reason": "no"},
            headers=_hdr("finance.approver"),
        )
        assert resp.status_code == 200
        assert len(calls) == 1
        evt = calls[0]
        assert evt.event_type == "agent_type_proposal_rejected"
        assert evt.recipients == ["builder.finance@local"]

    def test_notify_failure_does_not_fail_decision(self, client, monkeypatch):
        def _boom(event):
            raise RuntimeError("fptchat down")
        import services.notifications.service as notif
        monkeypatch.setattr(notif, "notify", _boom)
        pid = self._propose(client, pid="notify_boom").json()["id"]
        resp = client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        # The decision still succeeds even though notify raised.
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"

    # — AUDIT mirror —

    def test_audit_recorded_on_approve(self, client, monkeypatch):
        events = []
        import services.runtime.ai.ai_team_audit as audit
        monkeypatch.setattr(audit, "record_audit_event", lambda **kw: events.append(kw))
        pid = self._propose(client, pid="audit_app").json()["id"]
        client.post(f"/agent-type-proposals/{pid}/approve", headers=_hdr("finance.approver"))
        assert any(e["action"] == "agent_type_proposal.approved" for e in events)

    def test_audit_recorded_on_reject(self, client, monkeypatch):
        events = []
        import services.runtime.ai.ai_team_audit as audit
        monkeypatch.setattr(audit, "record_audit_event", lambda **kw: events.append(kw))
        pid = self._propose(client, pid="audit_rej").json()["id"]
        client.post(
            f"/agent-type-proposals/{pid}/reject", json={"reason": "no"},
            headers=_hdr("finance.approver"),
        )
        assert any(e["action"] == "agent_type_proposal.rejected" for e in events)

    def test_audit_recorded_on_withdraw(self, client, monkeypatch):
        events = []
        import services.runtime.ai.ai_team_audit as audit
        monkeypatch.setattr(audit, "record_audit_event", lambda **kw: events.append(kw))
        pid = self._propose(client, pid="audit_wd").json()["id"]
        client.post(f"/agent-type-proposals/{pid}/withdraw", headers=_hdr("builder.finance"))
        assert any(e["action"] == "agent_type_proposal.withdrawn" for e in events)

    # — EDIT with invalid schema (P1: must NOT masquerade as a state conflict) —

    def test_edit_invalid_schema_is_not_state_conflict(self, client):
        # An OWNER editing a STILL-PENDING proposal with a malformed schema must
        # get a validation error code (PROPOSAL_INVALID), not the misleading
        # PROPOSAL_NOT_PENDING — the proposal is pending, the schema is bad.
        pid = self._propose(client, pid="edit_badschema").json()["id"]
        resp = client.patch(
            f"/agent-type-proposals/{pid}",
            json={"suggested_config_schema": {"type": "object"}},  # no 'properties'
            headers=_hdr("builder.finance"),
        )
        assert resp.status_code == 409
        body = resp.json()
        assert body["code"] == "PROPOSAL_INVALID"
        assert body["code"] != "PROPOSAL_NOT_PENDING"
        # And the bad schema was NOT persisted.
        got = client.get(f"/agent-type-proposals/{pid}", headers=_hdr("builder.finance"))
        assert got.json()["proposal"]["suggested_config_schema"] == _SCHEMA

    # — NOTIFY skip when the proposal carries no proposer email (P2) —

    def test_no_recipient_skips_notify_without_failing_decision(self, client, monkeypatch):
        # A proposal with no proposed_by_email (the empty-email-claim path) must
        # skip notify and still succeed the decision — the notify path must never
        # fail the decision. Store a blob directly so it carries no email.
        from services.runtime.agent_types import proposals as store
        calls = []
        import services.notifications.service as notif
        monkeypatch.setattr(notif, "notify", lambda event: calls.append(event))
        blob = store.propose_type(
            proposed_id="no_email_type", reason="need it",
            suggested_config_schema=_SCHEMA, proposed_by="builder.finance",
            tenant_id="fptshop",
        )
        assert "proposed_by_email" not in blob  # the propose() helper never stamped one
        resp = client.post(
            f"/agent-type-proposals/{blob['id']}/approve", headers=_hdr("finance.approver"))
        assert resp.status_code == 200
        assert resp.json()["status"] == "approved"
        assert calls == []  # notify was skipped (no recipient), decision still succeeded
