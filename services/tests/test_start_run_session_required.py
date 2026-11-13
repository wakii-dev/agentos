"""Issue #8 Defect B fail-fast — start_run refuses a structurally-session-gated
run when no live/bound session resolved for a needed portal.

A workflow whose step declares ``capability: fetch.cqt`` (the authoritative
binding signal) WILL read a CQT portal session at runtime. If the run inputs
carry no concrete session key for that portal, the run is structurally
guaranteed to fail deep inside the fetch activity. ``start_run`` must instead
return an actionable ``409 SESSION_REQUIRED`` BEFORE dispatching to Temporal.

A generic workflow (no fetch capability, no session field) must STILL be
dispatchable (regression: no over-gating).

Uses the SQLite reload harness from test_temporal_fail_loud.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against the isolated cluster-PG DB (real-PG harness).

    The dispatch (200) cases go through the in-process fallback, which inserts a
    run row — so they exercise the runs.workflow_id FK that PostgreSQL enforces."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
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


def _create_workflow(client: TestClient, definition: dict) -> str:
    resp = client.post("/workflows", json={
        "name": definition.get("name", "WF"), "domain": "finance",
        "definition": definition,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _force_temporal_client_none(monkeypatch, app_mod):
    async def _none():
        return None
    monkeypatch.setattr(app_mod, "_get_temporal_client", _none)


def test_fetch_capability_no_session_returns_409_session_required(app_mod, monkeypatch):
    """A workflow declaring a ``fetch.cqt`` step with NO bound session → 409
    SESSION_REQUIRED, listing the missing portal — and NEVER dispatched."""
    # Force Temporal None so that — were the gate NOT to fire — the request would
    # otherwise reach the dev fallback (200). A 409 therefore proves the gate fired
    # BEFORE any dispatch path.
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client, {
        "id": "needs-cqt-wf", "name": "Needs CQT",
        "steps": [
            {"id": "fetch_cqt", "type": "fetch", "activity": "fetch_cqt_sources",
             "capability": "fetch.cqt",
             "inputs": {"cqt_session_key": "${cqt_session_key || session_key}"}},
        ],
    })

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "SESSION_REQUIRED"


def test_generic_workflow_no_sessions_still_dispatchable(app_mod, monkeypatch):
    """Regression / no over-gating: a generic node-graph (no fetch capability, no
    session field) declares no required sessions → the gate does NOT fire and the
    run dispatches (dev fallback → 200)."""
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client, {
        "id": "generic-wf", "name": "Generic",
        "steps": [
            # A non-fetch capability (valid ``domain.action`` form) + no session
            # field → derive_required_sessions == [] → gate does NOT fire.
            {"id": "s1", "type": "noop", "activity": "noop",
             "capability": "report.generate", "inputs": {}},
        ],
    })

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_id"]


def _guarded_fetch_workflow(client: TestClient) -> str:
    """A fetch.cqt step guarded by ``live_mode == true`` — mirrors the shipped
    tax-reconciliation templates' upload/live duality."""
    return _create_workflow(client, {
        "id": "guarded-cqt-wf", "name": "Guarded CQT",
        "steps": [
            {"id": "fetch_cqt", "type": "fetch", "activity": "fetch_cqt_sources",
             "capability": "fetch.cqt", "guard": "live_mode == true",
             "inputs": {"cqt_session_key": "${cqt_session_key || session_key}"}},
        ],
    })


def test_guarded_fetch_upload_mode_false_dispatchable(app_mod, monkeypatch):
    """P0 regression lock: a ``guard: live_mode == true`` fetch step submitted in
    upload (file) mode (``live_mode: false``) auto-skips at runtime, reads NO
    portal session, and so MUST dispatch (200) — not 409. This is the DEFAULT and
    primary documented path for tax-reconciliation."""
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _guarded_fetch_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id,
                                       "inputs": {"live_mode": False}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_id"]


def test_guarded_fetch_no_live_mode_key_dispatchable(app_mod, monkeypatch):
    """P0 regression lock (variant): the same guarded fetch step with NO
    ``live_mode`` key at all (guard ``live_mode == true`` is falsy) auto-skips →
    dispatchable (200)."""
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _guarded_fetch_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_id"]


def test_guarded_fetch_live_mode_true_no_session_returns_409(app_mod, monkeypatch):
    """Counterpart: the SAME guarded fetch step in LIVE mode (``live_mode: true``)
    with no bound session still gates → 409 SESSION_REQUIRED. Proves the
    guard-aware gate only suppresses the auto-skip (upload) case, not real
    live-fetch session needs."""
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _guarded_fetch_workflow(client)

    resp = client.post("/runs", json={"workflow_id": wf_id,
                                       "inputs": {"live_mode": True}})
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "SESSION_REQUIRED"


def test_owner_credential_not_ready_refuses_the_manual_run_before_any_row(app_mod, monkeypatch):
    """Senior review 2026-10-25 (factory R-13): ``POST /runs`` is a run door like chat /
    schedule / ticket / handoff — the owner-credential readiness gate refuses with 409
    BEFORE the run row (it was the one door without it)."""
    from services.runtime.tools import mcp_credential_gate as gate

    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
    _force_temporal_client_none(monkeypatch, app_mod)
    client = _client_for(app_mod, "finance.lead")
    wf_id = _create_workflow(client, {
        "id": "owner-cred-wf", "name": "Owner credential",
        "steps": [{"id": "s1", "type": "noop", "activity": "noop", "inputs": {}}]})
    seen: list[str] = []

    def _not_ready(target, *, tenant_id, workflow_id, definition=None, **_):
        seen.append(workflow_id)
        raise gate.CredentialNotReady([{"usage_id": "s1", "server_key": "tracker",
                                        "skill_id": "x", "reason": "missing",
                                        "message": "Kỹ năng 'x' chưa có kết nối Tracker."}])

    monkeypatch.setattr(gate, "assert_run_ready", _not_ready)
    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}})
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "RESOURCE_CONFLICT" and seen == [wf_id]
    with app_mod._store._conn() as c:
        rows = app_mod._store._fetchone(
            c, "SELECT count(*) AS n FROM runs WHERE workflow_id = %s", (wf_id,))
    assert int(rows["n"]) == 0
