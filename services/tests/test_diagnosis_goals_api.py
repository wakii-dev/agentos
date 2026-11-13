"""API + integration tests for /diagnosis/* and /goals/* (R-05..R-10).

Proves: bottleneck ranking surfaces over HTTP with evidence; hard tenant
isolation (fptshop never sees long_chau); objective validation + status; the
from-bottleneck loop records the originating ref.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

# Seeded INSIDE the trailing windows the endpoints read (``window_days=90`` →
# ``bottleneck_service._trailing_window`` = [now-90d, now)). A fixed calendar date fell
# out of that window on 2026-08-08 and every ranking/evidence test went red by the
# wall clock (#1611); ten days back keeps the data in-window on any day.
_BASE = (datetime.now(timezone.utc) - timedelta(days=10)).replace(microsecond=0)


def _seed_run(store, *, run_id, tenant, started, domain="finance"):
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, finished_at, inputs_json, workspace, initiator, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (run_id, "wf.tax", "1.0.0", "succeeded", started,
             started + timedelta(minutes=5),
             store._json({"chain": tenant, "domain": domain}), "/tmp", "t", tenant))


def _seed_approval(store, *, approval_id, run_id, step_id, role, created, decided):
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, "
            "status, payload_json, decided_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (approval_id, run_id, step_id, role, "approved" if decided else "pending",
             store._json({}), decided if decided else None, created))


@pytest.fixture
def env(pg_store):
    from fastapi.testclient import TestClient

    store = pg_store
    # Seed the workflows FK parent (runs.workflow_id REFERENCES workflows(id)).
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s,%s) "
                    "ON CONFLICT (id) DO NOTHING", ("wf.tax", "Tax"))
    # fptshop: a slow gate (big wait) + a fast gate.
    _seed_run(store, run_id="fp1", tenant="fptshop", started=_BASE)
    _seed_run(store, run_id="fp2", tenant="fptshop", started=_BASE)
    _seed_approval(store, approval_id="a1", run_id="fp1", step_id="gate_slow",
                   role="finance.approver", created=_BASE,
                   decided=_BASE + timedelta(hours=10))
    _seed_approval(store, approval_id="a2", run_id="fp2", step_id="gate_slow",
                   role="finance.approver", created=_BASE,
                   decided=_BASE + timedelta(hours=12))
    _seed_approval(store, approval_id="a3", run_id="fp1", step_id="gate_fast",
                   role="finance.approver", created=_BASE,
                   decided=_BASE + timedelta(minutes=2))
    # long_chau: a gate that must NEVER surface to fptshop.
    _seed_run(store, run_id="lc1", tenant="long_chau", started=_BASE)
    _seed_approval(store, approval_id="lc_a1", run_id="lc1", step_id="lc_secret_gate",
                   role="finance.approver", created=_BASE,
                   decided=_BASE + timedelta(hours=20))

    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), store


def _hdr(username):
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── diagnosis auth + ranking (R-05) ───────────────────────────────────────────
def test_bottlenecks_requires_auth(env):
    client, _ = env
    assert client.get("/diagnosis/bottlenecks").status_code in (401, 403)


def test_bottlenecks_ranked_for_finance(env):
    client, _ = env
    r = client.get("/diagnosis/bottlenecks", params={"window_days": 90},
                   headers=_hdr("finance.lead"))
    assert r.status_code == 200
    body = r.json()
    assert body["scope"]["tenant_id"] == "fptshop"
    refs = [b["ref"] for b in body["bottlenecks"]]
    # the slow gate must rank above the fast gate.
    assert "finance.approver::gate_slow" in refs
    slow = next(b for b in body["bottlenecks"] if b["ref"] == "finance.approver::gate_slow")
    fast = next(b for b in body["bottlenecks"] if b["ref"] == "finance.approver::gate_fast")
    assert slow["rank"] < fast["rank"]
    # the slow gate carries evidence refs.
    assert slow["evidence"]


# ── R-05 tenant isolation ─────────────────────────────────────────────────────
def test_fptshop_cannot_see_long_chau_bottleneck(env):
    client, _ = env
    r = client.get("/diagnosis/bottlenecks", params={"window_days": 90},
                   headers=_hdr("finance.lead"))
    refs = [b["ref"] for b in r.json()["bottlenecks"]]
    assert not any("lc_secret_gate" in ref for ref in refs)


def test_scope_all_admin_only(env):
    client, _ = env
    bad = client.get("/diagnosis/bottlenecks", params={"scope": "all", "window_days": 90},
                     headers=_hdr("finance.lead"))
    assert bad.status_code == 403
    ok = client.get("/diagnosis/bottlenecks", params={"scope": "all", "window_days": 90},
                    headers=_hdr("admin.platform"))
    assert ok.status_code == 200
    refs = [b["ref"] for b in ok.json()["bottlenecks"]]
    # admin cross-tenant view sees BOTH chains' gates.
    assert any("lc_secret_gate" in ref for ref in refs)
    assert any("gate_slow" in ref for ref in refs)


def test_evidence_endpoint(env):
    client, _ = env
    r = client.get("/diagnosis/bottlenecks/finance.approver::gate_slow/evidence",
                   params={"window_days": 90}, headers=_hdr("finance.lead"))
    assert r.status_code == 200
    assert r.json()["evidence"]
    # unknown ref → 404, no existence leak.
    miss = client.get("/diagnosis/bottlenecks/nope::nope/evidence",
                      params={"window_days": 90}, headers=_hdr("finance.lead"))
    assert miss.status_code == 404


def test_refresh_snapshot_role_gated(env):
    client, store = env
    bad = client.post("/diagnosis/refresh", params={"window_days": 30},
                      headers=_hdr("finance.auditor"))
    assert bad.status_code == 403
    ok = client.post("/diagnosis/refresh", params={"window_days": 30},
                     headers=_hdr("finance.lead"))
    assert ok.status_code == 200
    assert ok.json()["workspace"] == "fptshop"


# ── goals validation + CRUD (R-07) ────────────────────────────────────────────
def _objective_body(**over):
    body = {
        "title": "Cut tax_reconciliation cycle-time 50%",
        "metric_key": "cycle_time_p50_seconds",
        "direction": "decrease",
        "baseline_value": 100.0,
        "baseline_at": "2026-01-01T00:00:00+00:00",
        "target_value": 50.0,
        "horizon_date": "2026-07-01",
        "domain": "finance",
    }
    body.update(over)
    return body


def test_create_objective_validates_direction(env):
    client, _ = env
    # decrease with target >= baseline → 400 field error.
    bad = client.post("/goals", json=_objective_body(target_value=120.0),
                      headers=_hdr("finance.lead"))
    assert bad.status_code == 400
    assert bad.json()["detail"]["field"] == "target_value"


def test_create_and_list_objective(env):
    client, _ = env
    r = client.post("/goals", json=_objective_body(), headers=_hdr("finance.lead"))
    assert r.status_code == 200
    obj = r.json()
    assert obj["objective_id"].startswith("obj_")
    assert obj["workspace"] == "fptshop"
    # list returns it, enriched with status + realized.
    lst = client.get("/goals", params={"domain": "finance"}, headers=_hdr("finance.lead"))
    assert lst.status_code == 200
    assert any(o["objective_id"] == obj["objective_id"] for o in lst.json()["objectives"])


def test_create_objective_write_gated(env):
    client, _ = env
    bad = client.post("/goals", json=_objective_body(), headers=_hdr("finance.auditor"))
    assert bad.status_code == 403


def test_objective_tenant_isolation(env):
    client, _ = env
    r = client.post("/goals", json=_objective_body(), headers=_hdr("finance.lead"))
    obj_id = r.json()["objective_id"]
    # admin.platform is long_chau → must not see fptshop's objective.
    other = client.get(f"/goals/{obj_id}/series", headers=_hdr("admin.platform"))
    assert other.status_code == 404


def test_trackable_metrics_endpoint(env):
    client, _ = env
    r = client.get("/goals/metrics", headers=_hdr("finance.lead"))
    assert r.status_code == 200
    keys = [m["key"] for m in r.json()["metrics"]]
    assert "cycle_time_p50_seconds" in keys


# ── R-10 from-bottleneck loop ─────────────────────────────────────────────────
def test_create_from_bottleneck_records_ref(env):
    client, _ = env
    body = _objective_body()
    body["bottleneck_ref"] = {"ref": "finance.approver::gate_slow", "kind": "gate"}
    r = client.post("/goals/from-bottleneck", json=body, headers=_hdr("finance.lead"))
    assert r.status_code == 200
    assert r.json()["bottleneck_ref"]["ref"] == "finance.approver::gate_slow"


def test_from_bottleneck_requires_ref(env):
    client, _ = env
    r = client.post("/goals/from-bottleneck", json=_objective_body(),
                    headers=_hdr("finance.lead"))
    assert r.status_code == 400
    assert r.json()["detail"]["field"] == "bottleneck_ref"
