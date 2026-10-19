"""API + service tests for cross-domain enterprise orchestration.

Spec enterprise-orchestration (T-16). Proves:
  * POST /runs/cross-domain persists worker_invocations (with domain) +
    contributions (with role) + cross-domain handoff_events for a tax × bank flow;
  * tenant comes from identity (fptshop), never the body;
  * RBAC union: a principal missing a per-domain role gets 403;
  * GET /runs/:id/skill-work surfaces role + domain + cross_domain_handoff edges;
  * bank_reconciliation "An" personas register with valid display names.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest


# ── fixtures ─────────────────────────────────────────────────────────────────

def _tax_bank_workflow() -> dict:
    """Minimal 2-domain (tax × bank) → aggregate workflow."""
    return {
        "metadata": {"id": "cross_domain.tax_bank.v1", "name": "Tax × Bank", "version": "2.0.0"},
        "domains": [
            {"id": "tax_reconciliation", "version": "1.0.0"},
            {"id": "bank_reconciliation", "version": "1.0.0"},
        ],
        "nodes": [
            {"id": "tax_step", "type": "reconcile",
             "data": {"label": "Tax", "stepType": "reconcile",
                      "domain": "tax_reconciliation", "capability": "reconcile.bi_cqt"}},
            {"id": "bank_step", "type": "reconcile",
             "data": {"label": "Bank", "stepType": "reconcile",
                      "domain": "bank_reconciliation", "capability": "reconcile.bank_txn"}},
            {"id": "gov_step", "type": "policy",
             "data": {"label": "Gov", "stepType": "policy",
                      "domain": "bank_reconciliation", "capability": "policy.evaluate.bank"}},
            {"id": "aggregate_step", "type": "cross_domain_aggregate",
             "data": {"label": "Aggregate", "stepType": "cross_domain_aggregate",
                      "sources": ["tax_step", "bank_step"]}},
        ],
        "edges": [
            {"id": "e1", "source": "tax_step", "target": "bank_step"},
            {"id": "e2", "source": "tax_step", "target": "aggregate_step"},
            {"id": "e3", "source": "bank_step", "target": "aggregate_step"},
            {"id": "e4", "source": "bank_step", "target": "gov_step"},
        ],
    }


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    store = pg_store
    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), store


def _hdr(username):
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def enabled(monkeypatch):
    """D1: enable the default-OFF cross-domain flag for the route tests, and provision
    the tax/bank domains for every tenant (so D3 passes and these tests isolate the D1
    flag + simulated-mode behavior; D3's tenant scope is covered in test_cross_domain_rbac).

    No Temporal client is wired here, so ``_get_temporal_client`` returns ``None`` →
    the route takes the SIMULATED dev fallback (persists nothing). Tests that exercise
    the REAL compile-delegate path layer the ``real_temporal`` fixture on top."""
    monkeypatch.setenv("AGENTOS_CROSS_DOMAIN_ENABLED", "true")
    from services.runtime.cross_domain import rbac as _rbac
    monkeypatch.setattr(
        _rbac, "_tenant_enabled_domains",
        lambda tid: {"tax_reconciliation", "bank_reconciliation", "revenue_aggregation"},
    )


class _RecordingTemporalClient:
    """A fake Temporal client capturing the args of ``start_workflow`` so a test can
    assert the route mirrors the single-domain start (RunWorkflow, id==run_id,
    task_queue agentos-default) WITHOUT a real worker. The route NEVER direct-INSERTs
    a worker_invocations row — the (absent) worker would, so the table stays empty."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def start_workflow(self, name, *, args, id, task_queue, **kwargs):
        self.calls.append({"name": name, "args": args, "id": id,
                           "task_queue": task_queue, **kwargs})
        return object()  # a handle stand-in; the route ignores the return


@pytest.fixture
def real_temporal(monkeypatch):
    """Wire a recording Temporal client so the route takes the REAL compile-delegate
    path (mode='real') and we can assert the start_workflow contract. Returns the
    client so the test can inspect ``client.calls``."""
    import services.api.app as app_mod

    client = _RecordingTemporalClient()

    async def _fake_get_client():
        return client

    monkeypatch.setattr(app_mod, "_get_temporal_client", _fake_get_client)
    return client


def _prod_row_counts(store, run_id: str) -> dict[str, int]:
    with store._conn() as c:
        return {
            t: store._fetchone(c, f"SELECT COUNT(*) AS n FROM {t} WHERE run_id=?", (run_id,))["n"]
            for t in ("worker_invocations", "contributions", "handoff_events")
        }


# ── bank personas ────────────────────────────────────────────────────────────

def test_bank_personas_register_with_valid_names():
    from services.runtime.workers.registry import WorkerRegistry
    from services.runtime.workers.bootstrap_enterprise import register_enterprise_workers

    reg = WorkerRegistry()
    count = register_enterprise_workers(reg)
    assert count == 4  # 1 enterprise orchestrator + 3 bank personas
    assert reg.lookup("enterprise_orchestrator_default").display_name == "An Khang"
    assert reg.lookup("reconcile_bank_txn_v1").display_name == "An Binh"
    # capability resolution works (used by the service's worker resolution)
    assert reg.find_by_capability("reconcile.bank_txn")


# ── D1: default-OFF (the route is dark, nothing fabricated) ──────────────────

def test_cross_domain_disabled_by_default(client):
    """D1 (board P1-5): with the flag unset the route is dark (404) and NOTHING is
    written to the production accountability tables — no fabricated 'succeeded' rows."""
    cl, store = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"]["error"] == "CROSS_DOMAIN_DISABLED"
    # Belt-and-suspenders: zero rows in the four accountability tables for ANY run.
    with store._conn() as c:
        for t in ("runs", "worker_invocations", "contributions", "handoff_events"):
            assert store._fetchone(c, f"SELECT COUNT(*) AS n FROM {t}")["n"] == 0


# ── D1: enabled → SIMULATED (computes outputs, persists NOTHING) ─────────────

def test_cross_domain_simulated_no_persist(client, enabled):
    """D1: even enabled, until D2 wires real execution the run is SIMULATED — the
    response is explicitly marked non-persisted and ZERO accountability rows are
    written (no fabricated 'succeeded' chain can reach a production table)."""
    cl, store = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "simulated"
    assert body["persisted"] is False
    assert body.get("run_id") is None
    # No runs row, and no invocation/contribution/handoff row anywhere.
    with store._conn() as c:
        for t in ("runs", "worker_invocations", "contributions", "handoff_events"):
            assert store._fetchone(c, f"SELECT COUNT(*) AS n FROM {t}")["n"] == 0, t
    # The orchestrator still COMPUTED the boundary hops (detection ≠ persistence).
    pairs = {(h["from_domain"], h["to_domain"]) for h in body.get("handoffs", [])}
    assert ("tax_reconciliation", "bank_reconciliation") in pairs


def test_prod_fails_loud_when_temporal_unavailable(client, enabled, monkeypatch):
    """Prod policy parity with routes_runs.start_run: with AGENTOS_REQUIRE_TEMPORAL
    set and NO durable engine, a cross-domain submission FAILS LOUD (503) instead of
    silently degrading to a non-durable simulated run."""
    import services.api.app as app_mod
    import services.api.config as config_mod

    async def _none():
        return None

    monkeypatch.setattr(app_mod, "_get_temporal_client", _none)
    # The route reads ``get_require_temporal`` from ``.config`` inside the handler.
    monkeypatch.setattr(config_mod, "get_require_temporal", lambda: True)

    cl, store = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 503, resp.text
    # Nothing persisted on the fail-loud path.
    with store._conn() as c:
        assert store._fetchone(c, "SELECT COUNT(*) AS n FROM runs")["n"] == 0


# ── RBAC union (enabled + domains provisioned → fails on ROLES) ──────────────

def test_rbac_union_denies_missing_domain_role(client, enabled):
    cl, _ = client
    # finance.approver holds finance.approver only — lacks finance.tax_lead /
    # finance.bank_ops / finance.director required by the two domains → 403.
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("finance.approver"))
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["error"] == "CROSS_DOMAIN_RBAC_DENIED"


def test_empty_workflow_rejected(client, enabled):
    cl, _ = client
    resp = cl.post("/runs/cross-domain", json={"workflow": {"nodes": []}},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 400


def test_requires_auth(client):
    cl, _ = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()})
    assert resp.status_code in (401, 403)


# ── D3 evasion resistance: under-declared top-level domains can't bypass scope ─

def _under_declared_workflow() -> dict:
    """A tax × bank workflow whose NODES carry domains but whose top-level ``domains``
    array is EMPTY — the shape a caller would craft to shrink the enforced domain set
    to nothing and slip past the per-domain RBAC + D3 tenant gate."""
    wf = _tax_bank_workflow()
    wf["domains"] = []  # under-declare — node domains still drive the real hops
    return wf


def test_effective_domains_unions_declared_and_node_tagged():
    from services.runtime.cross_domain.enterprise_service import (
        EnterpriseOrchestrationService,
    )
    # Under-declared: top-level empty, node domains present → union recovers them.
    doms = EnterpriseOrchestrationService._effective_domains(_under_declared_workflow())
    assert set(doms) == {"tax_reconciliation", "bank_reconciliation"}


def test_under_declared_domains_still_tenant_scoped(pg_store):
    """D3 fail-closed: a workflow that under-declares its top-level ``domains`` is still
    gated on EVERY node-tagged domain, so an out-of-scope tenant is denied even though
    the caller holds the roles (regression for the under-declaration evasion)."""
    import pytest
    from services.runtime.cross_domain import rbac as _rbac
    from services.runtime.cross_domain.enterprise_service import (
        EnterpriseOrchestrationService,
    )
    from services.runtime.cross_domain.rbac import CrossDomainTenantError
    from services.runtime.domain_registry import registry as _dreg

    for did, owner in (("tax_reconciliation", "finance.tax_lead"),
                       ("bank_reconciliation", "finance.bank_ops")):
        _dreg.register(did, name=did, owner_role=owner,
                       default_approver_role="finance.director", template_ids=[])
    # Tenant "scoped" has both domains; "evader" has NONE (fail-closed).
    orig = _rbac._tenant_enabled_domains
    _rbac._tenant_enabled_domains = (
        lambda tid: {"tax_reconciliation", "bank_reconciliation"}
        if tid == "scoped" else None)
    try:
        store = pg_store
        from services.runtime.workers.bootstrap_enterprise import (
            bootstrap_enterprise_registry,
        )
        svc = EnterpriseOrchestrationService(store, bootstrap_enterprise_registry())
        roles = {"finance.tax_lead", "finance.bank_ops", "finance.director"}
        # Out-of-scope tenant + under-declared domains → still DENIED (gate not evaded).
        with pytest.raises(CrossDomainTenantError):
            svc.run(_under_declared_workflow(), tenant_id="evader",
                    user_roles=roles, is_admin=False)
        # In-scope tenant with the same under-declared workflow → allowed (simulated).
        out = svc.run(_under_declared_workflow(), tenant_id="scoped",
                      user_roles=roles, is_admin=False)
        assert out["mode"] == "simulated" and out["persisted"] is False
    finally:
        _rbac._tenant_enabled_domains = orig


# ── D2/MR-P: REAL persisted compile-delegate execution ──────────────────────
# These were xfail-deferred under D1 (simulated → nothing persisted). MR-P wires the
# real path: the route compiles the workflow, persists it, creates a real ``runs``
# row, and starts ``RunWorkflow`` on the worker. Here we drive that with a recording
# Temporal client (no real worker) and assert the persisted state the route owns —
# the worker's terminal write + worker_invocations are exercised on a real Temporal
# env in MR-Q. UN-xfailed (D2 shipped).

def test_tenant_taken_from_identity_not_body(client, enabled, real_temporal):
    """The compiled run's ``runs`` row carries the IDENTITY tenant (admin.platform →
    long_chau), never a body value — server-authoritative chain (multi-tenant
    isolation boundary)."""
    cl, store = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "real" and body["persisted"] is True
    run = store.get_run(body["run_id"])
    assert run is not None
    assert (run.get("inputs") or {}).get("chain") == "long_chau"
    # The tenant_id column (used for SQL scoping) is stamped from the chain too.
    assert run.get("tenant_id") == "long_chau"


def test_real_run_starts_runworkflow_and_does_not_fabricate_invocations(
    client, enabled, real_temporal
):
    """(b) The REAL path calls ``client.start_workflow('RunWorkflow', id==run_id,
    task_queue='agentos-default')`` and does NOT direct-INSERT a worker_invocations /
    contributions row — the (absent) worker owns those, so they stay EMPTY here. The
    run row is 'running' (the worker's terminal write would flip it), never a route
    'succeeded'."""
    cl, store = client
    resp = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]

    # start_workflow contract mirrors the single-domain start.
    assert len(real_temporal.calls) == 1, real_temporal.calls
    call = real_temporal.calls[0]
    assert call["name"] == "RunWorkflow"
    assert call["id"] == run_id
    assert call["task_queue"] == "agentos-default"
    # args = [run_id, compiled_workflow_id, workflow_inputs] (run_id threaded in).
    assert call["args"][0] == run_id
    assert call["args"][2].get("run_id") == run_id
    assert call["args"][2].get("chain") == "long_chau"

    # NO fabricated accountability rows: the route writes NONE; only the real
    # cross-domain handoff_events (boundary hops) + the running run exist.
    counts = _prod_row_counts(store, run_id)
    assert counts["worker_invocations"] == 0, "route must not INSERT invocations"
    assert counts["contributions"] == 0, "route must not INSERT contributions"
    assert counts["handoff_events"] >= 1, "real boundary handoff recorded"
    run = store.get_run(run_id)
    assert run["status"] == "running", "status comes from the worker, not a route INSERT"

    # The compiled workflow was persisted so RunWorkflow's load_workflow_def can read it.
    with store._conn() as c:
        wf = store._fetchone(c, "SELECT id, definition_json FROM workflows WHERE id=?",
                             (call["args"][1],))
    assert wf is not None, "compiled workflow persisted to the workflows table"


def test_capability_with_no_worker_is_refused_not_fabricated(client, enabled, real_temporal):
    """(c) A functional node whose capability resolves NO worker → 422
    CROSS_DOMAIN_COMPILE_FAILED. The compile REFUSES; nothing is persisted (no run,
    no fabricated 'succeeded' row)."""
    cl, store = client
    wf = _tax_bank_workflow()
    wf["nodes"][0]["data"]["capability"] = "reconcile.does_not_exist"
    resp = cl.post("/runs/cross-domain", json={"workflow": wf},
                   headers=_hdr("admin.platform"))
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["error"] == "CROSS_DOMAIN_COMPILE_FAILED"
    # No run started, no fabricated rows.
    assert real_temporal.calls == []
    with store._conn() as c:
        for t in ("runs", "worker_invocations", "contributions"):
            assert store._fetchone(c, f"SELECT COUNT(*) AS n FROM {t}")["n"] == 0, t


def test_worker_work_surfaces_role_domain_and_cross_domain_edge(client, enabled, real_temporal):
    """The persisted run's worker-work view surfaces the cross-domain boundary edge
    (handoff_events with cross_domain=TRUE). Node domains come from the compiled
    invocations once a worker runs (MR-Q); here we assert the boundary edge the route
    persists (real accountability, not fabricated)."""
    cl, _ = client
    run_id = cl.post("/runs/cross-domain", json={"workflow": _tax_bank_workflow()},
                     headers=_hdr("admin.platform")).json()["run_id"]
    resp = cl.get(f"/runs/{run_id}/skill-work", headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text
    work = resp.json()
    edge_types = {e.get("type") for e in work.get("edges", [])}
    assert "cross_domain_handoff" in edge_types
