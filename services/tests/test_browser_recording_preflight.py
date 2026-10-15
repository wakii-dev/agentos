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
