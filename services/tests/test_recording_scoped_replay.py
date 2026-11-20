"""Replay authority + login session scoped to the RECORDING (spec recording-screenshot-evidence
R-11 / T-9, B 2026-11-12).

The library skill ``web_capture_by_recording@1.0.0`` keeps ``skill_spec.skill_id =
"web_capture_by_recording"`` in a workflow; its recordings hang off a tenant ``skills`` row
(the library row ``web_capture_by_recording.<tenant>`` when taught in Recording Studio).

  (a) a library step replays the recording its usage names, reading the login as the
      recording's owner (the worker the session was bound to at capture);
  (b) two usages of that skill in ONE workflow (two portals, two sessions) each replay with
      their own recording's session — at run start and at dispatch;
  (c) a recording of another tenant, or one the running step does not name, is refused
      with a reason (non-retryable), before any session read;
  (d) self-taught skills keep their behaviour (covered by the existing suites, listed in the
      stage handoff).

The real resolver / activity / BrowserWorker code runs on a fake store that answers the exact
SQL shapes those modules send (no PG, browser, MinIO or API); the real-SQL variant is the
``pg_store`` test at the end.
"""
from __future__ import annotations

import asyncio
import contextlib
import json

import pytest

from services.runtime.activities import recording_fetch as rf
from services.runtime.recording_authority import (
    RecordingNotAuthorizedError, authorize_recording_replay, recording_usages,
)

TENANT, OTHER, RUNNER = "fptshop", "long_chau", "nv.mau"
LIB = "web_capture_by_recording"
LIB_ROW = f"{LIB}.{TENANT}"
REC_A, REC_B = "rec_promo_1", "rec_outbound_1"
SESS_A, SESS_B = "sess_promo", "sess_outbound"
STEPS = [{"seq": 0, "action": "navigate", "url": "https://portal.example/x"},
         {"seq": 1, "action": "screenshot", "name": "grid"}]


def _library_spec(recording_id: str) -> dict:
    """The spec a ``skill_ref`` step embeds (``skill_library.resolve_step`` → apply_params)."""
    from services.runtime.workforce_seed import load_pack
    from services.runtime.workforce_seed.skill_library import apply_params

    entry = next(e for e in load_pack("library-report")["skills"]
                 if e["skill_id"] == LIB and e["version"] == "1.0.0")
    return apply_params(entry["spec"], {"recording_id": recording_id}, "step")


def _definition() -> dict:
    return {"steps": [
        {"id": "s43_promotion", "type": "ai_generated",
         "config": {"skill_spec": _library_spec(REC_A)}},
        {"id": "s45_outbound", "type": "ai_generated",
         "config": {"skill_spec": _library_spec(REC_B)}},
    ]}


class _Store:
    """Answers the SQL that recording_authority / the resolver / recording_fetch /
    BrowserWorker send, from in-memory rows."""

    def __init__(self, recordings: dict, sessions: dict, *, own_pick: str | None = None):
        self.recordings, self.sessions, self.own_pick = recordings, sessions, own_pick
        self.sql: list[str] = []

    @contextlib.contextmanager
    def _conn(self):
        yield None

    def _rec(self, rid, tenant, owner=None):
        row = self.recordings.get(rid)
        ok = row and row["tenant"] == tenant and (owner is None or row["owner"] == owner)
        return row if ok else None

    def _fetchall(self, conn, sql, params):
        self.sql.append(sql)
        assert "FROM skill_recordings ar LEFT JOIN sessions s" in sql, sql
        ids, tenant = params
        out = []
        for rid in ids:
            row = self._rec(rid, tenant)
            if row:
                sess = self.sessions.get(row["session_ref"])
                live = sess is not None and not sess.get("revoked")
                out.append({"id": rid, "owner": row["owner"],
                            "session_ref": row["session_ref"] if live else None})
        return out

    def _fetchone(self, conn, sql, params):
        self.sql.append(sql)
        if "session_phase_end" in sql:  # BrowserWorker._fetch_via_recording
            assert "AND skill_id=%s" in sql, sql  # login identity = the recording's owner
            row = self._rec(*params)
            return {"recorded_steps": json.dumps(STEPS), "session_phase_end": 0} if row else None
        if "dynamic_param_config" in sql:  # recording_fetch._resolved_recording_params
            row = self._rec(*params)
            return {"dynamic_param_config": [], "recorded_steps": STEPS} if row else None
        if "COALESCE(b.service_eligible, FALSE) AS service_eligible" in sql:  # BYOT meta
            _worker, key, tenant = params
            sess = self.sessions.get(key)
            if not sess or sess.get("tenant", TENANT) != tenant:
                return None
            return {"actor": sess["actor"], "source_system": sess.get("portal"),
                    "entity": None, "service_eligible": False}
        if sql.startswith("SELECT s.key FROM sessions s"):  # BYOT: the runner's own pick
            return {"key": self.own_pick} if self.own_pick else None
        raise AssertionError(f"unexpected SQL: {sql}")


def _store(**kw) -> _Store:
    return _Store(
        {REC_A: {"owner": LIB_ROW, "tenant": TENANT, "session_ref": SESS_A},
         REC_B: {"owner": LIB_ROW, "tenant": TENANT, "session_ref": SESS_B},
         "rec_foreign": {"owner": "skill_x", "tenant": OTHER, "session_ref": "sess_x"}},
        {SESS_A: {"actor": RUNNER, "portal": "web_promotion"},
         SESS_B: {"actor": RUNNER, "portal": "outbound"},
         "sess_x": {"actor": RUNNER, "portal": "web_promotion", "tenant": OTHER}},
        **kw)


def _wire_worker(monkeypatch, store, reads: list):
    """The REAL activity + BrowserWorker; only the browser / API edges are faked."""
    import playwright.async_api as pw_api

    import services.runtime.browser_pool_client as pool
    import services.runtime.browser_worker as bw
    import services.runtime.replay_engine as engine
    import services.runtime.runtime_session_client as rsc
    from services.runtime.replay_engine import ReplayResult

    def fetch_session(session_key, worker_id, chain=None, on_behalf_of=None):
        reads.append((session_key, worker_id, chain, on_behalf_of))
        return {"storage_state": {"cookies": [], "origins": []}}

    class _Page:
        async def screenshot(self, **kw):
            return b"png"

    class _Context:
        async def new_page(self):
            return _Page()

    class _Browser:
        async def new_context(self, **kw):
            return _Context()

        async def close(self):
            pass

    async def acquire(p, **kw):
        return _Browser(), False

    @contextlib.asynccontextmanager
    async def fake_playwright():
        yield object()

    async def fake_replay(page, steps, **kw):
        ref = f"minio://agentos/tenants/{TENANT}/runs/run_1/browser/abcabcabcabc-grid.png"
        return ReplayResult(status="success", steps_completed=2, total_steps=2, screenshots=[
            {"name": "grid", "filename": "grid.png", "ref": ref, "size_bytes": 10,
             "sha256": "a" * 64}])

    monkeypatch.setattr(rsc, "fetch_session", fetch_session)
    monkeypatch.setattr(pw_api, "async_playwright", fake_playwright)
    monkeypatch.setattr(pool, "acquire_browser", acquire)
    monkeypatch.setattr(engine, "replay", fake_replay)
    monkeypatch.setattr(bw._MinIOArtifactWriter, "_client", lambda self: None)
    real_activity = rf.fetch_via_recording

    async def activity(ctx, **kw):
        return await real_activity(ctx, **kw, _worker=bw.BrowserWorker(vault=None, store=store))

    monkeypatch.setattr(rf, "fetch_via_recording", activity)


def _run_step(store, spec, worker_map):
    inputs = {"_session_worker_map": dict(worker_map), "_run_chain": TENANT,
              "initiator": RUNNER}
    return asyncio.run(rf.resolve_browser_recording_fetch_data(
        spec, {}, run_id="run_1", task_id="capture", inputs=inputs, store=store))


# ── (a) a library step replays the recording its usage names ────────────────

def test_a_library_step_replays_its_bound_recording(monkeypatch):
    """Red with the old rule: the recording was loaded ``WHERE skill_id = worker_id`` with
    worker = "web_capture_by_recording" (never a ``skills.id``) ⇒ "not found"."""
    store, reads = _store(), []
    _wire_worker(monkeypatch, store, reads)
    out = _run_step(store, _library_spec(REC_A), {SESS_A: LIB_ROW})
    assert out["fetch_data"]["capture"]["name"].tolist() == ["grid"]
    # the login is read AS the recording's owner, for the person the run acts for
    assert reads == [(SESS_A, LIB_ROW, TENANT, RUNNER)]


# ── (b) two usages, two portals, two sessions ───────────────────────────────

def test_run_start_maps_each_usage_to_its_own_recordings_session():
    """Red with the worker-keyed resolver: both steps carry skill_id
    "web_capture_by_recording" ⇒ ONE recording per worker ⇒ one session in the map."""
    from services.runtime.session_preflight import browser_recording_bindings

    assert recording_usages(_definition()) == [(LIB, REC_A), (LIB, REC_B)]
    out = browser_recording_bindings(_store(), _definition(), TENANT, workflow_id="wf_inc")
    assert out == {SESS_A: LIB_ROW, SESS_B: LIB_ROW}


def test_each_usage_replays_with_its_own_session_at_dispatch(monkeypatch):
    """Both sessions are bound to the SAME worker (the library row) in the run-start map —
    a worker-keyed reverse lookup hands both steps the same login (red when reverted)."""
    from services.runtime.session_preflight import browser_recording_bindings

    store, reads = _store(), []
    run_map = browser_recording_bindings(store, _definition(), TENANT)
    _wire_worker(monkeypatch, store, reads)
    for step in _definition()["steps"]:
        _run_step(store, step["config"]["skill_spec"], run_map)
    assert [r[0] for r in reads] == [SESS_A, SESS_B]
    assert {r[1] for r in reads} == {LIB_ROW}


def test_a_library_usage_without_its_own_session_never_borrows_the_other_one():
    """REC_B's session is revoked: the step fails loud (bind CTA) instead of replaying
    the Web Promotion login on Outbound through the worker-keyed fallback."""
    from services.runtime.operations.base import SessionNotBoundError

    store = _store()
    store.sessions[SESS_B]["revoked"] = True
    with pytest.raises(SessionNotBoundError, match="no bound login session") as caught:
        _run_step(store, _library_spec(REC_B), {SESS_A: LIB_ROW})
    assert caught.value.worker_id == LIB_ROW and caught.value.recording_id == REC_B


def test_byot_substitution_for_a_library_usage_stays_on_its_portal():
    """BYOT (#490) swaps the teacher's login for the runner's own — for a worker shared by
    several usages only on the mapped session's portal. Unknown portal ⇒ keep the mapped
    key (the vault then refuses ⇒ ``awaiting_login``), never "the newest of any portal"."""
    from services.runtime.session_binding_resolver import runner_session_for_worker

    store = _store(own_pick="sess_runner_other_portal")
    store.sessions[SESS_A].update(actor="teacher", portal=None)
    pick = dict(worker_id=LIB_ROW, tenant_id=TENANT, on_behalf_of=RUNNER, mapped_key=SESS_A)
    assert runner_session_for_worker(store, **pick) == "sess_runner_other_portal"  # legacy
    assert runner_session_for_worker(store, **pick, same_portal_only=True) == SESS_A


# ── (c) refused, with a reason, before any session read ─────────────────────

def test_a_recording_of_another_tenant_is_refused(monkeypatch):
    from services.runtime.workflow import _is_deterministic_spec_error

    store, reads = _store(), []
    _wire_worker(monkeypatch, store, reads)
    with pytest.raises(RecordingNotAuthorizedError, match="does not belong to the run's "
                                                          "tenant") as caught:
        _run_step(store, _library_spec("rec_foreign"), {"sess_x": "skill_x"})
    assert caught.value.recording_id == "rec_foreign"
    assert _is_deterministic_spec_error(caught.value)  # non_retryable, like SessionNotBound
    assert reads == []  # no login was read


def test_a_recording_the_running_step_does_not_name_is_refused():
    spec = _library_spec(REC_A)
    with pytest.raises(RecordingNotAuthorizedError, match="not named by the running step"):
        authorize_recording_replay(_store(), recording_id=REC_B, tenant_id=TENANT,
                                   skill_spec=spec)
    grant = authorize_recording_replay(_store(), recording_id=REC_A, tenant_id=TENANT,
                                       skill_spec=spec)
    assert (grant.worker_id, grant.session_ref, grant.self_owned) == (LIB_ROW, SESS_A, False)


def test_the_worker_loads_a_recording_only_inside_the_runs_tenant():
    """BrowserWorker's load is tenant-scoped AND owner-scoped (login identity = owner)."""
    from services.runtime.browser_worker import BrowserWorker, FetchJob

    job = FetchJob(job_id="j", url="", auth_key="sess_x", extract={}, tenant_id=TENANT,
                   access_method="browser_recording", recording_id="rec_foreign",
                   worker_id="skill_x")
    worker = BrowserWorker(vault=None, store=_store())
    with pytest.raises(RuntimeError, match="not found for the run's tenant"):
        asyncio.run(worker._fetch_via_recording(job, {}, "corr"))


def test_a_direct_replay_step_cannot_pair_a_recording_with_another_workers_login(monkeypatch):
    """Pass 2 (P1): the DSL activity ``fetch_via_recording`` names ``session_key`` +
    ``recording_id`` itself and never passes ``authorize_recording_replay``. The job's
    worker is the session's run-start worker; the load must refuse a recording that worker
    does not own — else any same-tenant recording replays on that login (red when the
    load is tenant-only)."""
    store, reads = _store(), []
    store.recordings["rec_other_skill"] = {"owner": "skill_other", "tenant": TENANT,
                                           "session_ref": SESS_A}
    _wire_worker(monkeypatch, store, reads)
    ctx = {"run_id": "run_1", "inputs": {"_session_worker_map": {SESS_A: LIB_ROW},
                                         "_run_chain": TENANT, "initiator": RUNNER}}
    with pytest.raises(RuntimeError, match="not found for the run's tenant"):
        asyncio.run(rf.fetch_via_recording(ctx, session_key=SESS_A,
                                           recording_id="rec_other_skill"))
    asyncio.run(rf.fetch_via_recording(ctx, session_key=SESS_A, recording_id=REC_A))  # owned


def test_a_self_taught_skill_keeps_its_identity_and_fallback():
    """(d) owner == running skill ⇒ worker id unchanged and the worker-keyed run-start
    session still applies when the recording has no live session of its own."""
    store = _Store({"rec_self": {"owner": "skill_self", "tenant": TENANT,
                                 "session_ref": None}}, {})
    spec = {"skill_id": "skill_self", "operations": [{"id": "op", "kind": "fetch", "params": {
        "source": "recording", "access_method": "browser_recording",
        "recording_id": "rec_self"}}]}
    grant = authorize_recording_replay(store, recording_id="rec_self", tenant_id=TENANT,
                                       skill_spec=spec)
    assert (grant.worker_id, grant.session_ref, grant.self_owned) == ("skill_self", None, True)
    ctx = {"inputs": {"_session_worker_map": {"sess_bound": "skill_self"}}}
    assert rf._recording_session_key(ctx, grant) == "sess_bound"


# ── real SQL (PG harness — scripts/test-eks.sh) ─────────────────────────────

def test_recording_scoped_bindings_on_postgres(pg_store):
    """The same two-usage definition against real ``skill_recordings`` / ``sessions`` rows:
    the library-row owner (FK to ``skills``), two versions of it (UNIQUE(skill_id, version)
    is not hit — Recording Studio numbers per owner), a foreign-tenant recording refused."""
    from services.runtime.session_preflight import browser_recording_bindings

    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO skills (id, tenant_id, skill_type, name) "
                          "VALUES (?,?,'fetch',?)", (LIB_ROW, TENANT, LIB))
        for key in (SESS_A, SESS_B):
            pg_store._exec(c, "INSERT INTO sessions (key, encrypted, actor, tenant_id) "
                              "VALUES (?,?,?,?)", (key, b"x", RUNNER, TENANT))
        for version, (rid, key) in enumerate(((REC_A, SESS_A), (REC_B, SESS_B)), start=1):
            pg_store._exec(c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, "
                              "version, recorded_steps, recorded_by, session_ref) "
                              "VALUES (?,?,?,?,'[]',?,?)",
                           (rid, LIB_ROW, TENANT, version, RUNNER, key))
    assert browser_recording_bindings(pg_store, _definition(), TENANT) == {
        SESS_A: LIB_ROW, SESS_B: LIB_ROW}
    grant = authorize_recording_replay(pg_store, recording_id=REC_B, tenant_id=TENANT,
                                       skill_spec=_library_spec(REC_B))
    assert (grant.worker_id, grant.session_ref) == (LIB_ROW, SESS_B)
    with pytest.raises(RecordingNotAuthorizedError, match="does not belong"):
        authorize_recording_replay(pg_store, recording_id=REC_B, tenant_id=OTHER,
                                   skill_spec=_library_spec(REC_B))
