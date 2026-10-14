"""Gating MR2 item B — Temporal fail-loud on run submission.

When the durable workflow engine (Temporal) client is ``None`` (host unset OR
connect failed), run submission must:
  * require_temporal=true  → 503 (NO non-durable in-process fallback)
  * require_temporal=false → fall back to the in-process executor (run created)

The Temporal client is monkeypatched to ``None`` so the test never needs a live
Temporal server; ``AGENTOPS_REQUIRE_TEMPORAL`` selects the policy.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against the isolated cluster-PG DB (real-PG harness).

    The in-process fallback path exercised here hits the runs.workflow_id FK that
    PostgreSQL enforces (and SQLite didn't) — this is the regression that proves the
    create_run-uses-persisted-workflow-id fix (routes_runs.py)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOPS_DEV_AUTH", "1")
        # Temporal host unset so the cause string is deterministic; the client is
        # also force-None below regardless.
        mp.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store  # bind the singleton to the cloned PG DB
        yield app_mod
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


def _client_for(app_mod, username: str) -> TestClient:
    c = TestClient(app_mod.app)
    resp = c.post("/auth/login", json={"username": username, "password": "demo"})
    c.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"
    return c


def _create_workflow(client: TestClient) -> str:
    # ONE trivial noop step → no session keys (so preflight/binding are skipped and
    # the submission reaches the Temporal-vs-fallback branch directly) BUT a non-empty
    # ``steps`` list so the R-2 NOT_RUNNABLE gate (which rejects a stepless/empty-steps
    # workflow as a silent-noop) does not fire — the branch under test is Temporal
    # availability, not workflow content. The definition carries id/name so the
    # in-process ``parse_workflow`` accepts it (WorkflowDefinition requires id + name).
    resp = client.post("/workflows", json={
        "name": "FailLoud WF", "domain": "finance",
        "definition": {"id": "failloud-wf", "name": "FailLoud WF",
                       "steps": [{"id": "noop1", "type": "noop", "title": "noop"}]},
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _force_temporal_client_none(monkeypatch, app_mod):
    async def _none():
        return None
    # Patch the source (app) so both app.py and routes_runs (which re-imports it)
    # observe None.
    monkeypatch.setattr(app_mod, "_get_temporal_client", _none)


def test_require_temporal_true_client_none_returns_503(app_mod, monkeypatch):
    monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", "true")
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 503, resp.text
    assert "Temporal" in resp.json()["detail"]


def test_require_temporal_false_client_none_uses_in_process(app_mod, monkeypatch):
    monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", "false")
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]
    assert run_id
    # The in-process executor created a real run row.
    got = client.get(f"/runs/{run_id}")
    assert got.status_code == 200, got.text


def test_require_temporal_unset_defaults_to_fallback(app_mod, monkeypatch):
    # Default (unset) must behave like false → dev fallback, run created.
    monkeypatch.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_id"]


def test_get_require_temporal_bool_parsing(monkeypatch):
    from services.api.config import get_require_temporal
    for truthy in ("1", "true", "True", "YES", "on"):
        monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", truthy)
        assert get_require_temporal() is True
    for falsy in ("0", "false", "no", "off", "", "maybe"):
        monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", falsy)
        assert get_require_temporal() is False
    monkeypatch.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)
    assert get_require_temporal() is False


# ── cancel_run: fail-loud BEFORE mutating status (no orphan-state) ────────────
# Regression for the connect-failed path: cancel must NOT mark the run "cancelled"
# in the DB when Temporal is required (prod) but the client is None — otherwise
# the DB claims "cancelled" while the durable workflow keeps running.

class _FakeStore:
    def __init__(self):
        self.status_calls: list = []
        self.audit_calls: list = []

    def get_run(self, run_id):
        return {"id": run_id, "status": "running"}

    def set_run_status(self, run_id, status, error=None, **kw):
        self.status_calls.append((run_id, status))

    def audit(self, **kw):
        self.audit_calls.append(kw)


def test_cancel_require_temporal_client_none_503_no_status_flip(monkeypatch):
    """require_temporal=true + client None (host unset OR connect-failed) → 503
    and the run is NOT flipped to 'cancelled' (no orphan-state)."""
    import asyncio
    from fastapi import HTTPException
    import services.api.routes_runs as rr

    monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", "true")
    store = _FakeStore()
    monkeypatch.setattr(rr, "_get_store", lambda: store)

    async def _none():
        return None
    monkeypatch.setattr(rr, "_get_temporal_client", _none)

    class _P:
        username = "u1"

    from services.api.errors import AppException
    with pytest.raises(AppException) as ei:
        asyncio.run(rr.cancel_run("run-x", p=_P(), _gate="ok"))
    assert ei.value.definition.status == 503
    assert store.status_calls == [], "run must NOT be marked cancelled on prod outage"


def test_cancel_require_temporal_false_client_none_marks_cancelled(monkeypatch):
    """Dev fallback: client None + require_temporal unset → run cancelled in DB,
    no durable workflow to cancel."""
    import asyncio
    import services.api.routes_runs as rr

    monkeypatch.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)
    store = _FakeStore()
    monkeypatch.setattr(rr, "_get_store", lambda: store)

    async def _none():
        return None
    monkeypatch.setattr(rr, "_get_temporal_client", _none)

    class _P:
        username = "u1"

    out = asyncio.run(rr.cancel_run("run-x", p=_P(), _gate="ok"))
    assert out["status"] == "cancelled"
    assert ("run-x", "cancelled") in store.status_calls
