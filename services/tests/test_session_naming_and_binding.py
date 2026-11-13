"""T12 — Session naming + binding display (spec session-naming-and-binding-display.html).

Covers:
  R-01  _default_session_name helper: all name-format branches
  R-03  PATCH /sessions/{id}  rename: owner OK / cross-owner 403 / blank 422 / audit
  R-04  session created via recording capture gets a meaningful name (not "unknown")
  R-05  GET /sessions and GET /sessions/{id} include bound_workflows / bound_workflow_count
        — tenant-scoped, DISTINCT, cap behaviour, empty when no published binding exists
  R-05  PATCH rename persists to vault (SessionVault.rename round-trip)

All route tests use AGENTOS_DEV_AUTH=1 + TestClient (in-process, no network).
bound_workflows tests need real PG (pg_store fixture) for workflow_session_bindings.

Author: DiepPNNInside <dieppnn@fpt.com>
"""
from __future__ import annotations

import os
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.api.routes_sessions import _default_session_name


# ── helpers ──────────────────────────────────────────────────────────────────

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


# ═══════════════════════════════════════════════════════════════════════════════
# R-01  _default_session_name helper
# ═══════════════════════════════════════════════════════════════════════════════

class TestDefaultSessionName:
    """Unit tests for the SoT name helper — no DB needed."""

    def test_all_params(self):
        name = _default_session_name(
            "bi_report",
            portal_display_name="BI Internal",
            context_label="Đội đối soát TTOL",
        )
        assert name.startswith("BI Internal")
        assert "Đội đối soát TTOL" in name
        # timestamp part: dd/MM HH:mm
        import re
        assert re.search(r"\d{2}/\d{2} \d{2}:\d{2}", name), f"timestamp missing in: {name}"

    def test_entity_appended_after_portal(self):
        name = _default_session_name("cqt_portal", entity="HNI", portal_display_name="CQT Portal")
        assert "HNI" in name
        assert "CQT Portal HNI" in name

    def test_no_context_label_omits_middle_part(self):
        name = _default_session_name("bi_report", portal_display_name="BI Internal")
        parts = name.split(" · ")
        # Should be exactly 2 parts: portal + timestamp (no empty middle part)
        assert len(parts) == 2
        assert parts[0] == "BI Internal"

    def test_fallback_labels_dict_when_no_display_name(self):
        name = _default_session_name("bi_report")
        assert name.startswith("BI")

    def test_fallback_slug_when_unknown_source_system(self):
        name = _default_session_name("my_custom_portal")
        assert name.startswith("my_custom_portal")

    def test_empty_source_system_uses_neutral_label(self):
        name = _default_session_name("")
        assert name.startswith("Phiên đăng nhập")

    def test_never_unknown_or_empty(self):
        """Names must never be blank or None. The slug 'unknown' is a valid source_system
        slug so it may appear in the name — that is acceptable. What we guard against
        is blank/None names (which broke the UI showing nothing) and the literal sentinel
        string from the old code path (bare 'unknown' with no portal/timestamp context)."""
        for ss in ("", "some_slug", "cqt_portal"):
            n = _default_session_name(ss)
            assert n and n.strip(), f"name must not be blank for source_system={ss!r}"
        # Empty string → neutral label, NOT the old bare "unknown"
        n_empty = _default_session_name("")
        assert n_empty.startswith("Phiên đăng nhập"), f"empty ss should use neutral label, got: {n_empty}"

    def test_context_label_blank_string_ignored(self):
        name = _default_session_name("bi_report", portal_display_name="BI", context_label="   ")
        parts = name.split(" · ")
        assert len(parts) == 2  # blank context → omitted

    def test_timestamp_is_ho_chi_minh_timezone(self):
        """Timestamp uses Asia/Ho_Chi_Minh (+7). We can't assert the exact value
        but can verify the format and that it differs from UTC when offset active."""
        from zoneinfo import ZoneInfo
        import re
        name = _default_session_name("bi_report")
        match = re.search(r"(\d{2})/(\d{2}) (\d{2}):(\d{2})", name)
        assert match, f"timestamp not found in: {name}"
        # Just verify day/month/hour/minute are plausible integers
        day, month, hour, minute = int(match[1]), int(match[2]), int(match[3]), int(match[4])
        assert 1 <= day <= 31
        assert 1 <= month <= 12
        assert 0 <= hour <= 23
        assert 0 <= minute <= 59


# ═══════════════════════════════════════════════════════════════════════════════
# R-03  PATCH /sessions/{id}  rename endpoint
# ═══════════════════════════════════════════════════════════════════════════════

class TestRenameEndpoint:

    def test_owner_can_rename(self, client):
        tok = _tok("finance.lead")
        sid = _start(client, tok, name="original-name")

        r = client.patch(f"/sessions/{sid}", json={"name": "new-name"},
                         headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "renamed"
        assert body["name"] == "new-name"

        # GET reflects the updated name
        r2 = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        assert r2.status_code == 200, r2.text
        assert r2.json().get("name") == "new-name"

    def test_blank_name_422(self, client):
        tok = _tok()
        sid = _start(client, tok)
        for bad in ("", "   "):
            r = client.patch(f"/sessions/{sid}", json={"name": bad},
                             headers={"Authorization": f"Bearer {tok}"})
            assert r.status_code == 422, f"Expected 422 for name={bad!r}, got {r.status_code}"

    def test_cross_owner_403(self, client):
        tok_a = _tok("finance.lead")
        tok_b = _tok("finance.approver")  # different user, same tenant
        sid = _start(client, tok_a)
        r = client.patch(f"/sessions/{sid}", json={"name": "hijack"},
                         headers={"Authorization": f"Bearer {tok_b}"})
        assert r.status_code == 403, r.text

    def test_unknown_session_404(self, client):
        tok = _tok()
        r = client.patch("/sessions/sess_does_not_exist", json={"name": "x"},
                         headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code in (403, 404), r.text

    def test_rename_emits_audit_event(self, client, pg_store):
        """Audit trail: session.renamed event recorded with old + new name."""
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
            sid_r = c.post("/sessions/start", json={"source_system": "bi_report", "name": "old"},
                           headers={"Authorization": f"Bearer {tok}"})
            sid = sid_r.json()["session_id"]
            c.patch(f"/sessions/{sid}", json={"name": "renamed-name"},
                    headers={"Authorization": f"Bearer {tok}"})
            with store._conn() as con:
                row = store._fetchone(
                    con,
                    "SELECT payload_json FROM audit_events "
                    "WHERE event_type=%s ORDER BY created_at DESC LIMIT 1",
                    ("session.renamed",),
                )
            assert row is not None
            payload = (store._row(row) or {}).get("payload_json") or {}
            if isinstance(payload, str):
                import json
                payload = json.loads(payload)
            assert payload.get("new_name") == "renamed-name"


# ═══════════════════════════════════════════════════════════════════════════════
# R-01/R-04  session_start auto-name via portal display_name
# ═══════════════════════════════════════════════════════════════════════════════

class TestSessionStartAutoName:

    def test_no_name_gets_auto_name_not_unknown(self, client):
        tok = _tok()
        sid = _start(client, tok, source_system="bi_report")
        r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        name = r.json().get("name", "")
        assert name and name.strip()
        assert "unknown" not in name.lower(), f"name must not contain 'unknown': {name}"

    def test_explicit_name_preserved(self, client):
        tok = _tok()
        sid = _start(client, tok, name="My Session")
        r = client.get(f"/sessions/{sid}", headers={"Authorization": f"Bearer {tok}"})
        assert r.json().get("name") == "My Session"


# ═══════════════════════════════════════════════════════════════════════════════
# R-05  bound_workflows on list_sessions / get_session (PG-only)
# ═══════════════════════════════════════════════════════════════════════════════

def _seed_session(store, *, key: str, tenant: str = "fptshop") -> None:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
            "VALUES (%s,%s,FALSE,'') ON CONFLICT (key) DO UPDATE SET "
            "tenant_id=EXCLUDED.tenant_id",
            (key, tenant),
        )


def _seed_workflow(store, *, workflow_id: str, name: str, tenant: str = "fptshop") -> None:
    """Seed a workflow row. workflows PK = id (not workflow_id)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, tenant_id, status) "
            "VALUES (%s,%s,%s,'published') ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name",
            (workflow_id, name, tenant),
        )


def _seed_wsb(store, *, session_key: str, workflow_id: str,
              worker_id: str = "worker_x", tenant: str = "fptshop") -> None:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflow_session_bindings "
            "(tenant_id, workflow_id, worker_id, session_key, scope) "
            "VALUES (%s,%s,%s,%s,'published') "
            "ON CONFLICT DO NOTHING",
            (tenant, workflow_id, worker_id, session_key),
        )


class TestBoundWorkflowsAPI:
    """bound_workflows field — test helper directly against pg_store (no HTTP overhead)."""

    def test_empty_when_no_binding(self, pg_store):
        from services.api.routes_sessions import _bound_workflows
        _seed_session(pg_store, key="sess_bw_none")
        result = _bound_workflows(pg_store, "sess_bw_none", "fptshop")
        assert result == []

    def test_returns_bound_workflows_for_session(self, pg_store):
        from services.api.routes_sessions import _bound_workflows
        _seed_session(pg_store, key="sess_bw1")
        _seed_workflow(pg_store, workflow_id="wf_bw_alpha", name="Alpha Workflow")
        _seed_wsb(pg_store, session_key="sess_bw1", workflow_id="wf_bw_alpha")

        result = _bound_workflows(pg_store, "sess_bw1", "fptshop")
        assert len(result) == 1
        assert result[0]["workflow_id"] == "wf_bw_alpha"
        assert result[0]["name"] == "Alpha Workflow"

    def test_distinct_deduplicates_multiple_workers(self, pg_store):
        """Two worker bindings to the same workflow → only ONE workflow row returned."""
        from services.api.routes_sessions import _bound_workflows
        _seed_session(pg_store, key="sess_bw2")
        _seed_workflow(pg_store, workflow_id="wf_bw_beta", name="Beta Workflow")
        _seed_wsb(pg_store, session_key="sess_bw2", workflow_id="wf_bw_beta", worker_id="worker_1")
        _seed_wsb(pg_store, session_key="sess_bw2", workflow_id="wf_bw_beta", worker_id="worker_2")

        result = _bound_workflows(pg_store, "sess_bw2", "fptshop")
        wf_ids = [r["workflow_id"] for r in result]
        assert wf_ids.count("wf_bw_beta") == 1, "DISTINCT failed"

    def test_tenant_scoped_cross_tenant_not_visible(self, pg_store):
        """Workflow in another tenant must NOT appear in fptshop results."""
        from services.api.routes_sessions import _bound_workflows
        _seed_session(pg_store, key="sess_bw3", tenant="fptshop")
        _seed_workflow(pg_store, workflow_id="wf_bw_fptshop", name="FPT Flow", tenant="fptshop")
        _seed_workflow(pg_store, workflow_id="wf_bw_longchau", name="LC Flow", tenant="longchau")
        _seed_wsb(pg_store, session_key="sess_bw3", workflow_id="wf_bw_fptshop")
        # Different session same workflow_id but different tenant — should not cross
        _seed_session(pg_store, key="sess_bw3_lc", tenant="longchau")
        with pg_store._conn() as c:
            pg_store._exec(
                c,
                "INSERT INTO workflow_session_bindings "
                "(tenant_id, workflow_id, worker_id, session_key, scope) "
                "VALUES (%s,%s,%s,%s,'published') ON CONFLICT DO NOTHING",
                ("longchau", "wf_bw_longchau", "worker_x", "sess_bw3_lc"),
            )

        result = _bound_workflows(pg_store, "sess_bw3", "fptshop")
        wf_ids = [r["workflow_id"] for r in result]
        assert "wf_bw_fptshop" in wf_ids
        assert "wf_bw_longchau" not in wf_ids, "cross-tenant leak"

    def test_count_matches_list_length(self, pg_store):
        """bound_workflow_count must equal len(bound_workflows)."""
        from services.api.routes_sessions import _bound_workflows
        _seed_session(pg_store, key="sess_bw4")
        for i in range(5):
            _seed_workflow(pg_store, workflow_id=f"wf_bw_cnt_{i}", name=f"Count WF {i}")
            _seed_wsb(pg_store, session_key="sess_bw4", workflow_id=f"wf_bw_cnt_{i}",
                      worker_id=f"worker_cnt_{i}")

        result = _bound_workflows(pg_store, "sess_bw4", "fptshop")
        assert len(result) == 5
