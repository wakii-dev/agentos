"""Unit tests for the browser-recording run-start session wiring
(``session_preflight.browser_recording_worker_ids`` + ``browser_recording_bindings``).

These two helpers make a browser-download team (usecase6) one-click: the fetch worker
authenticates by replaying a TAUGHT recording whose login session was bound at CAPTURE,
so it is intentionally absent from ``derive_required_sessions`` (no run-wizard gate). The
run still needs that capture-time binding threaded into ``_session_worker_map`` so the
replay reads the right session — that is what these helpers do.

``browser_recording_worker_ids`` is a pure definition scan (no store). For
``browser_recording_bindings`` we create the Postgres-shaped ``sessions`` +
``session_worker_binding`` tables in the SQLite test store (the migrations create them
Postgres-only) so the JOIN + tenant/revoked filters are covered deterministically; the
live Postgres path is exercised by the usecase6 end-to-end run.
"""
from __future__ import annotations

from datetime import date

from services.runtime.ai.builtin_usecase6_team import (
    USECASE6_FETCH_SKILL_ID,
    USECASE6_WORKFLOW_ID,
)
from services.runtime.ai.builtin_usecase_teams import build_team_definition
from services.runtime.ai.builtin_usecase6_team import (
    USECASE6_SKILL_SPECS,
    USECASE6_DOMAIN,
    USECASE6_FETCH_SNAPSHOTS,
    USECASE6_GRAPH,
    USECASE6_WORKFLOW_NAME,
)
from services.runtime.session_preflight import (
    browser_recording_worker_ids,
    browser_recording_bindings,
    collect_recording_session_keys,
)


def _usecase6_definition() -> dict:
    return build_team_definition(
        USECASE6_GRAPH, USECASE6_SKILL_SPECS, workflow_id=USECASE6_WORKFLOW_ID,
        name=USECASE6_WORKFLOW_NAME, domain=USECASE6_DOMAIN,
        fetch_snapshots=USECASE6_FETCH_SNAPSHOTS,
    )


# ── browser_recording_worker_ids — pure definition scan ───────────────────────

def test_detects_browser_recording_fetch_worker() -> None:
    """usecase6's fetch worker (browser_recording op) is detected; the other three
    pure-transform/report workers are not."""
    workers = browser_recording_worker_ids(_usecase6_definition())
    assert workers == {USECASE6_FETCH_SKILL_ID}


def test_ignores_non_recording_and_non_fetch_ops() -> None:
    """An upload/live fetch or a non-fetch op must NOT be flagged — only a fetch op
    with source=recording AND access_method=browser_recording counts."""
    defn = {"steps": [
        {"type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "a_upload",
            "operations": [{"kind": "fetch", "params": {"source": "upload"}}]}}},
        {"type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "a_live",
            "operations": [{"kind": "fetch", "params": {"source": "live"}}]}}},
        {"type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "a_rec_api",  # recording but NOT browser → not browser-download
            "operations": [{"kind": "fetch", "params": {
                "source": "recording", "access_method": "api"}}]}}},
        {"type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "a_transform",
            "operations": [{"kind": "transform", "params": {}}]}}},
        {"type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "a_browser",  # the only one that counts
            "operations": [{"kind": "fetch", "params": {
                "source": "recording", "access_method": "browser_recording"}}]}}},
    ]}
    assert browser_recording_worker_ids(defn) == {"a_browser"}


def test_empty_on_malformed_definition() -> None:
    assert browser_recording_worker_ids({}) == set()
    assert browser_recording_worker_ids(None) == set()
    assert browser_recording_worker_ids({"steps": [None, 7, {"config": None}]}) == set()


# ── browser_recording_bindings — store-backed JOIN/filter ────────────────────

def _bind(store, *, key: str, worker_id: str, tenant: str,
          revoked: bool = False, bound_at: str = "2026-06-10") -> None:
    """Seed a (session, binding) pair on the real-PG ``pg_store``. The
    ``sessions`` + ``session_worker_binding`` tables come from the production
    migration sequence (no hand-rolled DDL). Postgres types are enforced here:
    ``sessions.revoked`` is BOOLEAN (bind a real ``bool``, not ``0/1``),
    ``sessions.encrypted`` is BYTEA (bind ``b""``), and ``bound_at`` is TIMESTAMPTZ
    (bind a ``date``, not a text literal)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
                    "VALUES (?,?,?,?) ON CONFLICT (key) DO UPDATE SET "
                    "tenant_id=EXCLUDED.tenant_id, revoked=EXCLUDED.revoked, "
                    "encrypted=EXCLUDED.encrypted", (key, tenant, bool(revoked), b""))
        store._exec(c, "INSERT INTO session_worker_binding "
                    "(session_key, worker_id, bound_at) VALUES (?,?,?) "
                    "ON CONFLICT (session_key, worker_id) DO UPDATE SET "
                    "bound_at=EXCLUDED.bound_at",
                    (key, worker_id, date.fromisoformat(bound_at)))


def test_resolves_bound_session_for_browser_worker(pg_store) -> None:
    store = pg_store
    _bind(store, key="k_portal", worker_id=USECASE6_FETCH_SKILL_ID, tenant="fptshop")
    out = browser_recording_bindings(store, _usecase6_definition(), "fptshop")
    assert out == {"k_portal": USECASE6_FETCH_SKILL_ID}


def test_tenant_scoped_no_cross_tenant_leak(pg_store) -> None:
    """A binding seeded for another tenant must NOT resolve for this run's tenant."""
    store = pg_store
    _bind(store, key="k_lc", worker_id=USECASE6_FETCH_SKILL_ID, tenant="long_chau")
    assert browser_recording_bindings(store, _usecase6_definition(), "fptshop") == {}
    assert browser_recording_bindings(store, _usecase6_definition(), "long_chau") == {
        "k_lc": USECASE6_FETCH_SKILL_ID}


def test_revoked_session_excluded(pg_store) -> None:
    store = pg_store
    _bind(store, key="k_dead", worker_id=USECASE6_FETCH_SKILL_ID, tenant="fptshop",
          revoked=1)
    assert browser_recording_bindings(store, _usecase6_definition(), "fptshop") == {}


def test_most_recent_binding_wins(pg_store) -> None:
    store = pg_store
    _bind(store, key="k_old", worker_id=USECASE6_FETCH_SKILL_ID, tenant="fptshop",
          bound_at="2026-01-01")
    _bind(store, key="k_new", worker_id=USECASE6_FETCH_SKILL_ID, tenant="fptshop",
          bound_at="2026-06-01")
    out = browser_recording_bindings(store, _usecase6_definition(), "fptshop")
    assert out == {"k_new": USECASE6_FETCH_SKILL_ID}


def test_empty_when_no_browser_worker_in_definition(pg_store) -> None:
    """A team with no browser-recording fetch worker never touches the store."""
    plain = {"steps": [{"type": "ai_generated", "config": {"skill_spec": {
        "skill_id": "a_transform",
        "operations": [{"kind": "transform", "params": {}}]}}}]}
    # No browser-recording fetch worker → the function short-circuits BEFORE any query,
    # so it returns {} regardless of what the store contains.
    assert browser_recording_bindings(pg_store, plain, "fptshop") == {}


# ── collect_recording_session_keys — what the RUN-START liveness gate probes ──
# Found by the O-5 E2E (docs/_handoff/v3-e2e-api-done.md): this collector read
# ``skill_recordings.session_ref`` with NO join to ``sessions``, so a DANGLING ref — the
# v2→v3 ETL imports recordings but not the teach-time session rows — was handed to the
# liveness gate, which answered 409 ``SESSION_NOT_READY`` / ``recommended_action:
# "configure"``. Every recording-replay process on the cluster was unstartable, while
# ``recording_authority.recording_rows`` (the lookup that actually BINDS the session)
# already skipped it. These three pin the two readers to the same filter.

def _seed_recording(store, *, recording_id: str, worker_id: str, tenant: str,
                    session_ref: str) -> None:
    """A ``skill_recordings`` row whose ``session_ref`` may or may not resolve."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, status, tenant_id) VALUES (?, ?, 'frt') "
                    "ON CONFLICT (worker_id) DO NOTHING", (worker_id, "active"))
        store._exec(c, "INSERT INTO skills (id, tenant_id, skill_type, name) "
                    "VALUES (?, ?, 'fetch', ?) ON CONFLICT (id) DO NOTHING",
                    (worker_id, tenant, worker_id))
        store._exec(c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, "
                    "recorded_steps, recorded_at, recorded_by, status, session_ref) "
                    "VALUES (?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT (skill_id, version) DO NOTHING",
                    (recording_id, worker_id, tenant, 1, store._json([]), store._now(),
                     "test", "draft", session_ref))


def _recording_defn(recording_id: str, skill_id: str) -> dict:
    return {"steps": [{"type": "ai_generated", "config": {"skill_spec": {
        "skill_id": skill_id,
        "operations": [{"kind": "fetch", "params": {
            "source": "recording", "access_method": "browser_recording",
            "recording_id": recording_id}}]}}}]}


def test_dangling_session_ref_is_not_probed(pg_store) -> None:
    """No ``sessions`` row ⇒ the ref carries no liveness info ⇒ it must not gate the
    run. RED when the ``JOIN sessions`` is removed from the collector."""
    _seed_recording(pg_store, recording_id="rec_dangling", worker_id="a_fetch_dangle",
                    tenant="fptshop", session_ref="k_never_imported")
    assert collect_recording_session_keys(
        _recording_defn("rec_dangling", "a_fetch_dangle"), pg_store, "fptshop") == set()


def test_live_session_ref_is_still_probed(pg_store) -> None:
    """The case the gate exists for (a real teach session) must keep working."""
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
                       "VALUES (?,?,?,?) ON CONFLICT (key) DO NOTHING",
                       ("k_live_ref", "fptshop", False, b""))
    _seed_recording(pg_store, recording_id="rec_live", worker_id="a_fetch_live",
                    tenant="fptshop", session_ref="k_live_ref")
    assert collect_recording_session_keys(
        _recording_defn("rec_live", "a_fetch_live"), pg_store, "fptshop") == {"k_live_ref"}


def test_revoked_session_ref_is_not_probed(pg_store) -> None:
    """Revoked is already "gone" and the binder skips it, so the gate must too —
    otherwise a revoked teach session blocks a run the binder would have served."""
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
                       "VALUES (?,?,?,?) ON CONFLICT (key) DO NOTHING",
                       ("k_revoked_ref", "fptshop", True, b""))
    _seed_recording(pg_store, recording_id="rec_revoked", worker_id="a_fetch_revoked",
                    tenant="fptshop", session_ref="k_revoked_ref")
    assert collect_recording_session_keys(
        _recording_defn("rec_revoked", "a_fetch_revoked"), pg_store, "fptshop") == set()
