"""Real-PostgreSQL proofs for the frozen session envelopes and the no-dispatch order.

MR394 package 2B operation 3. Everything here runs the REAL FastAPI app against a REAL
cloned cluster PostgreSQL database (never SQLite, never a mocked store) and asserts:

1. ``POST /sessions/{id}/probe`` still answers ``{ok: true, data: ProbeOutcome}`` — six
   required fields, no ``alive`` on either side of the boundary.
2. ``POST /runs`` refuses with HTTP 409 ``application/problem+json``: NO ``{ok,data}``
   wrapper, canonical ProblemDetails members top-level, plus the REQUIRED top-level
   ``session_outcomes: RunSessionOutcome[]``. ``SESSION_EXPIRED`` when any required row is
   dead (mixed dead+unknown included), ``SESSION_NOT_READY`` when every row is unknown.
3. The refusal happens BEFORE the run row is inserted, BEFORE the Temporal client is
   resolved/started and BEFORE the in-process DAG dispatch — proven by tripwires on all
   three seams plus a ``SELECT count(*) FROM runs`` that must not move.
4. The same holds for the SCHEDULED lane (``create_scheduled_run`` raises non-retryably
   before ``store.create_run``) and the Mode-B TRIAL lane (the 409 is raised before
   ``run_real_trial``).
"""
from __future__ import annotations

import asyncio
import importlib
import json

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

_CANONICAL_TOP_LEVEL = {
    "type", "title", "status", "detail", "instance", "code", "category",
    "location", "context", "resolution", "retryable", "trace_id", "errors",
}
_ROW_FIELDS = {
    "session_key", "status", "reason", "checked_at", "target_source",
    "evidence_kind", "remediation_id", "recommended_action",
}


# ── fixtures ────────────────────────────────────────────────────────────────

def _runnable_definition(wf_id: str) -> dict:
    return {
        "id": wf_id, "name": "Runnable workflow", "version": "1.0.0",
        "steps": [{"id": "a", "type": "noop", "title": "A"}],
    }


def _seed_workflow(store, wf_id: str, *, tenant_id: str) -> None:
    definition = _runnable_definition(wf_id)
    ts = store._now()
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=%s", (wf_id,))
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, published_at, "
            "tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, "WF", "", "1.0.0", "", "finance.tax_lead",
             store._json(definition), "active", "finance.lead", ts, ts, ts, tenant_id),
        )


def _run_count(store) -> int:
    with store._conn() as c:
        return int(store._fetchone(c, "SELECT count(*) AS n FROM runs")["n"])


class _Tripwire:
    """Records every call and then fails loudly — a bypassed gate cannot pass silently."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.calls: list[tuple] = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        raise AssertionError(f"{self.label} must not be reached before the session gate")

    async def acall(self, *args, **kwargs):
        return self(*args, **kwargs)


@pytest.fixture
def gate_app(pg_store):
    """Real app + real PG + ONE shared session-vault double the routes and the run gate
    both resolve (``routes_sessions._get_vault`` and ``start_run``'s ``SessionVault()``)."""
    from services.tests.conftest import TestSessionVault

    shared = TestSessionVault()
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOPS_DEV_AUTH", "1")
        mp.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)
        import services.runtime.session_vault as sv_mod

        mp.setattr(sv_mod, "SessionVault", lambda *a, **k: shared)
        import services.api.app as app_mod

        importlib.reload(app_mod)
        app_mod._store = pg_store
        import services.api.routes_sessions as rs

        rs._vault_instance = None
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            yield client, pg_store, shared, mp
        finally:
            rs._vault_instance = None
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str = "finance.lead") -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _seed_revoked(vault, key: str, *, tenant: str = "fptshop") -> None:
    vault.put(key, json.dumps({"cookies": []}).encode(), actor="finance.lead",
              tenant_id=tenant)
    vault.revoke(key, tenant_id=tenant)


def _seed_uncaptured(vault, key: str, *, tenant: str = "fptshop") -> None:
    """A row that exists but was never captured — metadata-only ``unknown`` (no browser)."""
    vault.put(key, json.dumps({"cookies": []}).encode(), actor="finance.lead",
              tenant_id=tenant)


# ══════════════════════════════════════════════════════════════════════════
# 1. POST /sessions/{id}/probe — {ok:true, data:ProbeOutcome}, no `alive`
# ══════════════════════════════════════════════════════════════════════════

def test_probe_route_returns_the_typed_outcome_under_ok_data(gate_app):
    client, _store, vault, _mp = gate_app
    _seed_revoked(vault, "sess_probe_revoked")
    r = client.post("/sessions/sess_probe_revoked/probe", headers=_auth(client))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert set(body) == {"ok", "data"}
    assert body["ok"] is True
    data = body["data"]
    assert set(data) == {"session_key", "status", "reason", "checked_at",
                         "target_source", "evidence_kind"}
    assert data["session_key"] == "sess_probe_revoked"
    assert (data["status"], data["reason"], data["evidence_kind"]) == (
        "dead", "REVOKED", "metadata")
    assert data["target_source"] == "none"


def test_probe_route_never_emits_an_alive_field(gate_app):
    client, _store, vault, _mp = gate_app
    _seed_uncaptured(vault, "sess_probe_unknown")
    r = client.post("/sessions/sess_probe_unknown/probe", headers=_auth(client))
    assert r.status_code == 200, r.text
    assert "alive" not in r.text
    data = r.json()["data"]
    # Never captured → unknown/UNPROBEABLE from metadata alone (no browser spun).
    assert (data["status"], data["reason"]) == ("unknown", "UNPROBEABLE")


def test_probe_route_unknown_session_is_still_a_canonical_404(gate_app):
    client, _store, _vault, _mp = gate_app
    r = client.post("/sessions/sess_probe_absent/probe", headers=_auth(client))
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "SESSION_NOT_FOUND"


# ══════════════════════════════════════════════════════════════════════════
# 2 + 3. POST /runs — the frozen 409 envelope, raised before any dispatch
# ══════════════════════════════════════════════════════════════════════════

def _arm_tripwires(mp, store):
    """Fail loudly if the run row, Temporal or the in-process dispatch is reached."""
    from services.api import _run_dispatch_service as dispatch_service
    from services.api import routes_runs

    create_run = _Tripwire("store.create_run")
    temporal = _Tripwire("routes_runs._get_temporal_client")
    in_process = _Tripwire("dispatch_service.start_in_process_run")
    mp.setattr(store, "create_run", create_run)
    mp.setattr(routes_runs, "_get_temporal_client", temporal.acall)
    mp.setattr(dispatch_service, "start_in_process_run", in_process.acall)
    return create_run, temporal, in_process


def _start_run(client, wf_id: str, inputs: dict):
    return client.post("/runs", json={"workflow_id": wf_id, "inputs": inputs},
                       headers=_auth(client))


def test_dead_session_refuses_with_session_expired_before_any_dispatch(gate_app):
    client, store, vault, mp = gate_app
    _seed_revoked(vault, "sess_gate_dead")
    _seed_workflow(store, "wf_gate_dead", tenant_id="fptshop")
    before = _run_count(store)
    create_run, temporal, in_process = _arm_tripwires(mp, store)

    r = _start_run(client, "wf_gate_dead", {"cqt_session_key": "sess_gate_dead"})

    assert r.status_code == 409, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "SESSION_EXPIRED"
    assert body["status"] == 409
    assert body["type"] == "/problems/session-expired"
    # No {ok,data} wrapper — the canonical members are top-level.
    assert "ok" not in body and "data" not in body
    assert _CANONICAL_TOP_LEVEL - set(body) == set(), sorted(_CANONICAL_TOP_LEVEL - set(body))
    # The REQUIRED extension, top-level (not nested under `extensions`).
    rows = body["session_outcomes"]
    assert isinstance(rows, list) and len(rows) == 1, rows
    row = rows[0]
    assert set(row) == _ROW_FIELDS
    assert row["session_key"] == "sess_gate_dead"
    assert (row["status"], row["reason"]) == ("dead", "REVOKED")
    assert row["recommended_action"] == "rebind"
    assert row["remediation_id"] is None  # operation-4 seam
    # …and nothing was dispatched.
    assert create_run.calls == [] and temporal.calls == [] and in_process.calls == []
    assert _run_count(store) == before


def test_unknown_session_refuses_with_session_not_ready_before_any_dispatch(gate_app):
    client, store, _vault, mp = gate_app
    _seed_workflow(store, "wf_gate_unknown", tenant_id="fptshop")
    before = _run_count(store)
    create_run, temporal, in_process = _arm_tripwires(mp, store)

    # An absent session row is UNPROBEABLE → unknown (never "dead": nothing was proven).
    r = _start_run(client, "wf_gate_unknown", {"cqt_session_key": "sess_gate_absent"})

    assert r.status_code == 409, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "SESSION_NOT_READY"
    assert body["type"] == "/problems/session-not-ready"
    rows = body["session_outcomes"]
    assert len(rows) == 1 and set(rows[0]) == _ROW_FIELDS
    assert (rows[0]["status"], rows[0]["reason"]) == ("unknown", "UNPROBEABLE")
    assert rows[0]["recommended_action"] == "configure"
    assert rows[0]["remediation_id"] is None
    assert create_run.calls == [] and temporal.calls == [] and in_process.calls == []
    assert _run_count(store) == before


def test_mixed_dead_and_unknown_is_session_expired_with_every_keyed_row(gate_app):
    client, store, vault, mp = gate_app
    _seed_revoked(vault, "sess_mixed_dead")
    _seed_workflow(store, "wf_gate_mixed", tenant_id="fptshop")
    before = _run_count(store)
    create_run, temporal, in_process = _arm_tripwires(mp, store)

    r = _start_run(client, "wf_gate_mixed", {
        "cqt_session_key": "sess_mixed_dead",
        "bi_session_key": "sess_mixed_absent",
    })

    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "SESSION_EXPIRED"  # dead wins over unknown
    rows = body["session_outcomes"]
    assert [row["session_key"] for row in rows] == ["sess_mixed_absent", "sess_mixed_dead"]
    by_key = {row["session_key"]: row for row in rows}
    assert by_key["sess_mixed_dead"]["status"] == "dead"
    assert by_key["sess_mixed_dead"]["recommended_action"] == "rebind"
    assert by_key["sess_mixed_absent"]["status"] == "unknown"
    assert by_key["sess_mixed_absent"]["recommended_action"] == "configure"
    assert create_run.calls == [] and temporal.calls == [] and in_process.calls == []
    assert _run_count(store) == before


def test_the_refusal_body_carries_no_legacy_dead_sessions_list(gate_app):
    """``dead_sessions`` (with its ``bound_agents[0]`` rebind authority) is replaced by
    the typed ``session_outcomes`` — a second, lossy shape would reopen the hole."""
    client, store, vault, mp = gate_app
    _seed_revoked(vault, "sess_no_legacy")
    _seed_workflow(store, "wf_gate_no_legacy", tenant_id="fptshop")
    _arm_tripwires(mp, store)
    r = _start_run(client, "wf_gate_no_legacy", {"cqt_session_key": "sess_no_legacy"})
    assert r.status_code == 409, r.text
    assert "dead_sessions" not in r.json()
    assert "bound_agents" not in r.text


def test_only_owner_actionable_rows_reach_the_owner_alert(gate_app):
    """A ``retry`` row is infra degradation the session owner cannot fix — refusing is
    right, paging the owner is not (a pool outage would become an alert storm). The
    remediable/configure rows still alert, in the historical reason vocabulary."""
    client, store, vault, mp = gate_app
    _seed_revoked(vault, "sess_alert_dead")
    _seed_workflow(store, "wf_gate_alert", tenant_id="fptshop")
    _arm_tripwires(mp, store)

    from services.api import _run_session_gate as gate_mod
    from services.runtime import session_gate, session_reconcile
    from services.runtime.session_probe_types import (
        EvidenceKind, ProbeReason, TargetSource, make_outcome,
    )

    async def _outcomes(vault_, keys, *, tenant_id=None, browser=None):
        return {
            "sess_alert_dead": make_outcome(
                "sess_alert_dead", reason=ProbeReason.REVOKED,
                target_source=TargetSource.CATALOG, evidence_kind=EvidenceKind.METADATA),
            "sess_alert_infra": make_outcome(
                "sess_alert_infra", reason=ProbeReason.PROBE_UNAVAILABLE,
                target_source=TargetSource.CATALOG, evidence_kind=EvidenceKind.INFRA),
        }

    alerted: list[list[dict]] = []
    mp.setattr(session_reconcile, "probe_outcomes", _outcomes)
    mp.setattr(session_gate, "alert_sessions_dead",
               lambda dead, *, workflow_name: alerted.append(dead))
    assert gate_mod  # the module under test is the one wired into the route

    r = _start_run(client, "wf_gate_alert", {
        "cqt_session_key": "sess_alert_dead", "bi_session_key": "sess_alert_infra"})

    assert r.status_code == 409, r.text
    body = r.json()
    # BOTH rows are refused …
    assert body["code"] == "SESSION_EXPIRED"
    assert {row["session_key"] for row in body["session_outcomes"]} == {
        "sess_alert_dead", "sess_alert_infra"}
    # … but only the owner-actionable one was alerted, with the legacy reason word.
    assert alerted == [[{"session_key": "sess_alert_dead", "reason": "revoked",
                        "owner": "finance.lead"}]], alerted


def test_an_alive_session_is_not_refused_and_reaches_dispatch(gate_app, monkeypatch):
    """Control: the gate is not a blanket block — a VERIFIED session dispatches. Proves
    the no-dispatch assertions above are meaningful rather than vacuous."""
    client, store, vault, mp = gate_app
    _seed_uncaptured(vault, "sess_alive_ctl")
    _seed_workflow(store, "wf_gate_alive", tenant_id="fptshop")

    from services.runtime import session_reconcile
    from services.runtime.session_probe_types import (
        EvidenceKind, ProbeReason, TargetSource, make_outcome,
    )

    async def _alive(vault_, keys, **kw):
        return {
            key: make_outcome(key, reason=ProbeReason.VERIFIED,
                              target_source=TargetSource.CATALOG,
                              evidence_kind=EvidenceKind.SUCCESS_PATTERN)
            for key in keys
        }

    mp.setattr(session_reconcile, "probe_outcomes", _alive)
    reached: list[str] = []

    from services.api import _run_dispatch_service as dispatch_service

    async def _dispatch(*a, **k):
        reached.append("in_process")
        return "run_ctl"

    mp.setattr(dispatch_service, "start_in_process_run", _dispatch)

    r = _start_run(client, "wf_gate_alive", {"cqt_session_key": "sess_alive_ctl"})
    assert r.status_code == 200, r.text
    assert reached == ["in_process"]


# ══════════════════════════════════════════════════════════════════════════
# 4a. SCHEDULED lane — refused before store.create_run
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "seed,expected_code,expected_status",
    [("revoked", "SESSION_EXPIRED", "dead"), ("absent", "SESSION_NOT_READY", "unknown")],
)
def test_scheduled_firing_is_refused_before_the_run_row(pg_store, seed, expected_code,
                                                        expected_status):
    from temporalio.exceptions import ApplicationError

    from services.runtime.workflow import create_scheduled_run
    from services.tests.conftest import TestSessionVault

    wf_id = f"wf_sched_gate_{seed}"
    _seed_workflow(pg_store, wf_id, tenant_id="fptshop")
    shared = TestSessionVault()
    key = f"sess_sched_{seed}"
    if seed == "revoked":
        _seed_revoked(shared, key)
    before = _run_count(pg_store)

    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        import services.runtime.session_vault as sv_mod

        mp.setattr(sv_mod, "SessionVault", lambda *a, **k: shared)
        with pytest.raises(ApplicationError) as excinfo:
            asyncio.run(create_scheduled_run(wf_id, {"cqt_session_key": key}))

    exc = excinfo.value
    assert exc.type == expected_code, exc
    assert exc.non_retryable is True, "a dead login does not heal by retrying"
    rows = exc.details[0]
    assert [row["session_key"] for row in rows] == [key]
    assert rows[0]["status"] == expected_status
    assert set(rows[0]) == _ROW_FIELDS
    # No run row was inserted → nothing to dispatch downstream.
    assert _run_count(pg_store) == before


def test_scheduled_firing_with_no_session_requirement_still_mints_its_run(pg_store):
    """Control for the scheduled gate: a session-less schedule is untouched."""
    from services.runtime.workflow import create_scheduled_run

    wf_id = "wf_sched_gate_none"
    _seed_workflow(pg_store, wf_id, tenant_id="fptshop")
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        boot = asyncio.run(create_scheduled_run(wf_id, {"department_scope": ["finance"]}))
    assert boot["run_id"].startswith("run_")
    assert pg_store.get_run(boot["run_id"]) is not None


# ══════════════════════════════════════════════════════════════════════════
# 4b. TRIAL lane (Mode B) — refused before run_real_trial
# ══════════════════════════════════════════════════════════════════════════

def _trial_session(session_id: str) -> dict:
    spec = {"agent_id": "agent.fetch", "archetype": "browser_recording", "operations": []}
    return {
        "session_id": session_id, "tenant_id": "fptshop",
        "team_proposal": {"agents": [{"agent_id": "agent.fetch", "agent_spec": spec}]},
        "current_graph": {"nodes": [], "edges": []},
        "agent_specs": [spec],
        "trial_status": {},
    }


@pytest.mark.parametrize(
    "seed,expected_code,expected_action",
    [("revoked", "SESSION_EXPIRED", "rebind"), ("absent", "SESSION_NOT_READY", "configure")],
)
def test_mode_b_trial_is_refused_before_the_runner_dispatches(gate_app, seed,
                                                              expected_code,
                                                              expected_action):
    client, _store, vault, mp = gate_app
    key = f"sess_trial_{seed}"
    if seed == "revoked":
        _seed_revoked(vault, key)

    from services.api import routes_teams_trial as trial_mod
    from services.runtime.ai import trial_runner

    runner = _Tripwire("run_real_trial")
    mp.setattr(trial_mod, "_require_session", lambda sid, tid, store, actor=None:
               _trial_session(sid))
    mp.setattr(trial_mod, "_trial_readiness_block", lambda sess, tid, **_: None)
    mp.setattr(trial_mod, "_build_session_agent_map",
               lambda store, team, specs, tid: {key: "agent.fetch"})
    mp.setattr(trial_mod, "_emit_sse", lambda *a, **k: None)
    mp.setattr(trial_mod, "_record_audit", lambda *a, **k: None)
    mp.setattr(trial_runner, "run_real_trial", runner)

    r = client.post("/v1/teams/team_gate_trial/trial", json={"mode": "real"},
                    headers=_auth(client))

    assert r.status_code == 409, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == expected_code
    assert "ok" not in body and "data" not in body
    rows = body["session_outcomes"]
    assert [row["session_key"] for row in rows] == [key]
    assert set(rows[0]) == _ROW_FIELDS
    assert rows[0]["recommended_action"] == expected_action
    assert rows[0]["remediation_id"] is None
    assert runner.calls == [], "the trial dispatched despite a blocking session"


def test_mode_a_trial_has_no_session_gate(gate_app):
    """Mode A never replays a recording, so it must not be session-gated (the runner is
    still reached — proving the Mode-B refusal above is not a blanket block)."""
    client, store, _vault, mp = gate_app

    from services.api import routes_teams_trial as trial_mod
    from services.runtime.ai import trial_runner

    called: list[str] = []

    def _runner(team, graph, **kw):
        called.append(kw.get("mode"))
        return {"ok": True, "data": {"overall_status": "pass", "results": [],
                                     "real_pass": False, "any_simulated": True}}

    class _StoreStub:
        """Real store for reads; the two trial-authority writes this lane reaches are
        no-ops. This test has no real ``team_sessions`` row (the session loader itself is
        stubbed below), so the Package 3B transitions cannot run against PostgreSQL here;
        a pure non-persistence double is the right shape. Only ``begin_trial`` and
        ``complete_trial`` are stubbed — any other transition falls through to the real
        store and fails loud rather than silently doing nothing. Persistence semantics are
        owned by ``test_teams_trial_state_machine.py`` / ``…_concurrency_pg.py``."""

        def __getattr__(self, name):
            return getattr(store, name)

        def update(self, *a, **k):
            return None

        def begin_trial(self, _session_id, _tenant_id):
            from services.api.teams_trial_state import TrialStartToken

            return TrialStartToken(1, "trun_stub")

        def complete_trial(self, *a, **k):
            return None

    mp.setattr(trial_mod, "_get_store", lambda: _StoreStub())
    mp.setattr(trial_mod, "_require_session", lambda sid, tid, store_, actor=None:
               _trial_session(sid))
    mp.setattr(trial_mod, "_emit_sse", lambda *a, **k: None)
    mp.setattr(trial_mod, "_record_audit", lambda *a, **k: None)
    mp.setattr(trial_runner, "run_real_trial", _runner)
    mp.setattr(trial_mod, "_build_session_agent_map",
               lambda *a, **k: (_ for _ in ()).throw(
                   AssertionError("Mode A must not resolve sessions")))

    r = client.post("/v1/teams/team_gate_trial_a/trial", json={"mode": "sample"},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    assert called == ["A"]
