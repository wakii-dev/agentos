"""BUG-v3: recording binding not propagated to the spec op at build/activate.

Confirmed on live data (session ts_56c0c86fbd5b / workflow wf_fc501dcd01c5): skill
"An Khải" (``skill_fetch``) was taught a real recording ``rec_d48ef865eef7``, and the
session's proposal skill carries ``config_draft.recording_id == "rec_d48ef865eef7"`` — but
the skill_spec op's ``params.recording_id`` still held the untaught sentinel
``rec_pending_skill_fetch``. So the published workflow kept ``rec_pending``, which (a) made
the run form show a FALSE "cần dạy" for an already-taught recording, and (b) a real run
would replay the non-existent ``rec_pending`` and fail.

The fix has 3 parts (BE only):
  1. BUILD/ACTIVATE (forward): ``build_workflow_definition`` resolves a pending recording op
     to the skill's real ``config_draft.recording_id`` (via ``recording_bindings``), so new
     activations store the real id.
  2. READ-PATH (back-fill already-published rows): ``get_workflow`` resolves the served
     definition via ``activated_by_session`` → the teams session ``team_proposal`` → the
     skill's ``config_draft.recording_id``.
  3. ``pending_recordings_from_definition`` runs AFTER resolution, so a resolved op is no
     longer pending; a genuinely-untaught op (no binding) stays pending.

This module reproduces the ``wf_fc501dcd01c5`` shape end-to-end.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.spec_inputs import (
    pending_recordings_from_definition,
    recording_bindings_from_proposal,
    resolve_pending_recording_ops,
)
from services.runtime.ai.spec_workflow import build_workflow_definition

# The live ids/shape (de-identified to the actual structure).
_REAL_RID = "rec_d48ef865eef7"
_PENDING_RID = "rec_pending_skill_fetch"
_MISSION = (
    "Đăng nhập cổng BI FPT Shop, chọn bộ lọc kỳ báo cáo (dd/MM/yyyy – dd/MM/yyyy), "
    "Export CSV, tải .zip về và giải nén .csv để xử lý."
)


def _fetch_spec(recording_id: str = _PENDING_RID) -> dict:
    """An ``skill_fetch`` spec whose recording op carries ``recording_id`` (pending by
    default — the bug shape)."""
    return {
        "skill_id": "skill_fetch",
        "name": "An Khải",
        "skill_type": "fetch",
        "version": 1,
        "mission": _MISSION,
        "inputs": [],
        "outputs": [{"name": "raw_rows", "type": "table"}],
        "operations": [
            {"id": "op_0_fetch", "kind": "fetch",
             "params": {"source": "recording", "recording_id": recording_id,
                        "access_method": "browser_recording"}},
        ],
    }


def _graph() -> dict:
    """A single ``skill_fetch`` node graph (the team's current_graph)."""
    return {
        "nodes": [{"id": "skill_fetch", "data": {"label": "An Khải"}}],
        "edges": [],
    }


def _proposal(recording_id: str | None = _REAL_RID) -> dict:
    """A team_proposal whose ``skill_fetch`` skill carries a real (taught) recording in its
    ``config_draft.recording_id`` (the authoritative binding)."""
    cd: dict = {}
    if recording_id is not None:
        cd = {"recording_id": recording_id, "access_method": "browser_recording"}
    return {"skills": [
        {"id": "skill_fetch", "name": "An Khải", "config_draft": cd},
    ]}


# ── recording_bindings_from_proposal (pure mapping) ─────────────────────────────

def test_bindings_keyed_by_id_and_slug():
    # A raw id with spaces/hyphens → keyed under raw, slug, and config_draft.skill_id.
    proposal = {"skills": [
        {"id": "An Khải", "config_draft": {"recording_id": _REAL_RID,
                                           "skill_id": "skill_fetch"}},
    ]}
    bindings = recording_bindings_from_proposal(proposal["skills"])
    assert bindings["An Khải"] == _REAL_RID
    assert bindings["an_khai"] == _REAL_RID          # slug of the raw id
    assert bindings["skill_fetch"] == _REAL_RID      # config_draft.skill_id


def test_bindings_skip_pending_and_empty():
    # A draft still holding a sentinel (or empty) must NOT become a binding.
    assert recording_bindings_from_proposal([
        {"id": "a", "config_draft": {"recording_id": "rec_pending_a"}},
        {"id": "b", "config_draft": {"recording_id": ""}},
        {"id": "c", "config_draft": {}},
        {"id": "d"},
        "garbage",
    ]) == {}
    assert recording_bindings_from_proposal(None) == {}
    assert recording_bindings_from_proposal("nope") == {}


# ── BUILD path (forward): build_workflow_definition resolves the pending op ──────

def test_build_resolves_pending_recording_to_real_id():
    bindings = recording_bindings_from_proposal(_proposal()["skills"])
    defn = build_workflow_definition(
        _graph(), [_fetch_spec()], workflow_id="wf_new", name="FS BI",
        recording_bindings=bindings,
    )
    op = defn["steps"][0]["config"]["skill_spec"]["operations"][0]
    assert op["params"]["recording_id"] == _REAL_RID
    # The other params are preserved untouched.
    assert op["params"]["source"] == "recording"
    assert op["params"]["access_method"] == "browser_recording"
    # And the published definition reports NO pending recording.
    assert pending_recordings_from_definition(defn) == []


def test_build_without_binding_keeps_pending():
    # No recording_bindings (or an untaught skill) → the sentinel stays; reported pending.
    defn = build_workflow_definition(
        _graph(), [_fetch_spec()], workflow_id="wf_new", name="FS BI",
    )
    op = defn["steps"][0]["config"]["skill_spec"]["operations"][0]
    assert op["params"]["recording_id"] == _PENDING_RID
    assert pending_recordings_from_definition(defn) == [
        {"step_id": "skill_fetch", "skill_id": "skill_fetch",
         "recording_id": _PENDING_RID},
    ]


def test_build_does_not_mutate_input_spec():
    """The forward resolution is pure — the caller's skill_specs list is untouched."""
    spec = _fetch_spec()
    bindings = recording_bindings_from_proposal(_proposal()["skills"])
    build_workflow_definition(
        _graph(), [spec], workflow_id="wf_new", name="FS BI",
        recording_bindings=bindings,
    )
    assert spec["operations"][0]["params"]["recording_id"] == _PENDING_RID


# ── resolve_pending_recording_ops (read-path core) ──────────────────────────────

def _published_definition(recording_id: str = _PENDING_RID) -> dict:
    """The wf_fc501dcd01c5 shape AS STORED: a published definition whose recording op
    still carries ``recording_id`` (pending by default)."""
    return {
        "id": "wf_fc501dcd01c5",
        "steps": [
            {"id": "skill_fetch", "type": "ai_generated",
             "config": {"skill_spec": _fetch_spec(recording_id)}},
        ],
    }


def test_resolve_pending_ops_via_bindings():
    defn = _published_definition()
    bindings = recording_bindings_from_proposal(_proposal()["skills"])
    resolved = resolve_pending_recording_ops(defn, bindings)
    op = resolved["steps"][0]["config"]["skill_spec"]["operations"][0]
    assert op["params"]["recording_id"] == _REAL_RID
    assert pending_recordings_from_definition(resolved) == []
    # Pure: a NEW definition is returned, the original is untouched.
    assert resolved is not defn
    assert defn["steps"][0]["config"]["skill_spec"]["operations"][0][
        "params"]["recording_id"] == _PENDING_RID


def test_resolve_no_binding_stays_pending():
    """A genuinely-untaught op (no real config_draft binding) stays pending."""
    defn = _published_definition()
    # Empty bindings → returned unchanged (same object), still pending.
    assert resolve_pending_recording_ops(defn, {}) is defn
    # A proposal whose skill was NOT taught (still a sentinel) yields no binding.
    untaught = recording_bindings_from_proposal(_proposal(recording_id=None)["skills"])
    assert untaught == {}
    out = resolve_pending_recording_ops(defn, untaught)
    assert out is defn
    assert pending_recordings_from_definition(out) == [
        {"step_id": "skill_fetch", "skill_id": "skill_fetch",
         "recording_id": _PENDING_RID},
    ]


def test_resolve_already_taught_op_untouched():
    """An op already carrying a real recording id is left as-is (not re-pointed)."""
    defn = _published_definition(recording_id="rec_other_taught")
    bindings = recording_bindings_from_proposal(_proposal()["skills"])
    out = resolve_pending_recording_ops(defn, bindings)
    # Only PENDING ops are resolved; a real id is preserved → no change → same object.
    assert out is defn
    op = out["steps"][0]["config"]["skill_spec"]["operations"][0]
    assert op["params"]["recording_id"] == "rec_other_taught"


# ── HTTP read-path E2E: GET /workflows/{id} resolves via activated_by_session ────

@pytest.fixture
def app_mod(pg_store):
    """Reload the API app against a real cloned-cluster PostgreSQL DB (PG lane),
    then rebind the app store singleton to the fixture's PgStore (same clone DB).
    Reset the (in-memory) teams session store so each test starts clean."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import importlib
        import services.api.app as app_module
        importlib.reload(app_module)
        app_module._store = pg_store
        import services.api.teams_session_store as tss
        tss.reset_store()
        yield app_module
    import importlib
    import services.api.app as app_module
    importlib.reload(app_module)


class TestGetWorkflowResolvesRecordingBinding:
    """GET /workflows/{id} on the EXACT wf_fc501dcd01c5 shape (published with the
    rec_pending sentinel) resolves the served definition via activated_by_session → the
    teams session's team_proposal → the skill's real config_draft.recording_id, so
    pending_recordings becomes [] (no false 'cần dạy')."""

    def _client(self, app_mod, username="finance.lead"):
        from fastapi.testclient import TestClient
        c = TestClient(app_mod.app)
        tok = c.post("/auth/login", json={"username": username, "password": "demo"}).json()["access_token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        return c

    def test_get_workflow_resolves_and_clears_pending(self, app_mod):
        client = self._client(app_mod)
        # Publish the workflow with the PENDING sentinel (the live broken shape).
        resp = client.post("/workflows", json={
            "name": "FS_L_DSTax_Bi_L2", "domain": "finance",
            "definition": _published_definition(),
        })
        assert resp.status_code == 200, resp.text
        wf_id = resp.json()["id"]

        # Before linking a taught session: the op is pending → false "cần dạy".
        before = client.get(f"/workflows/{wf_id}").json()
        assert before["pending_recordings"] == [{
            "step_id": "skill_fetch", "skill_id": "skill_fetch",
            "recording_id": _PENDING_RID,
        }]

        # Seed a teams session whose proposal skill carries the REAL recording, and
        # link the workflow row to it via activated_by_session (the deterministic link).
        store = app_mod.get_store()
        from services.api.teams_session_store import get_teams_session_store
        sess_store = get_teams_session_store()
        session_id = sess_store.create_session("fptshop", owner="finance.lead")
        sess_store.update(session_id, team_proposal=_proposal())
        with store._conn() as c:
            store._exec(
                c, "UPDATE workflows SET activated_by_session=%s WHERE id=%s",
                (session_id, wf_id))

        # After: the read path resolves the served definition → NO pending recording,
        # and the served body is consistent (the definition carries the real id).
        after = client.get(f"/workflows/{wf_id}").json()
        assert after["pending_recordings"] == []
        served_op = after["definition"]["steps"][0]["config"]["skill_spec"][
            "operations"][0]
        assert served_op["params"]["recording_id"] == _REAL_RID

        # HEAL-PERSIST: the RUN path (start_run + the Temporal worker) re-loads
        # definition_json from the ROW — and the replay activity SKIPS a pending op.
        # The resolving GET must therefore converge the stored row to the real id,
        # else the banner clears but a run still replays the sentinel and fails.
        import json as _json
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT definition_json FROM workflows WHERE id=%s", (wf_id,))
        stored = dict(row)["definition_json"]
        if isinstance(stored, str):
            stored = _json.loads(stored)
        stored_op = stored["steps"][0]["config"]["skill_spec"]["operations"][0]
        assert stored_op["params"]["recording_id"] == _REAL_RID

    def test_get_workflow_hydrates_binding_from_skills_config_json(self, app_mod):
        """REAL shape (wf_fc501dcd01c5): the session's team_proposal snapshot has an EMPTY
        config_draft — a recording taught AFTER propose is written to skills.config_json, NOT
        back into the snapshot. get_workflow must HYDRATE the binding from skills.config_json
        before resolving, else an already-published workflow stays falsely 'cần dạy'. (The
        earlier fixture pre-populated config_draft, so it never exercised this path.)"""
        client = self._client(app_mod)
        wf_id = client.post("/workflows", json={
            "name": "FS_HydrateFromWorkers", "domain": "finance",
            "definition": _published_definition(),
        }).json()["id"]
        store = app_mod.get_store()
        import json as _json
        # The authoritative binding lives ONLY in workers.config_json (taught
        # post-propose via PUT /workers/{id}/config, read back by
        # routes_teams_drafts._hydrate_recording_bindings). UPSERT config_json so the
        # binding lands even if the canonical roster already seeded 'skill_fetch' at app
        # boot; leave display_name='' (exempt from the partial uq_workers_display_name_ci
        # index) so a new insert can't clash with a roster name.
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO workers (worker_id, config_json, status, tenant_id) "
                "VALUES (%s, %s, 'active', 'frt') "
                "ON CONFLICT (worker_id) DO UPDATE SET config_json = EXCLUDED.config_json",
                ("skill_fetch", _json.dumps(
                    {"recording_id": _REAL_RID, "access_method": "browser_recording"})))
        # The proposal SNAPSHOT carries an EMPTY config_draft (recording_id=None).
        from services.api.teams_session_store import get_teams_session_store
        sess_store = get_teams_session_store()
        session_id = sess_store.create_session("fptshop", owner="finance.lead")
        sess_store.update(session_id, team_proposal=_proposal(recording_id=None))
        with store._conn() as c:
            store._exec(c, "UPDATE workflows SET activated_by_session=%s WHERE id=%s",
                        (session_id, wf_id))
        after = client.get(f"/workflows/{wf_id}").json()
        assert after["pending_recordings"] == [], after.get("pending_recordings")
        served_op = after["definition"]["steps"][0]["config"]["skill_spec"]["operations"][0]
        assert served_op["params"]["recording_id"] == _REAL_RID

    def test_get_workflow_foreign_tenant_session_stays_pending(self, app_mod):
        """SECURITY: the activated_by_session lookup is TENANT-SCOPED — a workflow row
        pointing at ANOTHER tenant's session (corruption/foreign pointer) must NOT read
        that session: the op stays pending, get_workflow still serves 200."""
        client = self._client(app_mod)  # finance.lead → chain "fptshop"
        resp = client.post("/workflows", json={
            "name": "FS_ForeignSession", "domain": "finance",
            "definition": _published_definition(),
        })
        wf_id = resp.json()["id"]

        # The session lives under ANOTHER tenant (long_chau) yet carries a real
        # taught recording — the read path must NOT resolve through it.
        store = app_mod.get_store()
        from services.api.teams_session_store import get_teams_session_store
        sess_store = get_teams_session_store()
        session_id = sess_store.create_session("long_chau", owner="lc.lead")
        sess_store.update(session_id, team_proposal=_proposal())
        with store._conn() as c:
            store._exec(
                c, "UPDATE workflows SET activated_by_session=%s WHERE id=%s",
                (session_id, wf_id))

        body = client.get(f"/workflows/{wf_id}")
        assert body.status_code == 200  # fail-open: foreign session never breaks GET
        assert body.json()["pending_recordings"] == [{
            "step_id": "skill_fetch", "skill_id": "skill_fetch",
            "recording_id": _PENDING_RID,
        }]

    def test_get_workflow_no_session_stays_pending(self, app_mod):
        """A published workflow with NO activated_by_session (or an untaught proposal)
        keeps its pending op — fail-open, no false resolution."""
        client = self._client(app_mod)
        resp = client.post("/workflows", json={
            "name": "FS_Unlinked", "domain": "finance",
            "definition": _published_definition(),
        })
        wf_id = resp.json()["id"]
        body = client.get(f"/workflows/{wf_id}").json()
        assert body["pending_recordings"] == [{
            "step_id": "skill_fetch", "skill_id": "skill_fetch",
            "recording_id": _PENDING_RID,
        }]
