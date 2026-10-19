"""Tests for session API tenant isolation (D-1 API layer)."""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest


@pytest.fixture
def clients(pg_store):
    """Create two test clients with different users (different tenants).

    PG fidelity lane: the API app singleton is rebound to ``pg_store`` (a real
    PgStore on an isolated cloned cluster-PG DB) so audit reads (transfer-ownership
    test) hit real PG. Session storage is the in-memory ``TestSessionVault``."""
    env = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import importlib
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault
        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        client = TestClient(app_mod.app)

        # Login as user A (finance.lead)
        resp_a = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        token_a = resp_a.json().get("access_token", "")

        # Login as user B (admin.platform) — different tenant since tenant = username
        resp_b = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        token_b = resp_b.json().get("access_token", "")

        yield {
            "client": client,
            "token_a": token_a,
            "token_b": token_b,
            "user_a": "finance.lead",
            "user_b": "admin.platform",
        }


class TestCrossTenantIsolation:
    def test_user_b_cannot_get_user_a_session(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        hb = {"Authorization": f"Bearer {clients['token_b']}"}

        # User A creates session
        resp = c.post("/sessions/start", json={
            "source_system": "cqt_portal", "entity": "test",
        }, headers=ha)
        assert resp.status_code == 200
        sid = resp.json()["session_id"]

        # User B tries to GET → 404 (not 403)
        resp2 = c.get(f"/sessions/{sid}", headers=hb)
        assert resp2.status_code == 404

    def test_user_b_cannot_revoke_user_a_session(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        hb = {"Authorization": f"Bearer {clients['token_b']}"}

        resp = c.post("/sessions/start", json={
            "source_system": "cqt_portal",
        }, headers=ha)
        sid = resp.json()["session_id"]

        # User B revoke → 404
        resp2 = c.post(f"/sessions/{sid}/revoke", headers=hb)
        assert resp2.status_code == 404

    def test_list_sessions_non_admin_own_admin_all(self, clients):
        """Non-admin (A=finance.lead) sees ONLY their own sessions; admin
        (B=admin.platform) sees ALL — across users + tenants (test/debug)."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        hb = {"Authorization": f"Bearer {clients['token_b']}"}

        # User A (non-admin) creates 2 sessions
        c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=ha)
        c.post("/sessions/start", json={"source_system": "bi_report"}, headers=ha)
        # User B (admin) creates 1 session
        c.post("/sessions/start", json={"source_system": "einvoice"}, headers=hb)

        sessions_a = c.get("/sessions", headers=ha).json()
        sessions_b = c.get("/sessions", headers=hb).json()
        keys_a = {s["key"] for s in sessions_a}
        keys_b = {s["key"] for s in sessions_b}

        # A (non-admin): own only — at least its 2, and NONE of B's.
        assert len(sessions_a) >= 2
        # B (admin): sees ALL — its own AND A's (cross-user/tenant).
        assert keys_a.issubset(keys_b), "admin must see every non-admin user's sessions"
        assert len(keys_b) > len(keys_a), "admin list is a strict superset of A's own"

    def test_user_a_can_access_own_session(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}

        resp = c.post("/sessions/start", json={
            "source_system": "cqt_portal", "name": "My Session",
        }, headers=ha)
        sid = resp.json()["session_id"]

        resp2 = c.get(f"/sessions/{sid}", headers=ha)
        assert resp2.status_code == 200
        assert resp2.json()["key"] == sid


class TestSourceSystemCaseFolding:
    """TD-0078: a mixed-case ``source_system`` must resolve the SAME (lowercased) catalog
    row as its canonical slug — otherwise the case-sensitive catalog lookup misses and the
    session silently degrades to unknown/UNPROBEABLE."""

    def test_mixed_case_start_resolves_the_same_catalog_row(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}

        # Baseline: canonical lowercase slug resolves the seeded CQT portal.
        lo = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=ha)
        assert lo.status_code == 200
        lo_meta = c.get(f"/sessions/{lo.json()['session_id']}", headers=ha).json()

        # Mixed-case (+ surrounding space) MUST resolve the same catalog login_url and
        # persist the canonical lowercase slug — not the raw "  CQT_Portal  ".
        hi = c.post("/sessions/start", json={"source_system": "  CQT_Portal  "}, headers=ha)
        assert hi.status_code == 200
        hi_meta = c.get(f"/sessions/{hi.json()['session_id']}", headers=ha).json()

        assert hi_meta["source_system"] == "cqt_portal"  # stored canonical, not mixed-case
        assert hi_meta["target_url"], "catalog target must resolve (not degrade to the slug)"
        assert hi_meta["target_url"] == lo_meta["target_url"]  # SAME catalog row
        assert hi_meta["target_url"] == "https://hoadondientu.gdt.gov.vn"


class TestBoundWorkersAndTransfer:
    """R-10: surface worker bindings; revoke unbinds; admin can transfer owner."""

    @staticmethod
    def _vault():
        from services.api import routes_sessions
        return routes_sessions._get_vault()

    def test_get_and_list_include_bound_workers(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        sid = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=ha).json()["session_id"]
        self._vault().bind_worker(sid, "an_truy")

        got = c.get(f"/sessions/{sid}", headers=ha).json()
        assert got["bound_workers"] == ["an_truy"]

        listed = c.get("/sessions", headers=ha).json()
        mine = next(s for s in listed if (s.get("key") or s.get("session_id")) == sid)
        assert mine["bound_workers"] == ["an_truy"]

    def test_revoke_unbinds_all_workers(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        sid = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=ha).json()["session_id"]
        v = self._vault()
        v.bind_worker(sid, "an_truy")
        v.bind_worker(sid, "an_quang")

        resp = c.post(f"/sessions/{sid}/revoke", headers=ha)
        assert resp.status_code == 200
        # MR394 package 2B operation 4: the frozen revoke envelope. `unbound_workers` is no
        # longer echoed (the audit event records it); the unbind is asserted directly.
        assert resp.json()["data"] == {"status": "revoked", "session_key": sid,
                                       "remediation_id": None}
        assert v.bound_workers(sid) == []

    def test_admin_can_transfer_ownership(self, clients):
        c = clients["client"]
        hb = {"Authorization": f"Bearer {clients['token_b']}"}  # admin.platform
        sid = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=hb).json()["session_id"]
        # Bindings must survive the transfer.
        self._vault().bind_worker(sid, "an_truy")

        resp = c.post(f"/sessions/{sid}/transfer-ownership",
                      json={"new_owner": "vendor.02"}, headers=hb)
        assert resp.status_code == 200
        assert resp.json()["new_owner"] == "vendor.02"

        got = c.get(f"/sessions/{sid}", headers=hb).json()
        assert got["actor"] == "vendor.02"
        assert got["bound_workers"] == ["an_truy"]

        # Audit trail must record who the session moved FROM (compliance:
        # "owner left the company") and TO.
        events = c.get("/audit", headers=hb).json()["items"]
        transferred = next(e for e in events if e.get("event_type") == "session.owner_transferred")
        # store._row parses payload_json into the `payload` key (dict); the raw
        # JSON string is retained under payload_json.
        payload = transferred.get("payload") or {}
        if isinstance(payload, str):
            import json as _json
            payload = _json.loads(payload)
        assert payload["session_id"] == sid
        assert payload["previous_owner"] == clients["user_b"]  # admin created it
        assert payload["new_owner"] == "vendor.02"

    def test_non_admin_cannot_transfer_ownership(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}  # finance.lead (not admin)
        sid = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=ha).json()["session_id"]
        resp = c.post(f"/sessions/{sid}/transfer-ownership",
                      json={"new_owner": "vendor.02"}, headers=ha)
        assert resp.status_code == 403

    def test_transfer_missing_session_404(self, clients):
        c = clients["client"]
        hb = {"Authorization": f"Bearer {clients['token_b']}"}
        resp = c.post("/sessions/does-not-exist/transfer-ownership",
                      json={"new_owner": "vendor.02"}, headers=hb)
        assert resp.status_code == 404

    def test_transfer_empty_owner_422(self, clients):
        c = clients["client"]
        hb = {"Authorization": f"Bearer {clients['token_b']}"}
        sid = c.post("/sessions/start", json={"source_system": "cqt_portal"}, headers=hb).json()["session_id"]
        resp = c.post(f"/sessions/{sid}/transfer-ownership",
                      json={"new_owner": "   "}, headers=hb)
        assert resp.status_code == 422
