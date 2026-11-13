"""RC-6 — a TAUGHT portal-fetch recording must BIND into the Mode-B (real) trial so it
REPLAYS, instead of falling back to SIMULATION ("Mô phỏng").

Confirmed shape (live session ts_* / wf_fc501dcd01c5): a fetch worker is taught a real
browser recording (its login is bound at capture; the recording id lives on the
authoritative ``workers.config_json``), but the team_proposal SNAPSHOT the trial walks
still carries the ``rec_pending_*`` sentinel on the spec op and an empty
``config_draft``. So ``trial_runner.run_real_trial`` (Mode B) →
``trial_recording._replay_recording_fetch`` finds NO real recording and the fetch
fails-closed to ``FetchNotAvailable`` → the trial reports "Mô phỏng" (simulated), never
replaying the taught fetch.

The fix REUSES the build/activate/read binding mechanism in the trial path
(``_teams_trial_binding.bind_recordings_into_proposal`` → ``_hydrate_recording_bindings``
+ ``recording_bindings_from_proposal`` + ``_resolve_recording_id_for_spec``). This test
drives it end-to-end through the HTTP trial endpoint on a real PG store:

  * positive — a TAUGHT + bound recording → the fetch worker is EXECUTED/replayed (NOT
    simulated, NOT "Mô phỏng"), ``real_pass`` is True, and the replayed frame flows to
    the downstream transform;
  * negative (fail-loud) — the SAME proposal with NO binding stays HONESTLY simulated
    (never silent-green).
"""
from __future__ import annotations

import importlib
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

# The live ids/shape (de-identified to the actual structure).
_REAL_RID = "rec_d48ef865eef7"
_PENDING_RID = "rec_pending_worker_fetch"
_FETCH_SKILL = "skill_fetch"
_CLEAN_SKILL = "skill_clean"
_FETCH_OP = "op_fetch"
# A distinctive replayed frame so the downstream summary unambiguously reflects the
# REAL fetched data (a synth fixture would carry a different row count).
_REPLAYED = pd.DataFrame({"amount": [10, 20, 30, 40, 50, 60, 70],
                          "sku": [f"S{i}" for i in range(7)]})


# ── spec / proposal / graph builders ─────────────────────────────────────────

def _fetch_spec(recording_id: str = _PENDING_RID) -> dict:
    """An ``skill_fetch`` spec whose recording op carries ``recording_id`` (the pending
    sentinel by default — the bug shape). Output ``raw_rows`` chains to the cleaner."""
    return {
        "skill_id": _FETCH_SKILL, "name": "An Tải", "skill_type": "fetch",
        "mission": "Phát lại phiên ghi để tải báo cáo",
        "inputs": [], "outputs": [{"name": "raw_rows", "type": "table"}],
        "operations": [{
            "id": _FETCH_OP, "kind": "fetch",
            "params": {"source": "recording", "access_method": "browser_recording",
                       "recording_id": recording_id},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": ""},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def _clean_spec() -> dict:
    """A downstream ``transform`` that consumes the fetch output ``raw_rows`` (a
    pass-through drop_rows so its row count == the fetched count — the data-flow probe)."""
    return {
        "skill_id": _CLEAN_SKILL, "name": "An Sạch", "skill_type": "transform",
        "mission": "Bỏ dòng trống",
        "inputs": [{"name": "raw_rows", "type": "table", "source": "user"}],
        "outputs": [{"name": "cleaned", "type": "table"}],
        "operations": [{
            "id": "cleaned", "kind": "transform", "input_ref": "raw_rows",
            "params": {"rules": [{"type": "drop_rows", "predicate": "expr: amount == null"}]},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": ""},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def _proposal() -> dict:
    """The frozen proposal as stored: the fetch worker's spec op holds the PENDING
    sentinel and its ``config_draft`` is empty (a recording taught post-propose lives
    in workers.config_json, never back in this snapshot)."""
    return {"skills": [
        {"id": _FETCH_SKILL, "name": "An Tải", "skill_spec": _fetch_spec(),
         "config_draft": {}},
        {"id": _CLEAN_SKILL, "name": "An Sạch", "skill_spec": _clean_spec(),
         "config_draft": {}},
    ]}


def _graph() -> dict:
    return {
        "nodes": [{"id": _FETCH_SKILL, "data": {"label": "An Tải"}},
                  {"id": _CLEAN_SKILL, "data": {"label": "An Sạch"}}],
        "edges": [{"source": _FETCH_SKILL, "target": _CLEAN_SKILL}],
    }


@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against the real cloned-cluster PG (PG lane), rebind the app
    store singleton to the fixture's PgStore (same clone DB), reset the teams session
    store so it re-resolves PG-backed on the same DB, and force dev-auth + LLM mock."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.setenv("LLM_MOCK", "1")
        import services.api.app as app_module
        importlib.reload(app_module)
        app_module._store = pg_store
        import services.api.teams_session_store as tss
        tss.reset_store()
        yield app_module
    importlib.reload(__import__("services.api.app", fromlist=["app"]))


def _client(app_mod, username: str = "finance.lead") -> TestClient:
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    tok = c.post("/auth/login", json={"username": username, "password": "demo"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    return c


def _seed_worker_recording_binding(store, *, recording_id: str = _REAL_RID,
                                  tenant: str = "fptshop", session_key: str = "k_bi") -> None:
    """The authoritative TAUGHT state: the recording id on ``workers.config_json`` (what
    a teach's PUT /workers/{id}/config writes) + a live ``session_worker_binding`` (bound
    at capture) so the Mode-B replay resolves the login session + the recording row with
    its green test-run download header (A1 capture, ``_intake_fetch_columns``) — without
    it the contract gate fails loud FETCH_SOURCE_COLUMNS_UNAVAILABLE and the trial is
    ``not_ready`` (#1611: without this row the test was red on a clean database)."""
    cfg = store._json({"recording_id": recording_id, "access_method": "browser_recording"})
    test_result = store._json({"status": "success", "downloads": [
        {"filename": "bi.xlsx", "columns": list(_REPLAYED.columns)}]})
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, tenant_id, version, current_version, "
            "recorded_steps, recorded_by, team_session_id, source_key, test_result) "
            "VALUES (?,?,1,1,?,?,?,?,?) ON CONFLICT (id) DO UPDATE SET "
            "tenant_id=EXCLUDED.tenant_id, test_result=EXCLUDED.test_result",
            (recording_id, tenant, store._json([]), "finance.lead", "ts_rc6",
             recording_id, test_result),
        )
        # UPSERT config_json; display_name='' is exempt from the partial CI-unique index.
        store._exec(
            c,
            "INSERT INTO workers (worker_id, display_name, config_json, status, tenant_id) VALUES (%s, '', %s, 'active', 'frt') ON CONFLICT (worker_id) DO UPDATE SET config_json = EXCLUDED.config_json",
            (_FETCH_SKILL, cfg),
        )
        store._exec(
            c,
            "INSERT INTO sessions (key, tenant_id, revoked, encrypted) VALUES (?,?,?,?) "
            "ON CONFLICT (key) DO UPDATE SET tenant_id=EXCLUDED.tenant_id, "
            "revoked=EXCLUDED.revoked, encrypted=EXCLUDED.encrypted",
            (session_key, tenant, False, b""),
        )
        store._exec(
            c,
            "INSERT INTO session_worker_binding (session_key, worker_id, bound_at) "
            "VALUES (?,?,?) ON CONFLICT (session_key, worker_id) DO UPDATE SET "
            "bound_at=EXCLUDED.bound_at",
            (session_key, _FETCH_SKILL, date(2026, 6, 10)),
        )


def _seed_session(app_mod, *, tenant: str = "fptshop", owner: str = "finance.lead") -> str:
    from services.api.teams_session_store import get_teams_session_store
    sess_store = get_teams_session_store()
    session_id = sess_store.create_session(tenant, owner=owner, name="RC6 BI")
    sess_store.update(
        session_id,
        team_proposal=_proposal(),
        current_graph=_graph(),
        skill_specs=[_fetch_spec(), _clean_spec()],
        phase="trial", status="draft",
    )
    return session_id


def _fake_resolve_factory():
    """A fake ``resolve_browser_recording_fetch_data`` standing in for the real browser
    replay — returns the downloaded frame keyed by op id (the production return shape).
    It is ONLY reached when the binding fix resolved the op to a REAL recording id;
    while the op holds ``rec_pending`` the trial short-circuits to simulated BEFORE this
    is ever called, so the test exercises the BINDING, not a fabricated replay."""
    async def _fake(skill_spec, fetch, *, run_id, task_id, inputs, store):
        return {"fetch_data": {_FETCH_OP: _REPLAYED.copy()}}
    return _fake


def _result_for(data: dict, skill_id: str) -> dict:
    """Trial results are keyed by the NODE id: the runner emits ``skill_id`` /
    ``skill_name`` per entry (``ai/trial_runner``), not a roster ``worker_id``."""
    for r in data.get("results") or []:
        if r.get("skill_id") == skill_id:
            return r
    raise AssertionError(f"no trial result for skill {skill_id!r} in {data!r}")


class TestRC6TrialReplaysTaughtRecording:
    def test_mode_b_trial_replays_taught_recording(self, app_mod, monkeypatch):
        """A TAUGHT + bound recording → the Mode-B trial RESOLVES the pending op to the
        real recording and REPLAYS it: the fetch worker is EXECUTED (not simulated), the
        run is a real green, and the replayed 7-row frame flows to the downstream op."""
        # The browser replay is stubbed (no real Chromium in a unit test); it is only
        # reachable AFTER the binding fix resolves rec_pending → real.
        monkeypatch.setattr(
            "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
            _fake_resolve_factory(),
        )
        # Package 2B: Mode B now VERIFIES the capture-bound login session through the one
        # typed producer before it dispatches. This test is about the recording binding,
        # not liveness, so state the premise explicitly (there is no browser to probe
        # with here) — the refusal path is proven in test_session_gate_no_dispatch_pg.py.
        from services.tests._session_gate_fakes import alive_sessions

        probed = alive_sessions(monkeypatch)
        store = app_mod.get_store()
        _seed_worker_recording_binding(store)
        session_id = _seed_session(app_mod)

        client = _client(app_mod)
        resp = client.post(f"/teach/{session_id}/trial", json={"mode": "real"})
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]

        # The whole run is a REAL green from Mode B with NOTHING simulated.
        assert data["mode"] == "real_end_to_end", data
        assert data["any_simulated"] is False, data
        assert data["real_pass"] is True, data
        assert data["overall_status"] == "pass", data

        # The fetch worker REPLAYED — EXECUTED, never simulated / "Mô phỏng".
        fetch = _result_for(data, _FETCH_SKILL)
        assert fetch["mode"] == "executed", fetch
        assert fetch["status"] != "simulated", fetch
        assert "Mô phỏng" not in (fetch.get("output_summary") or ""), fetch
        # The replayed 7-row frame was realized as the fetch output.
        assert "7 dòng" in (fetch.get("output_summary") or ""), fetch

        # The replayed data FLOWS to the downstream transform (it runs on the fetched
        # 7-row frame, not a synthetic fixture).
        clean = _result_for(data, _CLEAN_SKILL)
        assert clean["mode"] == "executed", clean
        assert clean["status"] != "simulated", clean
        assert "7 dòng" in (clean.get("output_summary") or ""), clean

        # …and the lane DID verify the capture-bound session before dispatching it.
        assert probed and probed[0], probed

    def test_mode_b_trial_fail_loud_when_unbound(self, app_mod, monkeypatch):
        """Fail-loud: the SAME proposal with NO recording binding (no workers.config_json
        recording_id, no session binding) stays HONESTLY simulated — never silent-green."""
        monkeypatch.setattr(
            "services.runtime.activities.recording_fetch.resolve_browser_recording_fetch_data",
            _fake_resolve_factory(),
        )
        # NOTE: deliberately NO _seed_worker_recording_binding → the op stays rec_pending.
        session_id = _seed_session(app_mod)

        client = _client(app_mod)
        resp = client.post(f"/teach/{session_id}/trial", json={"mode": "real"})
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]

        fetch = _result_for(data, _FETCH_SKILL)
        assert fetch["mode"] == "simulated", fetch
        assert fetch["status"] == "simulated", fetch
        assert data["any_simulated"] is True, data
        assert data["real_pass"] is False, data
