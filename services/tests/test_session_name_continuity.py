"""T9 — Session name continuity (spec session-name-continuity-and-probe-display.html).

Covers:
  R-01  name_source provenance enum on every write path:
        start(no name) → 'auto'; start(name) → 'user'; rename → 'user';
        capture preserves the provenance (never demotes to 'auto').
  R-02  re-login (inherit-from) carries the OLD session's name onto the fresh
        capture ONLY when it was CUSTOM (name_source != 'auto'); an auto-named old
        session is NOT carried. Response returns name_inherited; audit on carry.

Route tests use AGENTOS_DEV_AUTH=1 + in-process TestClient with the conftest
in-memory SessionVault double (no network, no DB). The audit assertion needs real
PG (pg_store) because audit_events lives in the store.

Author: DiepPNN <dieppnn@fpt.com>
"""
from __future__ import annotations

import os
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token


def _tok(username: str = "finance.lead") -> str:
    return make_dev_token(username)


@pytest.fixture
def client():
    return TestClient(app)


def _start(client, tok, *, source_system: str = "bi_report", name: str | None = None) -> str:
    body: dict = {"source_system": source_system}
    if name:
        body["name"] = name
    r = client.post("/sessions/start", json=body,
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


def _capture(client, tok, sid: str) -> None:
    r = client.post(
        f"/sessions/{sid}/capture",
        json={"cookies": []},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r.status_code == 200, r.text


def _meta(sid: str) -> dict:
    import services.api.routes_sessions as rs

    return rs._get_vault().read_meta(sid, tenant_id="fptshop") or {}


def _name_source(_client, _tok, sid: str) -> str:
    # name_source is deliberately BE-internal; inspect the vault, never the wire.
    return _meta(sid).get("name_source")


def _name(client, tok, sid: str) -> str:
    r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    return r.json().get("name")


# ═══════════════════════════════════════════════════════════════════════════════
# R-01  name_source provenance
# ═══════════════════════════════════════════════════════════════════════════════

class TestNameProvenance:

    def test_start_without_name_is_auto(self, client):
        tok = _tok()
        sid = _start(client, tok)
        assert _name_source(client, tok, sid) == "auto"

    def test_start_with_name_is_user(self, client):
        tok = _tok()
        sid = _start(client, tok, name="Đối soát CQT HCM")
        assert _name_source(client, tok, sid) == "user"

    def test_rename_sets_user(self, client):
        tok = _tok()
        sid = _start(client, tok)  # auto
        assert _name_source(client, tok, sid) == "auto"
        r = client.patch(f"/sessions/{sid}", json={"name": "Tên do tôi đặt"},
                         headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
        assert _name_source(client, tok, sid) == "user"

    def test_capture_preserves_name_source(self, client):
        tok = _tok()
        sid = _start(client, tok, name="Tên do user đặt")
        _capture(client, tok, sid)
        assert _name_source(client, tok, sid) == "user"

    def test_public_session_responses_do_not_expose_internal_lineage(self, client):
        tok = _tok()
        sid = _start(client, tok, name="Tên nội bộ có provenance")
        detail = client.get(
            f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"}
        )
        listed = client.get(
            "/sessions", headers={"Authorization": f"Bearer {tok}"}
        )
        assert detail.status_code == 200, detail.text
        assert listed.status_code == 200, listed.text
        rows = [detail.json(), *listed.json()]
        assert all("name_source" not in row for row in rows)
        assert all("supersedes_session_key" not in row for row in rows)


# ═══════════════════════════════════════════════════════════════════════════════
# R-02  re-login name carry-over (inherit-from)
# ═══════════════════════════════════════════════════════════════════════════════

class TestReloginNameInheritance:

    def _inherit(self, client, tok, new_id: str, old_id: str):
        _capture(client, tok, new_id)
        r = client.post(f"/sessions/{new_id}/inherit-from",
                        json={"old_session_id": old_id},
                        headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
        return r.json()

    def test_custom_name_is_carried(self, client):
        tok = _tok()
        old = _start(client, tok, name="Đối soát CQT HCM")   # user-named
        new = _start(client, tok)                             # fresh auto name
        body = self._inherit(client, tok, new, old)
        assert body["name_inherited"] is True
        assert _name(client, tok, new) == "Đối soát CQT HCM"
        assert _name_source(client, tok, new) == "inherited"

    def test_inherited_name_stays_custom_for_next_relogin(self, client):
        """A carried name is 'inherited' (still custom) → the NEXT re-login carries it too."""
        tok = _tok()
        old = _start(client, tok, name="Phiên quan trọng")
        mid = _start(client, tok)
        self._inherit(client, tok, mid, old)                  # mid now 'inherited'
        new = _start(client, tok)
        body = self._inherit(client, tok, new, mid)
        assert body["name_inherited"] is True
        assert _name(client, tok, new) == "Phiên quan trọng"

    def test_auto_name_is_not_carried(self, client):
        tok = _tok()
        old = _start(client, tok)                             # auto-named
        new = _start(client, tok)                             # auto-named
        new_name_before = _name(client, tok, new)
        body = self._inherit(client, tok, new, old)
        assert body["name_inherited"] is False
        # New session keeps its OWN auto name, not the old one.
        assert _name(client, tok, new) == new_name_before
        assert _name_source(client, tok, new) == "auto"


class TestSupersedeAtomic:
    """The route delegates the full transition to the authoritative vault method."""

    def _inherit(self, client, tok, new_id: str, old_id: str):
        _capture(client, tok, new_id)
        return client.post(f"/sessions/{new_id}/inherit-from",
                           json={"old_session_id": old_id},
                           headers={"Authorization": f"Bearer {tok}"})

    @staticmethod
    def _post(client, tok, new_id: str, old_id: str):
        return client.post(f"/sessions/{new_id}/inherit-from",
                           json={"old_session_id": old_id},
                           headers={"Authorization": f"Bearer {tok}"})

    def test_old_is_revoked_and_success_shape_is_preserved(self, client):
        tok = _tok()
        old = _start(client, tok, name="Đối soát CQT HCM")
        new = _start(client, tok)
        response = self._inherit(client, tok, new, old)
        assert response.status_code == 200, response.text
        assert set(response.json()) == {
            "status", "session_id", "old_session_id", "name_inherited",
            "recordings", "workflow_bindings", "worker_bindings",
        }
        assert _meta(old).get("revoked") is True
        assert _meta(new).get("revoked") is False

    def test_second_successor_conflicts_and_is_retired_and_audited(self, client):
        tok = _tok()
        old = _start(client, tok, name="Phiên gốc")
        new1 = _start(client, tok)
        assert self._inherit(client, tok, new1, old).status_code == 200

        new2 = _start(client, tok)
        audit_store = Mock()
        with patch(
            "services.api.routes_sessions_bindings._get_store", return_value=audit_store
        ):
            response = self._inherit(client, tok, new2, old)
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "RESOURCE_CONFLICT"
        assert _meta(new1).get("revoked") is False
        assert _meta(new2).get("revoked") is True
        visible = {
            row.get("key") or row.get("session_id")
            for row in client.get(
                "/sessions", headers={"Authorization": f"Bearer {tok}"}
            ).json()
        }
        assert new1 in visible and new2 not in visible
        audit_store.audit.assert_called_once_with(
            actor="finance.lead",
            event_type="session.supersede_loser_retired",
            payload={"new_session_id": new2, "old_session_id": old},
            tenant_id="fptshop",
        )

    def test_exact_retry_does_not_retire_the_existing_winner(self, client):
        tok = _tok()
        old = _start(client, tok, name="Phiên gốc")
        new = _start(client, tok)
        assert self._inherit(client, tok, new, old).status_code == 200

        audit_store = Mock()
        with patch(
            "services.api.routes_sessions_bindings._get_store", return_value=audit_store
        ):
            response = self._post(client, tok, new, old)

        assert response.status_code == 409, response.text
        assert response.json()["code"] == "RESOURCE_CONFLICT"
        assert _meta(new).get("revoked") is False
        audit_store.audit.assert_not_called()

    def test_active_not_captured_new_is_rejected_without_retiring_old(self, client):
        tok = _tok()
        old = _start(client, tok)
        new = _start(client, tok)  # status=active, not captured
        response = self._post(client, tok, new, old)
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "SESSION_NOT_READY"
        assert _meta(old).get("revoked") is False
        assert _meta(new).get("revoked") is False

    def test_revoked_new_is_rejected_without_retiring_old(self, client):
        import services.api.routes_sessions as rs

        tok = _tok()
        old = _start(client, tok)
        new = _start(client, tok)
        _capture(client, tok, new)
        rs._get_vault().revoke(new, tenant_id="fptshop")
        response = self._post(client, tok, new, old)
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "SESSION_NOT_READY"
        assert _meta(old).get("revoked") is False
        assert _meta(new).get("revoked") is True

    def test_non_owner_is_denied_before_any_mutation(self, client):
        import services.api.routes_sessions as rs

        tok = _tok()
        old = _start(client, tok)
        new = _start(client, tok)
        _capture(client, tok, new)
        rs._get_vault()._store[old]["actor"] = "finance.peer"
        response = self._post(client, tok, new, old)
        assert response.status_code == 403, response.text
        assert response.json()["code"] == "PERMISSION_DENIED"
        assert _meta(old).get("revoked") is False
        assert _meta(new).get("revoked") is False

    def test_cross_tenant_old_is_indistinguishable_from_missing(self, client):
        import services.api.routes_sessions as rs

        owner_tok = _tok()
        admin_tok = _tok("admin.platform")
        old = _start(client, owner_tok)
        new = _start(client, admin_tok)
        _capture(client, admin_tok, new)
        response = self._post(client, admin_tok, new, old)
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "SESSION_NOT_FOUND"
        assert _meta(old).get("revoked") is False
        admin_meta = rs._get_vault().read_meta(new, tenant_id="long_chau") or {}
        assert admin_meta.get("revoked") is False


class TestGetSessionExpiryArithmetic:
    """R-04 targeted-resolve regression: GET /sessions/{id} must NOT 500 for a session
    WITH an expiry. In Postgres, ``_read_meta`` returns ``expires_at`` as a Decimal
    (``extract(epoch ...)``), and the TTL/expiry math used to raise ``Decimal - float``.
    The resolver is the first caller to hit this route for a revoked/expired session, so
    it exposed the latent bug (KB2 stayed broken: getSession 500 → FE fell back to the
    bare key). We simulate the PG Decimal shape on the in-memory double."""

    def test_get_session_with_decimal_expiry_does_not_500(self, client):
        from decimal import Decimal
        import time as _time
        import services.api.routes_sessions as rs
        tok = _tok()
        sid = _start(client, tok, name="Phiên có hạn")
        # Mirror the Postgres shape: expires_at as a Decimal epoch.
        rs._vault_instance._store[sid]["expires_at"] = Decimal(str(_time.time() + 3600))
        r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("name") == "Phiên có hạn"
        assert isinstance(body.get("ttl_remaining"), int)


class TestNameInheritedAudit:
    """PG-backed: session.name_inherited audit event on a custom carry-over."""

    def test_audit_emitted_on_carry(self, pg_store):
        store = pg_store
        env = {
            "AGENTOS_DB_URL": store.dsn,
            "AGENTOS_DEV_AUTH": "1",
            "AGENTOPS_VAULT_KEY": "",
        }
        with patch.dict(os.environ, env, clear=False):
            import importlib
            import services.api.app as app_mod
            importlib.reload(app_mod)
            app_mod._store = store
            import services.api.routes_sessions as rs
            rs._vault_instance = None
            import services.runtime.session_vault as sv_mod
            from services.tests.conftest import TestSessionVault
            sv_mod.SessionVault = TestSessionVault
            c = TestClient(app_mod.app)
            tok = make_dev_token("finance.lead")
            old = c.post("/sessions/start",
                         json={"source_system": "bi_report", "name": "Giữ tên này"},
                         headers={"Authorization": f"Bearer {tok}"}).json()["session_id"]
            new = c.post("/sessions/start", json={"source_system": "bi_report"},
                         headers={"Authorization": f"Bearer {tok}"}).json()["session_id"]
            captured = c.post(f"/sessions/{new}/capture", json={"cookies": []},
                              headers={"Authorization": f"Bearer {tok}"})
            assert captured.status_code == 200, captured.text
            inherited = c.post(f"/sessions/{new}/inherit-from", json={"old_session_id": old},
                               headers={"Authorization": f"Bearer {tok}"})
            assert inherited.status_code == 200, inherited.text
            with store._conn() as con:
                row = store._fetchone(
                    con,
                    "SELECT payload_json FROM audit_events "
                    "WHERE event_type=%s ORDER BY created_at DESC LIMIT 1",
                    ("session.name_inherited",),
                )
            assert row is not None
            payload = (store._row(row) or {}).get("payload_json") or {}
            if isinstance(payload, str):
                import json
                payload = json.loads(payload)
            assert payload.get("name") == "Giữ tên này"
            assert payload.get("new_session_id") == new


class TestGetSessionOwnerScope:
    """R-04 hardening: GET /sessions/{id} must enforce owner-or-admin, not tenant alone.

    The targeted resolver (useSessionNameResolver) made this route the FIRST FE caller for
    ARBITRARY outcome keys, so a tenant peer's session NAME could leak — undoing the
    MR394 2B redaction. The route now delegates to the canonical
    `_sessions_owner.resolve_owned_session_meta` gate the other session endpoints already
    use (owner-or-admin, else 404/403)."""

    def test_non_owner_same_tenant_gets_403(self, client):
        tok = _tok()  # finance.lead (fptshop)
        sid = _start(client, tok, name="Đối soát CQT HCM")
        # Reassign the row to a DIFFERENT owner in the SAME tenant. In prod several humans
        # hold finance.tax_lead; the dev seed ships only one, so mutate the double's row —
        # this exercises exactly the `meta.actor != caller` branch of the owner gate.
        import services.api.routes_sessions as rs
        rs._vault_instance._store[sid]["actor"] = "finance.peer"
        r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        # 403, NOT 200-with-name → the peer's session name is not disclosed.
        assert r.status_code == 403, r.text
        assert "Đối soát CQT HCM" not in r.text

    def test_owner_can_read_own_revoked_session(self, client):
        # KB2 preserved: the owner still resolves their OWN session — including a REVOKED
        # one (the whole point of the targeted resolve). Owner check passes → 200 + name.
        tok = _tok()
        sid = _start(client, tok, name="Phiên của tôi")
        import services.api.routes_sessions as rs
        rs._vault_instance._store[sid]["revoked"] = True
        rs._vault_instance._store[sid]["status"] = "revoked"
        r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("name") == "Phiên của tôi"
        assert body.get("status") == "revoked"
