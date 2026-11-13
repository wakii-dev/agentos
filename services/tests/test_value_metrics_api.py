"""API tests for /metrics/value/* — auth, tenant isolation, assumptions (R-06..R-09).

Proves the hard isolation contract: a fptshop principal (finance.lead) can never
read long_chau data, scope=all is admin-only, and the assumptions write is
owner-gated + audited.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

_BASE = datetime(2026, 5, 1, 8, 0, 0)


def _iso(dt):
    return dt.isoformat()


def _seed_run(store, *, run_id, tenant, started, finished, workflow="wf.a"):
    with store._conn() as c:
        # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
        store._exec(c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING", (workflow, workflow))
        # inputs_json is a JSONB column → bind via store._json (psycopg Json wrapper).
        store._exec(c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, finished_at, inputs_json, workspace, initiator, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (run_id, workflow, "1.0.0", "succeeded", _iso(started), _iso(finished),
             store._json({"chain": tenant, "domain": "finance"}), "/tmp", "t", tenant))


def _seed_step(store, *, run_id, step_id, step_type, status):
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO run_steps (run_id, step_id, step_type, status, started_at, tenant_id) "
            "VALUES (?,?,?,?,?, 'frt')", (run_id, step_id, step_type, status, _iso(_BASE)))


@pytest.fixture
def env(pg_store, monkeypatch):
    """TestClient + store seeded with one fptshop run and one long_chau run."""
    from fastapi.testclient import TestClient

    store = pg_store  # real PgStore on an isolated cloned PG DB (was: per-test SQLite file)
    # Isolation: point the env-resolved SoT singletons (rbac_permissions_store) at
    # THIS test's cloned DB so the metrics.read gate reads the clean template-seeded
    # RBAC matrix. Otherwise rbac reads the SHARED per-worker flip DB, which
    # test_rbac_matrix mutates via set_roles('metrics.read', …) and only resets its
    # IN-MEMORY singleton (not the PG row) — leaking a reduced role set that 403s
    # finance.lead here.
    monkeypatch.setenv("AGENTOS_DB_URL", store.dsn)
    from services.runtime import rbac_permissions_store
    rbac_permissions_store.reset_store()
    # fptshop: 1 auto worker step
    _seed_run(store, run_id="fp1", tenant="fptshop", started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="fp1", step_id="s1", step_type="worker", status="succeeded")
    # long_chau: 1 auto worker step (must never surface to fptshop)
    _seed_run(store, run_id="lc1", tenant="long_chau", started=_BASE,
              finished=_BASE + timedelta(minutes=9))
    _seed_step(store, run_id="lc1", step_id="s1", step_type="worker", status="succeeded")

    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), store


def _hdr(username):
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _win():
    return {"from": _iso(_BASE - timedelta(days=1)), "to": _iso(_BASE + timedelta(days=2))}


# ── auth ─────────────────────────────────────────────────────────────────────
def test_summary_requires_auth(env):
    client, _ = env
    assert client.get("/metrics/value/summary").status_code in (401, 403)


def test_summary_ok_for_finance(env):
    client, _ = env
    r = client.get("/metrics/value/summary", params=_win(), headers=_hdr("finance.lead"))
    assert r.status_code == 200
    body = r.json()
    assert body["tenant_id"] == "fptshop"
    assert body["automation"]["decision_steps"] == 1
    assert body["automation"]["auto_steps"] == 1


# ── R-06 tenant isolation ────────────────────────────────────────────────────
def test_fptshop_cannot_see_long_chau(env):
    client, _ = env
    # finance.lead is in fptshop; long_chau's run must not be counted.
    r = client.get("/metrics/value/summary", params=_win(), headers=_hdr("finance.lead"))
    assert r.status_code == 200
    body = r.json()
    assert body["tenant_id"] == "fptshop"
    # only the single fptshop step is visible
    assert body["automation"]["decision_steps"] == 1
    # breakdown likewise only contains fptshop groups
    rb = client.get("/metrics/value/breakdown", params=_win(), headers=_hdr("finance.lead"))
    assert rb.status_code == 200
    groups = rb.json()["groups"]
    assert sum(g["automation_rate"] is not None for g in groups) >= 1
    assert rb.json()["tenant_id"] == "fptshop"


def test_scope_all_forbidden_for_non_admin(env):
    client, _ = env
    r = client.get("/metrics/value/summary", params={**_win(), "scope": "all"},
                   headers=_hdr("finance.lead"))
    assert r.status_code == 403


def test_scope_all_allowed_for_admin(env):
    client, _ = env
    # admin.platform is long_chau but scope=all aggregates BOTH tenants
    r = client.get("/metrics/value/summary", params={**_win(), "scope": "all"},
                   headers=_hdr("admin.platform"))
    assert r.status_code == 200
    body = r.json()
    assert body["scope"] == "all"
    assert body["tenant_count"] == 2
    tenants = {t["tenant_id"] for t in body["tenants"]}
    assert tenants == {"fptshop", "long_chau"}


# ── R-09 assumptions write ───────────────────────────────────────────────────
def test_assumptions_write_owner_gated(env):
    client, _ = env
    # finance.approver lacks the write role
    r = client.put("/metrics/value/assumptions",
                   json={"loaded_labor_rate_usd": 50}, headers=_hdr("finance.approver"))
    assert r.status_code == 403


def test_assumptions_write_persists_and_audits(env):
    client, store = env
    r = client.put("/metrics/value/assumptions",
                   json={"manual_minutes_per_step": 20, "loaded_labor_rate_usd": 50,
                         "token_price_per_1k": 0.01},
                   headers=_hdr("finance.lead"))
    assert r.status_code == 200
    assert r.json()["tenant_id"] == "fptshop"

    # persisted under the fptshop tenant
    with store._conn() as c:
        rows = store._fetchall(c,
            "SELECT key, value FROM tenant_config WHERE tenant_id = ?", ("fptshop",))
    kv = {dict(x)["key"]: dict(x)["value"] for x in rows}
    assert kv["roi.loaded_labor_rate_usd"] == "50.0"

    # audit trail emitted
    with store._conn() as c:
        audits = store._fetchall(c,
            "SELECT event_type FROM audit_events WHERE event_type = ?",
            ("roi.assumptions.updated",))
    assert len(audits) == 1

    # the value chain now resolves (configured=True)
    rs = client.get("/metrics/value/summary", params=_win(), headers=_hdr("finance.lead"))
    assert rs.json()["assumptions"]["configured"] is True


def test_assumptions_write_rejects_empty_body(env):
    client, _ = env
    r = client.put("/metrics/value/assumptions", json={}, headers=_hdr("finance.lead"))
    assert r.status_code == 400


# ── R-08 definitions ─────────────────────────────────────────────────────────
def test_definitions_returns_catalog(env):
    client, _ = env
    r = client.get("/metrics/value/definitions", headers=_hdr("finance.lead"))
    assert r.status_code == 200
    keys = {m["key"] for m in r.json()["metrics"]}
    assert "automation_rate" in keys and "net_value_usd" in keys
