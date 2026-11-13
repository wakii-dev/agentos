"""``POST /sessions/{id}/capture`` — owner-or-admin gate (spec ``v3-stage3-unblock`` O-4 / T-5).

Board finding B-1, **red on HEAD**: capture was gated on ``sessions.manage`` + tenant only,
while every sibling write in ``routes_sessions_bindings`` ALSO required the caller to own the
row (``not p.is_admin and meta["actor"] != p.username``). A colleague in the same tenant could
therefore overwrite a teammate's stored portal credentials — and because ``vault.put`` was
called with ``actor=meta.get("actor")``, the row kept the VICTIM's name, so the overwrite was
invisible in the session list. B's answer to question 4 = **A**: "chặn — chỉ chủ phiên, hoặc
quản trị viên, được ghi đè".

What is pinned here:
  * a same-tenant non-owner is refused **before any write** (403 ``PERMISSION_DENIED``);
  * the owner's own capture is untouched (no regression on the only real caller);
  * ``platform.admin`` can still act on behalf (B: "quản trị viên vẫn làm hộ được");
  * a non-owner cannot even learn the row is revoked — the owner gate precedes the
    409 ``RESOURCE_CONFLICT`` branch (least disclosure, same ordering as the siblings);
  * the audit trail names the **caller**, not the row owner, so an on-behalf capture is
    reconstructable after the fact;
  * the 403 rule lives in exactly ONE place (``_sessions_owner``) that BOTH route modules
    import — no second copy to drift (rules.md §13.1.3).

Every test is RED when the gate is removed from ``session_capture``.
"""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

_OWNER = "finance.lead"        # fptshop, NOT an admin
_PEER = "finance.peer"         # another human in the SAME tenant (planted row owner)
_ADMIN = "admin.platform"      # platform.admin, tenant long_chau
_PEER_LC = "builder.longchau"  # another human in the ADMIN's tenant
_PORTAL = "cqt_portal"


@pytest.fixture
def capture_client(pg_store):
    """Real PG store + the in-memory vault double + dev auth.

    Same wiring as ``test_routes_sessions_runs_characterization.sessions_client`` (the
    module-local convention for session route tests), plus the store handle so the audit
    assertion can read ``audit_events`` from this test's own cloned database.
    """
    env = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault

        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        import services.api.routes_sessions as rs

        importlib.reload(app_mod)
        app_mod._store = pg_store
        rs._vault_instance = None
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            rs._vault_instance = None
            importlib.reload(app_mod)


def _headers(username: str) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _start(client, username: str) -> str:
    r = client.post("/sessions/start", json={"source_system": _PORTAL},
                    headers=_headers(username))
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


def _capture(client, username: str, session_id: str):
    return client.post(f"/sessions/{session_id}/capture",
                       json={"cookies": [{"name": "SSO", "value": "victim-cookie"}]},
                       headers=_headers(username))


def _row(session_id: str) -> dict:
    """The vault double's raw row — the authority on whether a write actually landed."""
    import services.api.routes_sessions as rs

    return rs._get_vault()._store[session_id]


def _reassign_owner(session_id: str, new_owner: str) -> None:
    """Plant a DIFFERENT owner on the row, in the same tenant.

    In production several humans hold ``sessions.manage`` inside one chain; the dev seed
    ships one per tenant, so the row's ``actor`` is mutated directly — this exercises
    exactly the ``meta.actor != caller`` branch (same technique as
    ``test_session_name_continuity.TestGetSessionOwnerScope``).
    """
    _row(session_id)["actor"] = new_owner


# ── the gate ─────────────────────────────────────────────────────────────────

def test_owner_can_capture_own_session(capture_client):
    """The only real caller (``ui-v2`` → ``/v2/sessions/{id}/capture`` → this route) is the
    session's own owner, so the gate must leave that path exactly as it was."""
    client, _store = capture_client
    sid = _start(client, _OWNER)
    r = _capture(client, _OWNER, sid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "captured"
    assert _row(sid)["status"] == "captured"


def test_non_owner_same_tenant_is_denied_before_any_write(capture_client):
    """B-1: a tenant peer overwriting someone else's credential blob. 403 + no mutation."""
    client, _store = capture_client
    sid = _start(client, _OWNER)
    _reassign_owner(sid, _PEER)
    before_blob = _row(sid)["encrypted"]
    before_status = _row(sid)["status"]

    r = _capture(client, _OWNER, sid)

    assert r.status_code == 403, r.text
    assert r.json()["code"] == "PERMISSION_DENIED"
    # Fail-closed means nothing changed: the victim keeps their blob, their status and
    # their ownership (the pre-fix bug rewrote the blob while keeping their name on it).
    assert _row(sid)["encrypted"] == before_blob
    assert _row(sid)["status"] == before_status
    assert _row(sid)["actor"] == _PEER


def test_admin_can_capture_on_behalf_of_the_owner(capture_client):
    """B's answer keeps the operate-on-behalf door open for ``platform.admin``."""
    client, _store = capture_client
    sid = _start(client, _ADMIN)          # row tenant = long_chau (the admin's chain)
    _reassign_owner(sid, _PEER_LC)        # ... owned by somebody else in that chain

    r = _capture(client, _ADMIN, sid)

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "captured"


def test_non_owner_cannot_learn_the_session_is_revoked(capture_client):
    """Ordering: 404 → 403 → 409, i.e. the owner gate runs BEFORE the revoked check, so a
    non-owner gets the same answer whatever state the row is in (no state oracle).

    The row is revoked on the vault directly rather than through ``POST /sessions/{id}/revoke``
    — this pins capture's gate ordering, so it must not depend on the revoke route's own
    snapshot transaction (same technique as ``test_session_name_continuity``).
    """
    client, _store = capture_client
    sid = _start(client, _OWNER)
    _row(sid)["revoked"] = True
    _row(sid)["status"] = "revoked"
    _reassign_owner(sid, _PEER)

    r = _capture(client, _OWNER, sid)

    assert r.status_code == 403, r.text
    assert r.json()["code"] == "PERMISSION_DENIED"


def test_owner_on_revoked_session_still_gets_the_409_conflict(capture_client):
    """The flip side of the ordering: for the OWNER the revoked branch is reached unchanged
    (the gate narrows WHO may capture, it does not swallow the existing conflict)."""
    client, _store = capture_client
    sid = _start(client, _OWNER)
    _row(sid)["revoked"] = True
    _row(sid)["status"] = "revoked"

    r = _capture(client, _OWNER, sid)

    assert r.status_code == 409, r.text
    assert r.json()["code"] == "RESOURCE_CONFLICT"


def test_unknown_session_is_still_404_not_403(capture_client):
    """An absent / cross-tenant key stays indistinguishable from missing — the owner gate
    must not turn the 404 into a 403 (that would confirm the key exists elsewhere)."""
    client, _store = capture_client
    r = _capture(client, _OWNER, "sess_does_not_exist_t5")
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "SESSION_NOT_FOUND"


# ── the audit trail ──────────────────────────────────────────────────────────

def test_audit_names_the_caller_and_the_row_owner(capture_client):
    """O-4: "audit ghi người gọi". ``actor`` is the authenticated caller; the row's owner
    travels in the payload, so an admin capture on behalf of someone is reconstructable.

    ``session.captured`` is the event type the portal's audit view already labels
    (``ui-v2/src/lib/auditApi.ts`` → "Lưu phiên đăng nhập") — the backend simply never
    emitted it before, so the label had nothing to render.
    """
    client, store = capture_client
    import services.api.routes_sessions as _rs

    # Wiring precondition, asserted rather than assumed: the route must write into THIS
    # test's cloned database. ``services.api.app._store`` is a process-global that other
    # test modules rebind (and whose clone they then drop), so without this check a
    # rebound store turns into a mystery "no audit row" failure instead of a named one.
    assert _rs._get_store() is store, (
        "app._store was rebound away from this test's pg_store clone "
        f"(route store dsn={getattr(_rs._get_store(), 'dsn', None)!r}, "
        f"fixture dsn={store.dsn!r}) — harness leak, see TECHDEBT")
    sid = _start(client, _ADMIN)
    _reassign_owner(sid, _PEER_LC)
    assert _capture(client, _ADMIN, sid).status_code == 200

    with store._conn() as con:
        row = store._fetchone(
            con,
            "SELECT actor, payload_json, tenant_id FROM audit_events "
            "WHERE event_type=%s ORDER BY created_at DESC LIMIT 1",
            ("session.captured",),
        )
    assert row is not None, "a capture must leave a session.captured audit row"
    got = store._row(row) or {}
    assert got.get("actor") == _ADMIN, "the audit must name the CALLER, not the row owner"
    payload = got.get("payload_json") or {}
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload.get("session_id") == sid
    assert payload.get("session_owner") == _PEER_LC
    assert got.get("tenant_id") == "long_chau"


def test_a_failed_audit_write_does_not_undo_the_capture(capture_client, monkeypatch):
    """The audit is best-effort, deliberately: the person DID log in and the blob IS
    stored, so raising here would tell them to log in again (and skip the O-5 resume) over
    a bookkeeping write. Same policy as the resume hook in the same route. RED if the audit
    is ever made fatal — which would also make the route fail whenever the DB blips."""
    client, store = capture_client

    def _boom(*_a, **_kw):
        raise RuntimeError("audit table unavailable")

    monkeypatch.setattr(store, "audit", _boom)
    sid = _start(client, _OWNER)

    r = _capture(client, _OWNER, sid)

    assert r.status_code == 200, r.text
    assert _row(sid)["status"] == "captured"


# ── one predicate, two routes ────────────────────────────────────────────────

def test_both_session_route_modules_share_one_owner_predicate():
    """The rule has ONE home. Red if a route re-inlines ``meta["actor"] != p.username``
    (how capture and bindings drifted apart in the first place) or imports a copy."""
    from services.api import _sessions_owner, routes_sessions, routes_sessions_bindings

    assert (routes_sessions.resolve_owned_session_meta
            is _sessions_owner.resolve_owned_session_meta)
    assert (routes_sessions_bindings.resolve_owned_session_meta
            is _sessions_owner.resolve_owned_session_meta)
    assert _sessions_owner.resolve_owned_session_meta.__module__ == (
        "services.api._sessions_owner")

    inlined = '!= p.username'
    for mod in (routes_sessions, routes_sessions_bindings):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert inlined not in src, (
            f"{Path(mod.__file__).name} re-implements the owner predicate — it must call "
            "services.api._sessions_owner instead")
