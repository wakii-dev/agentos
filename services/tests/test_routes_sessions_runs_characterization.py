"""Characterization tests for the ``/sessions/*`` and ``/runs/*`` route owners.

MR394 package 2A.1 locks the CURRENT contract of ``routes_sessions.py`` and
``routes_runs.py`` before/while they are split into bounded modules
(``routes_sessions_probe`` · ``routes_sessions_bindings`` · ``routes_sessions_ws`` ·
``_sessions_helpers`` · ``_run_start_service`` · ``_run_dispatch_service`` ·
``_run_lifecycle_service``). Nothing here encodes a DESIRED future behaviour — every
assertion describes what the endpoints already did at commit
``d3a26c4``, so a behaviour-changing refactor fails loudly.

Three groups:
  1. Route inventory — path, HTTP method and auth dependency per owner route,
     registered WITHOUT the ``/api`` prefix (the ingress strips it).
  2. Stable import surface — the historical module symbols other modules and tests
     import, plus the shared vault/store accessor identity across the split.
  3. Behaviour — pre-dispatch check ORDER and response envelopes, exercised through
     the real app against real PostgreSQL (never SQLite/mocks).

The Stage-13 typed ProbeOutcome / session-refusal contract IS now asserted here (package
2B operation 3 migrated both owners): the probe envelope is ``{ok, data:ProbeOutcome}``
with no ``alive``, and the run-start refusal is a 409 ``application/problem+json`` with
top-level ``session_outcomes[]``. Operation 4 additionally froze the revoke envelope as
``{ok:true,data:{status,session_key,remediation_id}}``; the durable descriptor itself is
covered by ``test_session_remediation_revoke_pg.py`` / ``test_session_remediation_routes_pg.py``.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

# ── Group 1: route inventory ─────────────────────────────────────────────────

# (path, method, auth dependency) — the frozen contract of the two owners.
# ``dep(<permission>)`` is the ``require_permission("<permission>")`` closure;
# ``current_principal`` is the authenticated-any-role gate.
OWNER_ROUTES: tuple[tuple[str, str, str], ...] = (
    # routes_sessions (owner) ────────────────────────────────────────────────
    ("/sessions/start", "POST", "dep(sessions.manage)"),
    ("/sessions/{session_id}/capture", "POST", "dep(sessions.manage)"),
    ("/sessions", "GET", "dep(sessions.manage)"),
    ("/sessions/{session_id}", "GET", "dep(sessions.manage)"),
    ("/sessions/{session_id}/revoke", "POST", "dep(sessions.manage)"),
    # routes_sessions_probe ─────────────────────────────────────────────────
    ("/sessions/{session_id}/probe", "POST", "dep(sessions.manage)"),
    # routes_sessions_bindings ─────────────────────────────────────────────
    ("/sessions/{session_id}/transfer-ownership", "POST", "dep(sessions.admin)"),
    ("/sessions/{session_id}/service-authorize", "POST", "dep(sessions.service_authorize)"),
    ("/sessions/{session_id}/service-authorize", "DELETE", "dep(sessions.service_authorize)"),
    ("/sessions/{session_id}/bind-worker", "POST", "dep(sessions.manage)"),
    ("/sessions/{session_id}", "PATCH", "dep(sessions.manage)"),
    ("/sessions/{session_id}/inherit-from", "POST", "dep(sessions.manage)"),
    # routes_runs (owner) ──────────────────────────────────────────────────
    ("/runs", "POST", "dep(runs.trigger)"),
    ("/runs", "GET", "current_principal"),
    ("/runs/{run_id}", "GET", "current_principal"),
    ("/runs/{run_id}/cancel", "POST", "dep(runs.manage)"),
    ("/runs/{run_id}/skills/{skill_id}/rerun", "POST", "dep(runs.manage)"),
)

# Run-scoped MUTATIONS additionally declare the fail-closed tenant gate.
RUN_TENANT_GATED: tuple[tuple[str, str], ...] = (
    ("/runs/{run_id}/cancel", "POST"),
    ("/runs/{run_id}/skills/{skill_id}/rerun", "POST"),
)

# The WS capture route authenticates IN-BAND (``_ws_authenticate`` + the dual-read
# authorize) rather than via a FastAPI dependency, so it has no Depends gate.
WS_ROUTE = "/sessions/{session_id}/browser"


def _dep_labels(route) -> set[str]:
    labels = set()
    for dep in getattr(getattr(route, "dependant", None), "dependencies", []) or []:
        call = getattr(dep, "call", None)
        name = getattr(call, "__name__", None) or repr(call)
        perms = [
            cell.cell_contents
            for cell in (getattr(call, "__closure__", None) or ())
            if isinstance(cell.cell_contents, str)
        ]
        labels.add(f"{name}({','.join(perms)})" if perms else name)
    return labels


def _app_routes():
    import services.api.app as app_mod

    return list(app_mod.app.routes)


def _find(path: str, method: str):
    for route in _app_routes():
        if getattr(route, "path", None) != path:
            continue
        if method == "WEBSOCKET":
            if not getattr(route, "methods", None):
                return route
            continue
        if method in (getattr(route, "methods", None) or set()):
            return route
    return None


@pytest.mark.parametrize("path,method,dependency", OWNER_ROUTES)
def test_owner_route_path_method_and_auth_dependency(path, method, dependency):
    """Every owner route keeps its exact path, method and auth dependency."""
    route = _find(path, method)
    assert route is not None, f"{method} {path} is no longer registered"
    assert dependency in _dep_labels(route), (
        f"{method} {path} auth gate changed: expected {dependency}, "
        f"got {sorted(_dep_labels(route))}"
    )


@pytest.mark.parametrize("path,method", RUN_TENANT_GATED)
def test_run_mutations_keep_fail_closed_tenant_gate(path, method):
    route = _find(path, method)
    assert route is not None, f"{method} {path} is no longer registered"
    assert "require_run_access" in _dep_labels(route), (
        f"{method} {path} lost the fail-closed run tenant gate"
    )


def test_owner_routes_are_registered_without_api_prefix():
    """Ingress strips ``/api(/|$)`` — a route registered WITH the prefix is
    unreachable through it (steering: rules.md §5.6)."""
    paths = {p for p, _m, _d in OWNER_ROUTES} | {WS_ROUTE}
    for path in paths:
        assert not path.startswith("/api"), path
        assert _find_any(path), f"{path} is no longer registered"


def _find_any(path: str) -> bool:
    return any(getattr(r, "path", None) == path for r in _app_routes())


def test_browser_ws_route_registered_and_has_no_depends_gate():
    """WS capture authenticates in-band (TD-0148: ``resolve_ws_principal`` prefers a
    short-lived scoped ``?ticket=``, else the legacy ``?token=`` JWT via
    ``_ws_authenticate`` → authorize), so it deliberately carries no FastAPI dependency.
    Locked so a refactor cannot silently drop the in-band gate and leave the socket
    unauthenticated."""
    route = _find(WS_ROUTE, "WEBSOCKET")
    assert route is not None, "browser WS route is no longer registered"
    assert _dep_labels(route) == set()
    import services.api.routes_sessions_ws as ws_mod
    import services.api.routes_sessions as sessions_mod

    src = __import__("inspect").getsource(ws_mod.browser_ws)
    # TD-0148: in-band auth via the ONE ticket/JWT resolver, session-scoped, with the
    # legacy JWT path wired as the fallback authenticator (additive, non-breaking).
    assert "resolve_ws_principal(" in src
    assert "jwt_authenticate=_ws_authenticate" in src
    assert 'scope=f"sess:{session_id}"' in src
    assert 'authorize(principal, "sessions.manage")' in src
    # the JWT fallback resolves through the OWNER module namespace (DEV_AUTH lives there)
    assert ws_mod._ws_authenticate is sessions_mod._ws_authenticate


# ── Group 2: stable import surface ──────────────────────────────────────────

def test_routes_sessions_public_symbols_stay_importable():
    import services.api.routes_sessions as rs

    for name in (
        "router", "_get_store", "_get_vault", "_vault_tenant", "_ws_authenticate",
        "_session_ttl_seconds", "_jwt_ttl_seconds", "_bound_workflows",
        "_default_session_name", "session_start", "session_capture", "list_sessions",
        "get_session", "revoke_session",
    ):
        assert hasattr(rs, name), f"routes_sessions lost {name}"
    assert rs._jwt_ttl_seconds is rs._session_ttl_seconds


def test_routes_runs_public_symbols_stay_importable():
    import services.api.routes_runs as rr

    for name in (
        "router", "_get_store", "_get_executor", "_get_temporal_client",
        "_s3_client", "_s3_presign_client", "require_run_access",
        "_bind_run_sessions", "start_run", "list_runs", "get_run", "cancel_run",
        "rerun_run_skill", "RunRequest", "RerunWorkerBody",
    ):
        assert hasattr(rr, name), f"routes_runs lost {name}"


def test_split_session_modules_share_one_vault_singleton():
    """A second vault instance would break session visibility across endpoints (and
    the ``routes_sessions._vault_instance = None`` test reset)."""
    import services.api.routes_sessions as rs
    import services.api.routes_sessions_bindings as rb
    import services.api.routes_sessions_probe as rp
    import services.api.routes_sessions_ws as rw
    import services.api.routes_portal_catalog as rpc

    assert rb._get_vault is rs._get_vault
    assert rp._get_vault is rs._get_vault
    assert rw._get_vault is rs._get_vault
    assert rpc._get_vault is rs._get_vault


def test_run_services_do_not_shadow_store_accessor():
    """The run services must receive ``store`` from the endpoint (which resolves
    ``routes_runs._get_store`` at request time, the monkeypatch seam) — they must not
    define their own accessor."""
    import services.api._run_start_service as start_service
    import services.api._run_lifecycle_service as lifecycle_service
    import services.api._run_dispatch_service as dispatch_service

    for mod in (start_service, lifecycle_service, dispatch_service):
        assert not hasattr(mod, "_get_store"), mod.__name__
        assert not hasattr(mod, "_get_temporal_client"), mod.__name__


def test_manual_start_run_keeps_durable_dispatch_inline():
    """``start_run`` itself owns the durable dispatch (3-arg RunWorkflow arity) —
    pinned separately in test_scheduled_run_dispatch.py; asserted here too so the
    split cannot move dispatch behind an indirection that loses the arity pin."""
    import inspect

    from services.api import routes_runs

    src = inspect.getsource(routes_runs.start_run)
    assert 'args=[run_id, req.workflow_id, workflow_inputs]' in src


# ── Group 3: behaviour (real app, real PostgreSQL) ──────────────────────────

def _runnable_definition(wf_id: str) -> dict:
    return {
        "id": wf_id, "name": "Runnable workflow", "version": "1.0.0",
        "steps": [{"id": "a", "type": "noop", "title": "A"}],
    }


def _stepless_definition(wf_id: str) -> dict:
    return {
        "id": wf_id, "name": "Bare graph",
        "nodes": [{"id": "a", "type": "fetch", "data": {"label": "A"}}],
        "edges": [],
    }


def _seed_workflow(store, wf_id: str, definition: dict, *, tenant_id: str) -> None:
    ts = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, published_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, definition.get("name", "WF"), "", "1.0.0", "", "finance.tax_lead", store._json(definition), "published", "finance.lead", ts, ts, ts, tenant_id),
        )


@pytest.fixture
def runs_client(pg_store):
    """App on a real cloned cluster-PG database; no Temporal → in-process dev path."""
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import importlib
        import services.api.app as app_mod

        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            yield client, pg_store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str = "finance.lead") -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_start_run_unknown_workflow_precedes_every_other_gate(runs_client):
    """WORKFLOW_NOT_FOUND wins over the steps gate AND the date-range gate."""
    client, _store = runs_client
    r = client.post(
        "/runs",
        json={"workflow_id": "wf_does_not_exist",
              "inputs": {"from_Date": "30/06/2026", "to_Date": "01/06/2026"}},
        headers=_auth(client),
    )
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "WORKFLOW_NOT_FOUND"


def test_start_run_cross_tenant_workflow_is_not_found(runs_client):
    """The workflow lookup is tenant-scoped — another tenant's workflow reads as
    absent (no cross-tenant run start)."""
    client, store = runs_client
    wf_id = "wf_char_other_tenant"
    _seed_workflow(store, wf_id, _runnable_definition(wf_id), tenant_id="long_chau")
    r = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}},
                    headers=_auth(client))  # finance.lead → fptshop
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "WORKFLOW_NOT_FOUND"


def test_start_run_steps_gate_precedes_date_range_gate(runs_client):
    """A stepless workflow submitted with an INVERTED date range answers
    RUN_NOT_RUNNABLE — the executable-steps gate runs BEFORE the date gate."""
    client, store = runs_client
    wf_id = "wf_char_stepless"
    _seed_workflow(store, wf_id, _stepless_definition(wf_id), tenant_id="fptshop")
    r = client.post(
        "/runs",
        json={"workflow_id": wf_id,
              "inputs": {"from_Date": "30/06/2026", "to_Date": "01/06/2026"}},
        headers=_auth(client),
    )
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "RUN_NOT_RUNNABLE"


def test_start_run_date_range_gate_precedes_session_gate(runs_client):
    """An inverted date range PLUS a missing session reference answers
    INVALID_DATE_RANGE — the date gate runs BEFORE the session liveness gate."""
    client, store = runs_client
    wf_id = "wf_char_dates_first"
    _seed_workflow(store, wf_id, _runnable_definition(wf_id), tenant_id="fptshop")
    r = client.post(
        "/runs",
        json={"workflow_id": wf_id,
              "inputs": {"cqt_session_key": "sess_missing_char",
                         "from_Date": "30/06/2026", "to_Date": "01/06/2026"}},
        headers=_auth(client),
    )
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "INVALID_DATE_RANGE"


def test_start_run_missing_session_is_refused_with_typed_session_outcomes(runs_client):
    """Control for the test above: with VALID dates the same missing session key reaches
    the liveness gate → 409.

    MR394 package 2B (operation 3) retyped this refusal. A session row that does not
    exist is ``unknown/UNPROBEABLE`` — nothing was ever proven dead — so the code is
    ``SESSION_NOT_READY`` (``SESSION_EXPIRED`` is reserved for a positively dead row) and
    the body carries the required top-level ``session_outcomes[]`` instead of the lossy
    ``dead_sessions`` list."""
    client, store = runs_client
    wf_id = "wf_char_session_gate"
    _seed_workflow(store, wf_id, _runnable_definition(wf_id), tenant_id="fptshop")
    r = client.post(
        "/runs",
        json={"workflow_id": wf_id,
              "inputs": {"cqt_session_key": "sess_missing_char",
                         "from_Date": "01/06/2026", "to_Date": "30/06/2026"}},
        headers=_auth(client),
    )
    assert r.status_code == 409, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "SESSION_NOT_READY"
    assert "dead_sessions" not in body
    rows = body["session_outcomes"]
    entry = next(d for d in rows if d["session_key"] == "sess_missing_char")
    assert set(entry) == {"session_key", "status", "reason", "checked_at",
                          "target_source", "evidence_kind", "remediation_id",
                          "recommended_action"}
    assert (entry["status"], entry["reason"]) == ("unknown", "UNPROBEABLE")
    assert entry["recommended_action"] == "configure"
    assert entry["remediation_id"] is None


def test_list_runs_envelope_is_items_page_page_size_total(runs_client):
    client, _store = runs_client
    r = client.get("/runs", headers=_auth(client))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"items", "page", "page_size", "total"}
    assert body["page"] == 1 and body["page_size"] == 20


def test_get_run_unknown_is_run_not_found(runs_client):
    client, _store = runs_client
    r = client.get("/runs/run_char_missing", headers=_auth(client))
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "RUN_NOT_FOUND"


def _seed_run(store, *, tenant: str, status: str) -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_char_runs", "n", "published"))
    run_id = store.create_run("wf_char_runs", "1", {"chain": tenant},
                              workspace="/tmp/ws", initiator="finance.lead")
    store.set_run_status(run_id, status)
    return run_id


def test_cancel_non_cancellable_run_conflicts_and_does_not_write_status(runs_client):
    """CANCEL_INVALID_STATE (409) for a finished run, and the run status is left
    untouched (the state gate precedes every mutation)."""
    client, store = runs_client
    run_id = _seed_run(store, tenant="fptshop", status="succeeded")
    r = client.post(f"/runs/{run_id}/cancel", headers=_auth(client))
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "CANCEL_INVALID_STATE"
    assert store.get_run(run_id)["status"] == "succeeded"


def test_cancel_unknown_run_is_404_not_a_durability_error(runs_client):
    """Run resolution precedes the Temporal durability gate: an unknown run answers
    404, never 503 — even with AGENTOS_REQUIRE_TEMPORAL set."""
    client, _store = runs_client
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_REQUIRE_TEMPORAL", "true")
        r = client.post("/runs/run_char_missing/cancel", headers=_auth(client))
    assert r.status_code == 404, r.text


def test_cancel_running_run_marks_cancelled_and_audits(runs_client):
    """Dev path (no Temporal): status flips to cancelled, ``run.cancelled`` audited,
    envelope ``{status, run_id}``."""
    client, store = runs_client
    run_id = _seed_run(store, tenant="fptshop", status="running")
    r = client.post(f"/runs/{run_id}/cancel", headers=_auth(client))
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "cancelled", "run_id": run_id}
    assert store.get_run(run_id)["status"] == "cancelled"
    events = [e["event_type"] for e in store.list_audit_for_run(run_id)]
    assert "run.cancelled" in events


def test_cancel_run_parked_awaiting_login_is_allowed(runs_client):
    """A shift parked waiting for its runner's login must be abandonable.

    ``awaiting_login`` (v3-teach-byot O-5) is NON-TERMINAL on purpose, but the cancel
    gate listed only ``running``/``awaiting_approval``, so a parked shift answered 409
    ``CANCEL_INVALID_STATE`` and its only exits were "log in" or wait out the 2h
    ``LOGIN_WAIT_TIMEOUT`` (found by the O-5 E2E). RED when ``awaiting_login`` is
    dropped from ``_run_lifecycle_service.assert_run_cancellable``.
    """
    client, store = runs_client
    run_id = _seed_run(store, tenant="fptshop", status="awaiting_login")
    r = client.post(f"/runs/{run_id}/cancel", headers=_auth(client))
    assert r.status_code == 200, r.text
    assert store.get_run(run_id)["status"] == "cancelled"


# ── Group 3b: session behaviour (real app + in-memory vault, real PG store) ──

@pytest.fixture
def sessions_client(pg_store):
    """Same wiring as test_sessions_api_tenant.py: real PG store + TestSessionVault."""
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
        import services.api.routes_sessions as rs

        importlib.reload(app_mod)
        app_mod._store = pg_store
        rs._vault_instance = None
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            yield client, _auth(client)
        finally:
            rs._vault_instance = None
            importlib.reload(app_mod)


def _start_session(client, headers, source_system: str = "cqt_portal") -> str:
    r = client.post("/sessions/start", json={"source_system": source_system}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


def _capture_session(client, headers, session_id: str) -> None:
    r = client.post(
        f"/sessions/{session_id}/capture",
        json={"cookies": []},
        headers=headers,
    )
    assert r.status_code == 200, r.text


def test_session_start_envelope(sessions_client):
    client, headers = sessions_client
    r = client.post("/sessions/start",
                    json={"source_system": "cqt_portal", "entity": "HNI"},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"session_id", "name", "entity", "target_url", "browser_ws_url"}
    assert body["entity"] == "HNI"
    # target_url falls back to source_system when none was supplied
    assert body["target_url"] == "cqt_portal"
    assert f"/api/sessions/{body['session_id']}/browser" in body["browser_ws_url"]


def test_capture_unknown_session_is_404(sessions_client):
    client, headers = sessions_client
    r = client.post("/sessions/sess_nope_char/capture", json={"cookies": []}, headers=headers)
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "SESSION_NOT_FOUND"


def test_capture_on_revoked_session_conflicts(sessions_client):
    """404 → revoked-conflict ordering: a revoked session answers 409
    RESOURCE_CONFLICT and stays revoked (no capture write)."""
    client, headers = sessions_client
    sid = _start_session(client, headers)
    assert client.post(f"/sessions/{sid}/revoke", headers=headers).status_code == 200
    r = client.post(f"/sessions/{sid}/capture", json={"cookies": []}, headers=headers)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "RESOURCE_CONFLICT"


def test_capture_then_get_reports_captured_status(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    r = client.post(f"/sessions/{sid}/capture", json={"cookies": [{"name": "a", "value": "b"}]},
                    headers=headers)
    assert r.status_code == 200, r.text
    # ``resumed_runs`` is part of the envelope since v3-teach-byot O-5 (handoff
    # v3-teach-byot-byot-done.md §3, routes_sessions_resume.py): signing in is
    # ALSO the act that un-parks the caller's own shifts waiting on this portal,
    # and the list says which ones so the UI can say "2 việc chạy tiếp". Empty
    # here because nothing was parked. Kept as exact-shape equality on purpose —
    # this is a characterization test, so a field appearing or disappearing must
    # be a deliberate edit, not a silent drift.
    assert r.json() == {"status": "captured", "session_id": sid, "resumed_runs": []}
    got = client.get(f"/sessions/{sid}", headers=headers)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["key"] == sid
    assert body["status"] == "captured"
    for field in ("ttl_remaining", "bound_workers", "bound_workflows", "bound_workflow_count"):
        assert field in body, field


def test_capture_resumes_the_login_waits_of_the_caller_not_the_row_owner(
        sessions_client, monkeypatch):
    """The post-login resume is keyed on the AUTHENTICATED caller (BYOT O-5).

    Caller and row owner can differ because ``POST /sessions/{id}/capture`` is
    owner-OR-**admin** (spec v3-stage3-unblock O-4 — before that slice the route had no
    ownership gate at all and ANY tenant peer could capture onto a row they did not own).
    If the resume hook keyed on the ROW's ``actor``, an admin's capture would clear the
    OWNER's "please log in" waits and restart the owner's parked shifts — which would then
    read a session carrying somebody else's cookies, i.e. exactly the cross-person
    credential use O-5 exists to prevent.

    RED when ``session_capture`` passes ``meta.get("actor") or p.username`` again:
    the spy then records the re-owned row's actor instead of the caller.
    """
    import services.api.routes_sessions_resume as resume_mod

    client, _headers = sessions_client
    # admin.platform (platform.admin, tenant long_chau) — the one principal that may
    # capture a row it does not own, so the caller-vs-owner distinction stays testable.
    admin_headers = _auth(client, "admin.platform")
    sid = _start_session(client, admin_headers)

    # Re-own the row so the caller (admin.platform) is NOT its actor.
    from services.api.routes_sessions import _get_vault, _vault_tenant
    vault = _get_vault()
    meta = vault._read_meta(sid)
    vault.put(sid, b"{}", actor="other.person",
              source_system=meta.get("source_system"),
              tenant_id=meta.get("tenant_id"))
    assert vault._read_meta(sid).get("actor") == "other.person"

    seen: list[str] = []

    async def _spy(store, *, tenant_id, actor, source_system, session_key):
        seen.append(actor)
        return []

    monkeypatch.setattr(resume_mod, "resume_shifts_awaiting_login", _spy)
    r = client.post(f"/sessions/{sid}/capture", json={"cookies": []}, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert seen == ["admin.platform"], (
        "the resume hook must be scoped to the authenticated caller, not to "
        f"sessions.actor (got {seen!r})")
    assert _vault_tenant is not None  # imported symbol is real (guards a silent rename)


def test_list_sessions_row_envelope_fields(sessions_client):
    client, headers = sessions_client
    _start_session(client, headers)
    r = client.get("/sessions", headers=headers)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert isinstance(rows, list) and rows
    row = rows[0]
    for field in ("ttl_remaining", "expires_in_days", "expiry_unknown", "status",
                  "bound_workers", "bound_workflows", "bound_workflow_count"):
        assert field in row, field


def test_list_sessions_hides_revoked_unless_requested(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    assert client.post(f"/sessions/{sid}/revoke", headers=headers).status_code == 200
    visible = {s.get("key") or s.get("session_id") for s in client.get(
        "/sessions", headers=headers).json()}
    assert sid not in visible
    with_revoked = {s.get("key") or s.get("session_id") for s in client.get(
        "/sessions?include_revoked=true", headers=headers).json()}
    assert sid in with_revoked


def test_revoke_envelope_carries_a_remediation_id(sessions_client):
    """MR394 package 2B operation 4 replaced the legacy body
    (``{status, session_id, unbound_workers}``) with the frozen
    ``{ok:true,data:{status,session_key,remediation_id}}``. ``remediation_id`` is ``null``
    here because the in-memory vault double holds the binding, so PostgreSQL has no
    canonical owner row to snapshot — a proven zero-owner revoke. The unbind itself still
    happens (asserted below), and the durable snapshot path is covered against real
    PostgreSQL owners in ``test_session_remediation_revoke_pg.py``."""
    client, headers = sessions_client
    sid = _start_session(client, headers)
    assert client.post(f"/sessions/{sid}/bind-worker", json={"worker_id": "an_truy"},
                       headers=headers).status_code == 200
    r = client.post(f"/sessions/{sid}/revoke", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "ok": True,
        "data": {"status": "revoked", "session_key": sid, "remediation_id": None},
    }
    assert client.get(f"/sessions/{sid}", headers=headers).json()["bound_workers"] == []


def test_bind_worker_envelope_and_visibility(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    r = client.post(f"/sessions/{sid}/bind-worker", json={"worker_id": "an_truy"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "bound", "session_id": sid, "worker_id": "an_truy"}
    assert "an_truy" in client.get(f"/sessions/{sid}", headers=headers).json()["bound_workers"]


def test_bind_worker_blank_id_is_validation_error(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    r = client.post(f"/sessions/{sid}/bind-worker", json={"worker_id": "   "}, headers=headers)
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_probe_revoked_session_answers_from_metadata(sessions_client):
    """A revoked session is dead by definition — the probe short-circuits BEFORE the
    rate limiter and before launching a browser.

    MR394 package 2B (operation 3) replaced the boolean payload with the typed
    ``ProbeOutcome``: the ``{ok,data}`` wrapper is preserved, ``data`` now carries the six
    required fields and there is no ``alive`` on either side of the boundary."""
    client, headers = sessions_client
    sid = _start_session(client, headers)
    assert client.post(f"/sessions/{sid}/revoke", headers=headers).status_code == 200
    r = client.post(f"/sessions/{sid}/probe", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert set(body["data"]) == {"session_key", "status", "reason", "checked_at",
                                 "target_source", "evidence_kind"}
    assert "alive" not in r.text
    assert body["data"]["status"] == "dead"
    assert body["data"]["reason"] == "REVOKED"
    assert body["data"]["evidence_kind"] == "metadata"


def test_probe_unknown_session_is_404(sessions_client):
    client, headers = sessions_client
    r = client.post("/sessions/sess_nope_char/probe", headers=headers)
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "SESSION_NOT_FOUND"


def test_inherit_from_requires_old_session_id(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    r = client.post(f"/sessions/{sid}/inherit-from", json={"old_session_id": "  "},
                    headers=headers)
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_inherit_from_rejects_same_session(sessions_client):
    client, headers = sessions_client
    sid = _start_session(client, headers)
    r = client.post(f"/sessions/{sid}/inherit-from", json={"old_session_id": sid},
                    headers=headers)
    assert r.status_code == 422, r.text
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_inherit_from_rejects_portal_mismatch(sessions_client):
    """Never inherit bindings across portals — SOURCE_SYSTEM_MISMATCH (409)."""
    client, headers = sessions_client
    new_sid = _start_session(client, headers, source_system="cqt_portal")
    old_sid = _start_session(client, headers, source_system="bi_report")
    _capture_session(client, headers, new_sid)
    r = client.post(f"/sessions/{new_sid}/inherit-from", json={"old_session_id": old_sid},
                    headers=headers)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "SOURCE_SYSTEM_MISMATCH"


def test_inherit_from_same_portal_returns_inherited_counts(sessions_client):
    client, headers = sessions_client
    new_sid = _start_session(client, headers, source_system="cqt_portal")
    old_sid = _start_session(client, headers, source_system="cqt_portal")
    _capture_session(client, headers, new_sid)
    r = client.post(f"/sessions/{new_sid}/inherit-from", json={"old_session_id": old_sid},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "inherited"
    assert body["session_id"] == new_sid and body["old_session_id"] == old_sid
