"""R-2 graceful recording state-loss on the live /stream WebSocket.

Spec: docs/specs/browser-pool-preprod-enable.html §D-2.

The live capture state lives in the in-process ``_active_recordings`` dict
(``routes_recording.py``). It is LOST when the api restarts. A local miss is
therefore ambiguous: the recording may never have existed, OR it was live before
a restart and its pooled browser context is now gone (the Playwright run-server
closes the context when the api connection drops — it cannot be re-attached, so
resume is impossible). The WS must disambiguate via the PG live registry:

* local miss + tenant-scoped registry row, heartbeat STALE → close ``4010`` (FE
  re-record banner) and GC the orphan registry row (genuine lost-on-restart);
* local miss + tenant-scoped registry row, heartbeat FRESH → close ``4012`` (soft
  "retry on another replica") and KEEP the row (P2-C over-delete guard — at api
  replicas>1 a fresh row is a session live on another pod, not a lost one);
* local miss + no registry row              → close ``4004`` (unchanged 404);
* in-process hit + tenant mismatch          → close ``4003`` (unchanged tenant gate);
* bad token                                 → close ``4001`` (unchanged auth).

The 4010 / cross-tenant-registry cases need real Postgres (the live store is PG
SQL). They are skipped on the fast SQLite suite. The 4004/4003/4001 cases run on
SQLite too — on SQLite the live table does not exist, so the registry lookup
raises and the handler fail-safe degrades to the unchanged 4004 (also asserted).
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from starlette.websockets import WebSocketDisconnect

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL", "")
needs_pg = pytest.mark.skipif(
    not _PG_URL.startswith("postgres"),
    reason="requires Postgres (set AGENTOPS_TEST_PG_URL) — live registry is PG SQL",
)


def _close_code(client, url: str) -> int | str:
    """Open the WS, expect the server to accept-then-close, return the close code."""
    try:
        with client.websocket_connect(url) as ws:
            ws.receive_text()
        return "NO_CLOSE"
    except WebSocketDisconnect as exc:
        return exc.code


@pytest.fixture
def app_client(pg_store):
    """Boot the real app on the PG fidelity lane so auth + RBAC + tenant
    resolution are wired, exactly like the other recording tests. ``finance.lead``
    → tenant ``fptshop``.

    PG-only sweep (Stage 3): the app singleton is rebound to ``pg_store`` (a real
    ``PgStore`` on an isolated cloned cluster-PG DB with the FULL schema migrated,
    incl. ``recording_sessions_live``). The ``@needs_pg`` cases below take the SAME
    ``pg_store`` (fixtures are per-test cached) and point the registry lookup at it
    via ``routes._get_store``; the local-miss cases hit the empty live table → the
    unchanged 4004."""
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
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        from services.api import routes_recording
        routes_recording._vault_instance = None
        routes_recording._active_recordings.clear()
        # Some tests reassign routes_recording._get_store to a PG-backed store for
        # the registry fallback. Snapshot + restore so it never bleeds into other
        # tests in the same process (they'd otherwise hit the wrong DB).
        _orig_get_store = routes_recording._get_store
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        token = resp.json().get("access_token", "")
        try:
            yield {
                "client": c,
                "token": token,
                "routes": routes_recording,
            }
        finally:
            routes_recording._get_store = _orig_get_store
            routes_recording._active_recordings.clear()


# NOTE: the ``pg_store`` fixture used by the @needs_pg tests below is the SHARED
# conftest fixture — a real ``PgStore`` on an isolated cloned-cluster DB with the
# FULL schema migrated (``recording_sessions_live`` included). It replaces the old
# hand-rolled ``PgStore.__new__`` fixture that bypassed ``__init__`` and created
# only the live table on the SHARED cluster DB. The clone is empty + tenant-isolated
# per test, so no manual DELETE-cleanup is needed.


def _ws_url(token: str, worker_id: str, recording_id: str) -> str:
    """Stream URL authenticated the ONLY way the WS accepts (TD-0148): a scoped ticket
    minted for the caller's principal (``token``). ``"garbage"`` yields a forged ticket."""
    if token == "garbage":
        return f"/skills/{worker_id}/recordings/{recording_id}/stream?ticket=garbage"
    from services.api._recording_shared import ws_authenticate
    from services.api._ws_ticket import mint_ws_ticket

    principal = ws_authenticate(token, allowed_roles=())
    ticket = mint_ws_ticket(principal, scope=f"rec:{worker_id}:{recording_id}")
    return f"/skills/{worker_id}/recordings/{recording_id}/stream?ticket={ticket}"


# ── Cases that don't depend on a registry row (run on the PG lane) ───────────
# On the PG fidelity lane the live table is PRESENT but EMPTY, so a local miss is
# a genuine "no row" → unchanged 4004; the in-process-hit and bad-token cases
# short-circuit before the registry lookup entirely.

def test_miss_without_registry_row_closes_4004(app_client):
    """A local miss with no registry row → unchanged 404 (close 4004). On the PG
    lane the live table is present but empty, so the registry lookup returns None
    and the handler closes 4004 (identical to the SQLite-absent-table behaviour)."""
    code = _close_code(app_client["client"],
                       _ws_url(app_client["token"], "an_x", "rec_never_existed"))
    assert code == 4004, code


def test_in_process_hit_tenant_mismatch_closes_4003(app_client):
    """An in-process hit owned by another tenant → unchanged tenant gate (4003)."""
    routes = app_client["routes"]
    # Keys mirror the PRODUCER (routes_recording start handler writes skill_id +
    # route_key); the /stream handler scopes on route_key/skill_id against the path id.
    routes._active_recordings["rec_other"] = {
        "session": object(), "recorder": object(),
        "skill_id": "an_x", "route_key": "an_x",
        "tenant_id": "other_tenant", "session_ref": None,
    }
    code = _close_code(app_client["client"],
                       _ws_url(app_client["token"], "an_x", "rec_other"))
    assert code == 4003, code


def test_bad_token_closes_4001(app_client):
    """Auth gate is untouched — a garbage token still closes 4001."""
    routes = app_client["routes"]
    routes._active_recordings["rec_auth"] = {
        "session": object(), "recorder": object(),
        "worker_id": "an_x", "tenant_id": "fptshop", "session_ref": None,
    }
    code = _close_code(app_client["client"], _ws_url("garbage", "an_x", "rec_auth"))
    assert code == 4001, code


# ── TD-0148: recording stream ticket (mint endpoint + WS accept precedence) ──
# These run on the PG lane (via app_client) with an EMPTY live table, so a valid
# ticket that PASSES auth reaches the unchanged not-found close (4004) — which is
# exactly what distinguishes "auth passed" (4004) from "auth rejected" (4001).


def _ws_ticket_url(ticket: str, worker_id: str, recording_id: str) -> str:
    return f"/skills/{worker_id}/recordings/{recording_id}/stream?ticket={ticket}"


def test_mint_stream_ticket_and_ws_accepts_it(app_client):
    """POST /skills/{a}/recordings/{r}/stream-ticket (authed via header) mints a
    scoped ticket; the /stream WS accepts it — auth PASSES, so a local miss reaches
    the unchanged not-found close (4004), NOT the 4001 auth close. Also traces the
    ticket E2E: verify at the exact scope yields the caller principal."""
    from services.api._ws_ticket import verify_ws_ticket

    client = app_client["client"]
    token = app_client["token"]
    resp = client.post(
        "/skills/an_x/recordings/rec_mint/stream-ticket",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["expires_in"] == 60
    ticket = body["ticket"]
    # Boundary trace: the minted ticket round-trips to the caller principal.
    pr = verify_ws_ticket(ticket, scope="rec:an_x:rec_mint")
    assert pr is not None and pr.username == "finance.lead"

    # Valid ticket → auth passes → no active recording → 4004 (proves NOT 4001).
    code = _close_code(client, _ws_ticket_url(ticket, "an_x", "rec_mint"))
    assert code == 4004, code


def test_ws_garbage_ticket_closes_4001(app_client):
    """A malformed/forged ``?ticket=`` is unauthorized → 4001 (auth gate untouched)."""
    code = _close_code(
        app_client["client"], _ws_ticket_url("garbage-ticket", "an_x", "rec_g")
    )
    assert code == 4001, code


def test_ws_valid_jwt_in_query_is_refused_4001(app_client):
    """TD-0148 close-out: a VALID login JWT as ``?token=`` is not a WS credential any
    more — closed 4001 (it used to authenticate and reach the 4004 lookup)."""
    url = f"/skills/an_x/recordings/rec_tok/stream?token={app_client['token']}"
    assert _close_code(app_client["client"], url) == 4001


def test_mint_stream_ticket_requires_auth(app_client):
    """The mint endpoint is authed via the bearer HEADER: no token → 401/403."""
    resp = app_client["client"].post("/skills/an_x/recordings/rec_u/stream-ticket")
    assert resp.status_code in (401, 403), resp.status_code


# ── Postgres-backed cases (real live registry) ───────────────────────────────

def _backdate(store, recording_id: str, secs: int) -> None:
    """Push a live row's heartbeat ``secs`` into the past (simulate a long-dead
    session whose owning api pod went away before any other pod could heartbeat)."""
    with store._conn() as con:
        store._exec(con,
            "UPDATE recording_sessions_live "
            "SET last_seen_at = now() - make_interval(secs => ?) WHERE recording_id = ?",
            (secs, recording_id))


@needs_pg
def test_miss_with_stale_registry_row_closes_4010_and_gcs_orphan(app_client, pg_store):
    """P2-C over-delete guard — the REAP half. A local miss WITH a tenant-scoped
    registry row whose heartbeat is STALE (older than the idle window) = a session
    that existed before an api restart and is genuinely lost (no other replica is
    heartbeating it). The WS must close 4010 (FE re-record contract) AND GC the
    orphan registry row so it stops counting against the per-tenant cap."""
    from services.runtime import recording_live_store as live
    from services.api.config import settings
    routes = app_client["routes"]
    routes._get_store = lambda: pg_store  # registry lookup hits the PG live table

    rid = "rec_orphaned"
    live.register(pg_store, recording_id=rid, session_id="s1", skill_id="an_x",
                  tenant_id="fptshop", owner="finance.lead", kind="record")
    # Backdate well past the idle window so the row reads STALE (truly lost).
    idle = int(getattr(settings, "recording_idle_timeout_seconds", 600) or 600)
    _backdate(pg_store, rid, idle + 9999)
    assert live.get(pg_store, rid, tenant_id="fptshop") is not None  # precondition

    code = _close_code(app_client["client"], _ws_url(app_client["token"], "an_x", rid))
    assert code == 4010, code
    # Orphan row GC'd by the handler.
    assert live.get(pg_store, rid, tenant_id="fptshop") is None


@needs_pg
def test_miss_with_fresh_registry_row_closes_4012_and_keeps_row(app_client, pg_store):
    """P2-C over-delete guard — the PRESERVE half (latent at api replicas>1). A local
    miss on THIS pod with a tenant-scoped registry row whose heartbeat is FRESH means
    the session is live on ANOTHER api replica (which keeps last_seen_at current). The
    WS must NOT delete the row (that would orphan a healthy session) — it returns the
    soft 4012 'retry on another replica' and leaves the row intact so the reconnect can
    land on / re-read the owning replica's still-live session."""
    from services.runtime import recording_live_store as live
    routes = app_client["routes"]
    routes._get_store = lambda: pg_store

    rid = "rec_live_elsewhere"
    # Just-registered ⇒ last_seen_at = now() ⇒ fresh (this is what a session live on
    # another pod looks like to a pod that missed it locally).
    live.register(pg_store, recording_id=rid, session_id="s9", skill_id="an_x",
                  tenant_id="fptshop", owner="finance.lead", kind="record")
    assert live.get(pg_store, rid, tenant_id="fptshop") is not None  # precondition

    code = _close_code(app_client["client"], _ws_url(app_client["token"], "an_x", rid))
    assert code == 4012, code
    # CRITICAL: the healthy row on the other replica was NOT deleted.
    assert live.get(pg_store, rid, tenant_id="fptshop") is not None


@needs_pg
def test_miss_with_cross_tenant_registry_row_closes_4004(app_client, pg_store):
    """The registry fallback is tenant-scoped: a row owned by ANOTHER tenant must
    NOT leak its existence (no 4010) — the caller gets the plain 4004, and the
    other tenant's row is NOT GC'd by this caller."""
    from services.runtime import recording_live_store as live
    routes = app_client["routes"]
    routes._get_store = lambda: pg_store

    rid = "rec_cross_tenant"
    live.register(pg_store, recording_id=rid, session_id="s2", skill_id="an_x",
                  tenant_id="other_tenant", owner="someone.else", kind="record")

    code = _close_code(app_client["client"], _ws_url(app_client["token"], "an_x", rid))
    assert code == 4004, code
    # The other tenant's row survives — only the owner's own orphan is swept.
    assert live.get(pg_store, rid, tenant_id="other_tenant") is not None


@needs_pg
def test_miss_without_row_closes_4004_on_pg(app_client, pg_store):
    """Same 4004 as the SQLite case but proven against the real (empty) PG table —
    a genuine miss with the live table present returns None → 4004."""
    routes = app_client["routes"]
    routes._get_store = lambda: pg_store
    code = _close_code(app_client["client"],
                       _ws_url(app_client["token"], "an_x", "rec_absent_pg"))
    assert code == 4004, code
