"""Tests for Session Console API + Vault Hardening (02L-A/B)."""
from __future__ import annotations

import re
import time
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.runtime.session_vault import SessionVault
from services.api.app import app
from services.api.auth import make_dev_token


def _headers(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── Vault TTL tests ─────────────────────────────────────────────────────────

class TestVaultTTL:
    def setup_method(self):
        self.tmp = tempfile.mkdtemp()
        self.vault = SessionVault(state_dir=Path(self.tmp))

    def test_get_before_expiry_works(self):
        self.vault.put("k1", b"data", actor="a", ttl_seconds=3600)
        result = self.vault.get("k1", actor="a", roles=["platform.admin"], task_id="t1")
        assert result == b"data"

    def test_get_after_expiry_raises(self):
        self.vault.put("k2", b"data", actor="a", ttl_seconds=1)
        # Manually expire
        meta = self.vault._read_meta("k2")
        meta["expires_at"] = time.time() - 10
        self.vault._write_meta("k2", meta)
        with pytest.raises(PermissionError, match="session expired"):
            self.vault.get("k2", actor="a", roles=["platform.admin"], task_id="t1")


class TestVaultRevoke:
    def setup_method(self):
        self.tmp = tempfile.mkdtemp()
        self.vault = SessionVault(state_dir=Path(self.tmp))

    def test_revoke_then_get_raises(self):
        self.vault.put("k3", b"secret", actor="a")
        self.vault.revoke("k3", actor="a")
        with pytest.raises(PermissionError, match="session revoked"):
            self.vault.get("k3", actor="a", roles=["platform.admin"], task_id="t1")


# ── API endpoint tests ──────────────────────────────────────────────────────

class TestSessionAPI:
    def setup_method(self):
        self.client = TestClient(app)
        self.h = _headers("finance.lead")

    def test_start_session(self):
        r = self.client.post("/sessions/start", json={
            "name": "test", "source_system": "etax"
        }, headers=self.h)
        assert r.status_code == 200
        data = r.json()
        assert "session_id" in data
        assert "browser_ws_url" in data

    def test_start_session_generates_name_when_omitted(self):
        r = self.client.post("/sessions/start", json={
            "source_system": "einvoice"
        }, headers=self.h)
        assert r.status_code == 200
        data = r.json()
        # Stale expectation fixed (TD-0057, routed to Stage 13): the ONE producer
        # ``_sessions_helpers._default_session_name`` emits ``{portal} · {dd/MM HH:mm}``
        # (middle dot + timestamp), not the pre-SoT ``"E-Invoice - "`` form.
        assert re.fullmatch(r"E-Invoice · \d{2}/\d{2} \d{2}:\d{2}", data["name"]), data["name"]

    def test_capture_session(self):
        r = self.client.post("/sessions/start", json={
            "name": "cap", "source_system": "etax"
        }, headers=self.h)
        sid = r.json()["session_id"]
        r2 = self.client.post(f"/sessions/{sid}/capture", json={
            "cookies": [{"name": "sid", "value": "abc"}]
        }, headers=self.h)
        assert r2.status_code == 200
        assert r2.json()["status"] == "captured"

    def test_list_sessions(self):
        self.client.post("/sessions/start", json={
            "name": "ls", "source_system": "etax"
        }, headers=self.h)
        r = self.client.get("/sessions", headers=self.h)
        assert r.status_code == 200
        assert isinstance(r.json(), list)
        assert len(r.json()) >= 1

    def test_list_sessions_emits_expires_in_days(self):
        # TD-0016: GET /sessions MUST emit ``expires_in_days`` (canonical day-count
        # computed from the epoch). Previously it sent only ttl_remaining + a tz-less
        # ``expires_at`` display string, so the FE fell back to parsing that string
        # with new Date() → browser-tz interpretation → ±1 day drift off UTC+7. Guard
        # the field is always present and int-or-null (never silently absent again).
        self.client.post("/sessions/start", json={
            "name": "exp", "source_system": "etax"
        }, headers=self.h)
        r = self.client.get("/sessions", headers=self.h)
        assert r.status_code == 200
        rows = r.json()
        assert rows, "expected at least one session"
        for s in rows:
            assert "expires_in_days" in s, "TD-0016: expires_in_days must be emitted"
            assert s["expires_in_days"] is None or isinstance(s["expires_in_days"], int)

    def test_get_session_detail(self):
        r = self.client.post("/sessions/start", json={
            "name": "det", "source_system": "etax"
        }, headers=self.h)
        sid = r.json()["session_id"]
        r2 = self.client.get(f"/sessions/{sid}", headers=self.h)
        assert r2.status_code == 200
        assert r2.json()["key"] == sid

    def test_revoke_session(self):
        r = self.client.post("/sessions/start", json={
            "name": "rev", "source_system": "etax"
        }, headers=self.h)
        sid = r.json()["session_id"]
        r2 = self.client.post(f"/sessions/{sid}/revoke", headers=self.h)
        assert r2.status_code == 200
        # MR394 package 2B operation 4: `{ok:true,data:{status,session_key,remediation_id}}`.
        assert r2.json()["data"]["status"] == "revoked"
        assert r2.json()["data"]["session_key"] == sid

    def test_get_nonexistent_returns_404(self):
        r = self.client.get("/sessions/no_such", headers=self.h)
        assert r.status_code == 404


class TestSessionUnauthorized:
    def test_wrong_role_returns_403(self):
        client = TestClient(app)
        h = _headers("finance.auditor")  # has finance.auditor role only
        r = client.post("/sessions/start", json={
            "name": "x", "source_system": "y"
        }, headers=h)
        assert r.status_code == 403

    def test_approver_cannot_access(self):
        client = TestClient(app)
        h = _headers("finance.approver")
        assert client.get("/sessions", headers=h).status_code == 403
        assert client.post("/sessions/start", json={
            "name": "x", "source_system": "y"
        }, headers=h).status_code == 403
