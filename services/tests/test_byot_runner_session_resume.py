"""BYOT O-5 "đăng nhập xong chạy tiếp" — the resumed step reads THE RUNNER's login.

GitLab #490 (spec ``docs/specs/v3-teach-byot.html`` O-5), #1615 and #1616. Reproduced on
dev EKS by the teach_byot lane check ``o5g``: A records a fetch with A's session, B runs ⇒
parks ``awaiting_login`` (right) ⇒ B logs in ⇒ the run is signalled (right) ⇒ the
re-dispatched step replayed A's session AGAIN, the vault refused, the run parked a 2nd time.

Root cause by layer (Context/Security — choosing the session a step reads):
  * ``session_binding_resolver.browser_recording_bindings`` resolves recording-first ⇒
    always the TEACHER's ``skill_recordings.session_ref``; the run-start
    ``_session_worker_map`` is frozen in the workflow inputs and was never re-read;
  * B's fresh login was never bound to the step's worker, so even a re-read could not
    have served it (the vault's binding gate).

Red when reverted, per group:
  * drop ``runner_session_for_worker`` from ``recording_fetch`` →
    ``test_dispatch_rereads_the_runners_bound_session`` fails (A's key is replayed);
  * drop the bind in ``routes_sessions_resume`` →
    ``test_login_binds_to_the_waiting_step_only_for_its_owner`` fails;
  * drop the run-start pick in ``bind_run_sessions`` →
    ``test_run_start_uses_and_binds_the_initiators_own_session`` fails;
  * drop ``normalize_captured_session`` from the capture route →
    ``test_capture_*`` fail (#1615);
  * drop ``close_login_waits`` from ``Store.set_run_status`` / the finished-run filter →
    ``test_terminal_run_closes_its_login_waits`` / ``…_skips_finished_runs`` fail (#1616).
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from services.runtime import session_resume
from services.runtime.migrations import run_awaiting_login
from services.runtime.session_binding_resolver import runner_session_for_worker

_A = "finance.lead"       # the teacher (records with A's session)
_B = "finance.operator"   # the runner
_TENANT = "fptshop"
_PORTAL = "report_frt"
_WORKER = "skill_byot_fetch"


# ── seed helpers (real PG rows, same columns the vault writes) ───────────────

def _session(store, key, *, actor, portal=_PORTAL, status="captured", revoked=False,
             entity=None, expires_in=3600, tenant=_TENANT):
    exp = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    with store._conn() as c:
        store._exec(c, "INSERT INTO sessions (key, encrypted, actor, source_system, entity, "
                       "status, revoked, tenant_id, expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (key, b"x", actor, portal, entity, status, revoked, tenant, exp))


def _bind(store, key, worker=_WORKER, *, service_eligible=False):
    with store._conn() as c:
        store._exec(c, "INSERT INTO session_worker_binding (session_key, worker_id, "
                       "service_eligible) VALUES (?,?,?)", (key, worker, service_eligible))


def _pick(store, *, who, mapped="sess_a", bound=True):
    return runner_session_for_worker(store, worker_id=_WORKER, tenant_id=_TENANT,
                                     on_behalf_of=who, mapped_key=mapped,
                                     require_bound=bound)


# ── the resolver ────────────────────────────────────────────────────────────

def test_resolver_keeps_a_session_the_run_may_read(pg_store):
    _session(pg_store, "sess_a", actor=_A)
    _bind(pg_store, "sess_a")
    assert _pick(pg_store, who=_A) == "sess_a"          # the teacher runs: unchanged
    assert _pick(pg_store, who=_B) == "sess_a"          # B has nothing: refused → parks


def test_resolver_picks_the_runners_own_bound_session(pg_store):
    _session(pg_store, "sess_a", actor=_A)
    _bind(pg_store, "sess_a")
    _session(pg_store, "sess_b", actor=_B)
    assert _pick(pg_store, who=_B) == "sess_a", "unbound: the runtime must never self-bind"
    assert _pick(pg_store, who=_B, bound=False) == "sess_b"  # run start may bind it
    _bind(pg_store, "sess_b")
    assert _pick(pg_store, who=_B) == "sess_b"


@pytest.mark.parametrize("other", [
    dict(portal="cqt_portal"), dict(revoked=True), dict(expires_in=-60),
    dict(tenant="long_chau"), dict(entity="HCM"),
])
def test_resolver_never_widens(pg_store, other):
    """Another portal / entity, a revoked or expired login, another tenant: never chosen."""
    _session(pg_store, "sess_a", actor=_A, entity="HNI")
    _bind(pg_store, "sess_a")
    _session(pg_store, "sess_b", actor=_B, **{"entity": "HNI", **other})
    _bind(pg_store, "sess_b")
    assert _pick(pg_store, who=_B) == "sess_a"


def test_resolver_keeps_an_owner_delegated_service_binding(pg_store):
    _session(pg_store, "sess_a", actor=_A)
    _bind(pg_store, "sess_a", service_eligible=True)
    _session(pg_store, "sess_b", actor=_B)
    _bind(pg_store, "sess_b")
    assert _pick(pg_store, who=_B) == "sess_a"


# ── the dispatch re-reads it (the #490 bug proper) ──────────────────────────

def test_dispatch_rereads_the_runners_bound_session(pg_store, monkeypatch):
    """Inputs frozen at run start still say A's session; after B's login is bound the
    re-dispatched step replays B's — and the job finds B's worker in the threaded map."""
    from services.runtime.activities import recording_fetch as rf

    _session(pg_store, "sess_a", actor=_A)
    _bind(pg_store, "sess_a")
    _session(pg_store, "sess_b", actor=_B)
    _bind(pg_store, "sess_b")
    # R-11: a replay needs its recording in the run's tenant (taught by A on sess_a).
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO skills (id, tenant_id, skill_type, name) "
                          "VALUES (?,?,'fetch',?)", (_WORKER, _TENANT, _WORKER))
        pg_store._exec(c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, "
                          "recorded_steps, recorded_by, session_ref) VALUES "
                          "(?,?,?,1,'[]',?,?)", ("rec_1", _WORKER, _TENANT, _A, "sess_a"))
    seen = {}

    async def fake_fetch(ctx, *, session_key, recording_id, dynamic_params=None):
        seen["key"] = session_key
        seen["job"] = rf._build_recording_job(ctx, session_key, recording_id, {})
        return {"ok": True, "evidence": {"downloads": [{"artifact_id": "a1"}]}}

    monkeypatch.setattr(rf, "fetch_via_recording", fake_fetch)
    monkeypatch.setattr(rf, "_resolved_recording_params", lambda *a: {})
    monkeypatch.setattr("services.runtime.specs.artifact_data.resolve_download_data",
                        lambda *a, **k: {"rows": []})
    spec = {"skill_id": _WORKER, "operations": [{"id": "op1", "kind": "fetch", "params": {
        "source": "recording", "access_method": "browser_recording", "recording_id": "rec_1"}}]}
    inputs = {"_inputs": {"initiator": _B, "_run_chain": _TENANT,
                          "_session_worker_map": {"sess_a": _WORKER}}}
    out = asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="", task_id=_WORKER, inputs=inputs, store=pg_store))
    assert seen["key"] == "sess_b"
    assert seen["job"].worker_id == _WORKER and seen["job"].on_behalf_of == _B
    assert out["fetch_data"]["op1"] == {"rows": []}
    assert inputs["_inputs"]["_session_worker_map"] == {"sess_a": _WORKER}  # caller untouched


# ── the login binds itself to the waiting step ──────────────────────────────

@pytest.fixture
def parked(pg_store, pg_conn):
    run_awaiting_login.apply_postgres(pg_conn)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status) "
                          "VALUES (?, ?, ?, 'published')", ("wf_o5", _TENANT, "BYOT"))
        pg_store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, "
                          "initiator) VALUES (?, ?, ?, 'running', ?)",
                       ("run_o5", _TENANT, "wf_o5", _B))
    task = asyncio.run(session_resume.park_login_wait(
        pg_store, run_id="run_o5", tenant_id=_TENANT, step_id=_WORKER, on_behalf_of=_B,
        source_system=_PORTAL, target_url="https://portal/login", session_key="sess_a",
        worker_id=_WORKER))
    assert task
    return pg_store


def test_wait_cause_column_is_replayable_and_round_trips(parked, pg_conn):
    """#3070: ``human_tasks.wait_cause`` — the migration applies twice (``parked`` applied
    it once already), a wait parked without a cause reads NULL (= bearer) and a cause given
    to ``park_login_wait`` comes back from ``pending_login_waits``."""
    run_awaiting_login.apply_postgres(pg_conn)
    run_awaiting_login.apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT data_type, is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'human_tasks' AND column_name = 'wait_cause'")
        rows = [(r["data_type"], r["is_nullable"]) for r in cur.fetchall()]
    pg_conn.commit()
    assert rows == [("text", "YES")]
    assert asyncio.run(session_resume.park_login_wait(
        parked, run_id="run_o5", tenant_id=_TENANT, step_id="s_company", on_behalf_of=_B,
        source_system="mcp-session", target_url="/login", wait_cause="broker_token"))
    waits = session_resume.pending_login_waits(parked, tenant_id=_TENANT, assignee=_B)
    assert {w["step_id"]: w["wait_cause"] for w in waits} == {
        _WORKER: None, "s_company": "broker_token"}


def test_a_repark_of_the_same_step_restates_the_cause(parked):
    """#3070 (review pass 2): the same (run, step) parks again while its task is still
    pending (another step's sign-in woke the run). The pending task is reused — no second
    notice — but its cause and sentence follow the NEWEST refusal. Red when the first cause
    sticks: a wait that now needs a new company sign-in would be resumed (and burned) by a
    Portal reload, and one a reload could clear would ask for a company sign-in."""
    def park(cause, message):
        return asyncio.run(session_resume.park_login_wait(
            parked, run_id="run_o5", tenant_id=_TENANT, step_id="s_company", on_behalf_of=_B,
            source_system="mcp-session", target_url="/login", message=message,
            wait_cause=cause))

    def rows():
        with parked._conn() as c:
            return [(r["id"], r["wait_cause"], r["description"]) for r in parked._fetchall(
                c, "SELECT id, wait_cause, description FROM human_tasks WHERE run_id=? "
                   "AND step_id=? AND status='pending'", ("run_o5", "s_company"))]

    first = park(None, "reload is enough")
    assert first and rows() == [(first, None, "reload is enough")]
    assert park("broker_token", "sign in again") == first
    assert rows() == [(first, "broker_token", "sign in again")]
    assert park(None, "reload is enough") == first
    assert rows() == [(first, None, "reload is enough")]


def _resume(store, monkeypatch, *, actor, owner, key="sess_b"):
    from services.api import routes_sessions as rs
    from services.api import routes_sessions_resume as hook
    from services.tests.conftest import TestSessionVault

    vault = TestSessionVault()
    monkeypatch.setattr(rs, "_vault_instance", vault)
    signalled: list[str] = []

    async def fake_signal(run_id, *, payload):
        signalled.append(run_id)

    monkeypatch.setattr(hook, "_signal_run_login_ready", fake_signal)
    resumed = asyncio.run(hook.resume_shifts_awaiting_login(
        store, tenant_id=_TENANT, actor=actor, source_system=_PORTAL, session_key=key,
        session_owner=owner))
    return vault, resumed, signalled


def test_login_binds_to_the_waiting_step_only_for_its_owner(parked, monkeypatch):
    vault, resumed, signalled = _resume(parked, monkeypatch, actor=_B, owner=_B)
    assert resumed == signalled == ["run_o5"]
    assert vault.bound_workers("sess_b") == [_WORKER]


def test_login_on_someone_elses_row_binds_nothing(parked, monkeypatch):
    """An admin capturing onto another person's row (owner-or-admin capture) clears the
    caller's wait as before, but never binds that row: the step re-parks (resolvable)."""
    vault, _resumed, _ = _resume(parked, monkeypatch, actor=_B, owner=_A)
    assert vault.bound_workers("sess_b") == []


# ── run start: an initiator who is already logged in never parks ───────────

def test_run_start_uses_and_binds_the_initiators_own_session(pg_store, monkeypatch):
    from services.api import _run_start_service as svc
    from services.tests.conftest import TestSessionVault

    _session(pg_store, "sess_a", actor=_A)
    _bind(pg_store, "sess_a")
    _session(pg_store, "sess_b", actor=_B)
    monkeypatch.setattr("services.runtime.session_preflight.browser_recording_bindings",
                        lambda *a, **k: {"sess_a": _WORKER})
    vault = TestSessionVault()
    out_bound: list[str] = []
    wmap = svc.bind_run_sessions(pg_store, vault, {}, {"steps": []}, initiator=_B,
                                 tenant_id=_TENANT, is_admin=False, out_bound=out_bound)
    assert wmap == {"sess_b": _WORKER} and vault.bound_workers("sess_b") == [_WORKER]
    wmap = svc.bind_run_sessions(pg_store, TestSessionVault(), {}, {"steps": []},
                                 initiator=_A, tenant_id=_TENANT, is_admin=False)
    assert wmap == {"sess_a": _WORKER}


# ── #1616: a finished shift waits for nobody ─────────────────────────────────

def _login_tasks(store):
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT status, response_data FROM human_tasks WHERE run_id='run_o5'")]


def test_terminal_run_closes_its_login_waits(parked):
    parked.set_run_status("run_o5", "awaiting_login")
    assert [t["status"] for t in _login_tasks(parked)] == ["pending"]  # non-terminal
    parked.set_run_status("run_o5", "cancelled", error="Cancelled by user")
    tasks = _login_tasks(parked)
    assert [t["status"] for t in tasks] == ["cancelled"]
    assert tasks[0]["response_data"]["reason"] == "run_cancelled"
    with parked._conn() as c:
        audit = parked._fetchall(c, "SELECT payload_json FROM audit_events WHERE "
                                    "run_id='run_o5' AND event_type='run.login_wait_closed'")
    assert len(audit) == 1


def test_pending_login_waits_skips_finished_runs(parked):
    """A row left pending by an older build must never 'resume' a cancelled run."""
    with parked._conn() as c:
        parked._exec(c, "UPDATE runs SET status='cancelled' WHERE run_id='run_o5'")
    assert session_resume.pending_login_waits(
        parked, tenant_id=_TENANT, assignee=_B, source_system=_PORTAL) == []


# ── #1615: the capture boundary ─────────────────────────────────────────────

@pytest.mark.parametrize("body,stored", [
    ([{"name": "SSO", "value": "v"}], {"cookies": [{"name": "SSO", "value": "v"}],
                                        "origins": []}),
    ({"cookies": [], "origins": []}, {"cookies": [], "origins": []}),
    ('{"cookies": []}', {"cookies": []}),
    ({"jwt": "t", "sessionStorage": {}}, {"jwt": "t", "sessionStorage": {}}),
])
def test_capture_normalises_documented_shapes(body, stored):
    from services.runtime.session_state import normalize_captured_session

    assert normalize_captured_session(body) == stored


@pytest.mark.parametrize("body", [
    7, None, "not json", ["a", "b"], {"cookies": "x"}, {"storage_state": []},
    {"origins": [1]},
])
def test_capture_refuses_undecodable_shapes(body):
    from services.runtime.session_state import normalize_captured_session

    with pytest.raises(ValueError):
        normalize_captured_session(body)


@pytest.fixture
def capture_client(pg_store):
    env = {"AGENTOS_DB_URL": pg_store.dsn, "AGENTOS_DEV_AUTH": "1",
           "AGENTOPS_VAULT_KEY": "", "LLM_MOCK": "1"}
    with patch.dict(os.environ, env, clear=False):
        import services.runtime.session_vault as vault_mod
        from fastapi.testclient import TestClient

        from services.tests.conftest import TestSessionVault

        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        import services.api.routes_sessions as rs

        importlib.reload(app_mod)
        app_mod._store = pg_store
        rs._vault_instance = None
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False)
        finally:
            rs._vault_instance = None
            importlib.reload(app_mod)


def test_capture_route_fails_loud_and_stores_only_decodable_blobs(capture_client):
    from services.api.auth import make_dev_token
    import services.api.routes_sessions as rs
    from services.runtime.session_vault import decode_session_blob

    h = {"Authorization": f"Bearer {make_dev_token(_A)}"}
    sid = capture_client.post("/sessions/start", json={"source_system": "cqt_portal"},
                              headers=h).json()["session_id"]
    bad = capture_client.post(f"/sessions/{sid}/capture", json={"cookies": 7}, headers=h)
    assert bad.status_code == 422, bad.text
    assert bad.json()["code"] == "VALIDATION_ERROR"
    ok = capture_client.post(f"/sessions/{sid}/capture",
                             json={"cookies": [{"name": "SSO", "value": "v"}]}, headers=h)
    assert ok.status_code == 200, ok.text
    vault = rs._get_vault()
    blob = vault._dec(vault._store[sid]["encrypted"])
    assert json.loads(blob) == decode_session_blob(blob) == {
        "cookies": [{"name": "SSO", "value": "v"}], "origins": []}
