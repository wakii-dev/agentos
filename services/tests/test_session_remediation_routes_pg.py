"""``GET`` / ``apply`` for a session remediation, on REAL PostgreSQL (pkg 2B, op 4).

Real API + real ``SessionVault`` + real migrated schema. Covers the frozen envelopes, the
authorization matrix and EVERY code of the normative error matrix that belongs to these two
routes:

    malformed body / unknown field      → 422 VALIDATION_ERROR
    unknown / cross-tenant id           → 404 REMEDIATION_NOT_FOUND
    same-tenant unauthorized            → 403 REMEDIATION_FORBIDDEN
    superseded legacy ``expired`` row     → 410 REMEDIATION_EXPIRED (the migration
                                          restores the canonical original; duplicate or
                                          competitor-covered legacy rows stay inactive)
    replayed / already applied          → 409 REMEDIATION_ALREADY_APPLIED
    dead / unknown destination          → 409 SESSION_NOT_READY
    portal mismatch                     → 409 SOURCE_SYSTEM_MISMATCH
    target hash / count / row mismatch  → 409 REMEDIATION_STALE
    attempted partial mutation          → 500 REMEDIATION_APPLY_FAILED (full rollback)

The destination-liveness cases use the REAL producer wherever metadata alone decides
(revoked → dead, never-captured → unknown); the happy path declares the premise through
the ONE shared gate seam (``_session_gate_fakes.alive_sessions``) because a unit test has
no browser.
"""
from __future__ import annotations

import pytest

from services.tests._remediation_fixtures import (  # noqa: F401 - `api` is a fixture
    ADMIN,
    ADMIN_TENANT,
    OTHER_PORTAL,
    OTHER_USER,
    OWNER,
    PORTAL,
    TENANT,
    api,
    auth,
    descriptor_row,
    expected_targets,
    seed_all_four_owners,
    seed_recording,
    seed_session,
    sql,
)
from services.tests._session_gate_fakes import alive_sessions

_UNKNOWN_ID = "11111111-2222-3333-4444-555555555555"


def _revoke(client, key: str, username: str = OWNER):
    return client.post(f"/sessions/{key}/revoke", headers=auth(client, username))


def _prepare(client, pg_store, vault, key: str, *, suffix: str = "") -> tuple[str, dict]:
    """Seed a session owning all four shapes, revoke it, return ``(remediation_id, ids)``."""
    seed_session(vault, key)
    ids = seed_all_four_owners(pg_store, vault, key, suffix=suffix or f"_{key[-6:]}")
    resp = _revoke(client, key)
    assert resp.status_code == 200, resp.text
    rid = resp.json()["data"]["remediation_id"]
    assert rid
    return rid, ids


def _destination(vault, key: str, *, source_system: str = PORTAL, actor: str = OWNER,
                 status: str = "captured") -> str:
    return seed_session(vault, key, actor=actor, source_system=source_system, status=status)


def _apply(client, rid: str, destination: str, username: str = OWNER, body=None):
    payload = {"destination_session_key": destination} if body is None else body
    return client.post(f"/session-remediations/{rid}/apply", json=payload,
                       headers=auth(client, username))


def _get(client, rid: str, username: str = OWNER):
    return client.get(f"/session-remediations/{rid}", headers=auth(client, username))


def _expire(pg_store, rid: str, *, minutes: int = 31) -> None:
    sql(
        pg_store,
        "UPDATE session_remediations SET created_at = created_at - make_interval(mins => %s), "
        "expires_at = expires_at - make_interval(mins => %s) WHERE remediation_id = %s",
        (minutes, minutes, rid),
    )


# ── route registration + auth default deny ───────────────────────────────────

@pytest.mark.parametrize(
    "path,method",
    [("/session-remediations/{remediation_id}", "GET"),
     ("/session-remediations/{remediation_id}/apply", "POST")],
)
def test_the_routes_are_registered_without_the_api_prefix_and_gated(api, path, method):
    """The ingress strips ``/api``, so routes register bare — and both carry the coarse
    ``sessions.manage`` dependency (auth default deny)."""
    import services.api.app as app_mod

    route = next(
        r for r in app_mod.app.routes
        if getattr(r, "path", None) == path and method in (getattr(r, "methods", None) or set())
    )
    labels = set()
    for dep in route.dependant.dependencies:
        call = dep.call
        perms = [c.cell_contents for c in (call.__closure__ or ())
                 if isinstance(c.cell_contents, str)]
        labels.add(f"{call.__name__}({','.join(perms)})")
    assert "dep(sessions.manage)" in labels, sorted(labels)


def test_unauthenticated_access_is_refused(api):
    client, _vault = api
    assert client.get(f"/session-remediations/{_UNKNOWN_ID}").status_code in (401, 403)
    assert client.post(
        f"/session-remediations/{_UNKNOWN_ID}/apply",
        json={"destination_session_key": "sess_x"},
    ).status_code in (401, 403)


# ── GET ──────────────────────────────────────────────────────────────────────

def test_get_returns_the_owner_authorized_snapshot(api, pg_store):
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_get_ok")
    resp = _get(client, rid)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    data = body["data"]
    assert list(data) == [
        "remediation_id", "action", "state", "tenant_id", "owner_subject",
        "source_session_key", "source_system", "binding_targets", "return_to",
        "created_at", "expires_at", "target_set_hash",
    ]
    assert data["remediation_id"] == rid
    assert (data["action"], data["state"]) == ("rebind", "pending")
    assert data["owner_subject"] == OWNER and data["tenant_id"] == TENANT
    assert data["source_session_key"] == "sess_get_ok"
    assert data["source_system"] == PORTAL
    assert data["return_to"] == "/sessions"
    assert data["binding_targets"] == expected_targets(ids)


def test_get_never_leaks_secret_material(api, pg_store):
    """Only redacted/opaque identifiers cross the boundary — no cookies, no ciphertext."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_get_redact")
    text = _get(client, rid).text
    for secret in ("cookies", "SSO", "encrypted", "storage_state"):
        assert secret not in text


def test_get_for_an_unknown_id_is_404(api, pg_store):
    client, _vault = api
    resp = _get(client, _UNKNOWN_ID)
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


@pytest.mark.parametrize("bad", ["not-a-uuid", "12345", "sess_get_ok"])
def test_get_for_a_malformed_id_is_404_not_500(api, bad):
    """A non-UUID id must be a clean 404 — never an unexpected 500 from the UUID column."""
    client, _vault = api
    resp = _get(client, bad)
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


def test_get_for_another_tenants_descriptor_is_404(api, pg_store):
    """Cross-tenant is INDISTINGUISHABLE from unknown — no id-space oracle."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_get_tenant")
    sql(pg_store, "UPDATE session_remediations SET tenant_id=%s WHERE remediation_id=%s",
        (ADMIN_TENANT, rid))
    resp = _get(client, rid)
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


def test_get_by_a_same_tenant_non_owner_is_403(api, pg_store):
    """The fine-grained gate is the descriptor's OWN ``owner_subject``, not the caller's
    role: a caller that holds ``sessions.manage`` in the same tenant but is not the
    snapshot owner is refused. (The only seeded ``sessions.manage`` identity in this tenant
    is the owner, so the snapshot's owner is reassigned to make the non-owner case
    reachable — which is exactly the field the gate reads.)"""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_get_forbidden")
    sql(pg_store, "UPDATE session_remediations SET owner_subject=%s WHERE remediation_id=%s",
        (OTHER_USER, rid))
    resp = _get(client, rid)
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "REMEDIATION_FORBIDDEN"


def test_get_does_not_expire_an_overdue_descriptor(api, pg_store):
    """TTL no longer gates a repair (spec session-rebind-ttl-decouple): GET is now purely
    read-only. An overdue PENDING row is returned AS-IS (still ``pending``), never swept to
    ``expired`` — so the owner can still repair it however long after the revoke."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_get_overdue")
    _expire(pg_store, rid)
    resp = _get(client, rid)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["state"] == "pending"
    row = descriptor_row(pg_store, rid)
    assert row["state"] == "pending"
    assert row["applied_at"] is None and row["destination_session_key"] is None


def test_cross_tenant_access_is_404_with_no_side_effect(api, pg_store):
    """Cross-tenant isolation holds without any sweep: a guessed id from another tenant
    answers 404 on both GET and apply, and never mutates the row. (Previously this also
    asserted the sweep was tenant-scoped; the sweep is gone, so it now only guards the
    read-only 404 + no-write invariant.)"""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_xtenant")
    sql(pg_store, "UPDATE session_remediations SET tenant_id=%s WHERE remediation_id=%s",
        (ADMIN_TENANT, rid))
    # Owned by another tenant now: 404 on both routes, row untouched.
    assert _get(client, rid).status_code == 404
    assert descriptor_row(pg_store, rid)["state"] == "pending"
    assert _apply(client, rid, "sess_xtenant_dest").status_code == 404
    assert descriptor_row(pg_store, rid)["state"] == "pending"
    # Returned to its own tenant, GET reads it — still pending, still no side effect.
    sql(pg_store, "UPDATE session_remediations SET tenant_id=%s WHERE remediation_id=%s",
        (TENANT, rid))
    assert _get(client, rid).status_code == 200
    assert descriptor_row(pg_store, rid)["state"] == "pending"


# ── apply: the happy path ────────────────────────────────────────────────────

def test_apply_repoints_every_target_and_consumes_the_descriptor(api, pg_store, monkeypatch):
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_ok")
    _destination(vault, "sess_apply_new")
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_new")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["data"] == {
        "remediation_id": rid,
        "state": "applied",
        "destination_session_key": "sess_apply_new",
        "updated": {"recordings": 1, "workflow_bindings": 2, "worker_bindings": 1},
        "return_to": "/sessions",
    }
    # Every owner surface now points at the destination…
    assert sql(pg_store, "SELECT session_ref FROM skill_recordings WHERE id=%s",
               (ids["recording_id"],))[0]["session_ref"] == "sess_apply_new"
    moved = sql(pg_store, "SELECT count(*) AS n FROM workflow_session_bindings "
                          "WHERE session_key=%s", ("sess_apply_new",))
    assert moved[0]["n"] == 2
    assert vault.bound_workers("sess_apply_new") == [ids["direct_worker"]]
    # …and nothing still points at the dead source.
    assert sql(pg_store, "SELECT count(*) AS n FROM skill_recordings WHERE session_ref=%s",
               ("sess_apply_ok",))[0]["n"] == 0
    assert sql(pg_store, "SELECT count(*) AS n FROM workflow_session_bindings "
                         "WHERE session_key=%s", ("sess_apply_ok",))[0]["n"] == 0
    # The descriptor is consumed exactly once, with its destination recorded.
    row = descriptor_row(pg_store, rid)
    assert row["state"] == "applied"
    assert row["applied_at"] is not None
    assert row["destination_session_key"] == "sess_apply_new"


def test_apply_reconstructs_the_direct_binding_with_its_delegation(api, pg_store, monkeypatch):
    """The worker binding was DELETED at revoke, so it can only come from the snapshot —
    including ``service_eligible``/``authorized_by``/``bound_by``."""
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_deleg")
    _destination(vault, "sess_apply_deleg_new")
    alive_sessions(monkeypatch)
    assert _apply(client, rid, "sess_apply_deleg_new").status_code == 200
    row = sql(pg_store, "SELECT service_eligible, authorized_by, bound_by FROM "
                        "session_worker_binding WHERE session_key=%s AND worker_id=%s",
              ("sess_apply_deleg_new", ids["direct_worker"]))[0]
    assert (row["service_eligible"], row["authorized_by"], row["bound_by"]) == (
        True, ADMIN, OWNER
    )


def test_apply_returns_only_the_server_derived_return_to(api, pg_store, monkeypatch):
    """A client-supplied route cannot influence the redirect (the body forbids extras)."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_return")
    _destination(vault, "sess_apply_return_new")
    alive_sessions(monkeypatch)
    hostile = _apply(client, rid, "sess_apply_return_new",
                     body={"destination_session_key": "sess_apply_return_new",
                           "return_to": "https://evil.test"})
    assert hostile.status_code == 422, hostile.text
    assert hostile.json()["code"] == "VALIDATION_ERROR"
    ok = _apply(client, rid, "sess_apply_return_new")
    assert ok.json()["data"]["return_to"] == "/sessions"


def test_an_admin_may_apply_a_descriptor_in_its_own_tenant(api, pg_store, monkeypatch):
    client, vault = api
    seed_session(vault, "sess_admin_src", tenant_id=ADMIN_TENANT)
    seed_all_four_owners(pg_store, vault, "sess_admin_src", tenant_id=ADMIN_TENANT,
                         suffix="_adm")
    rid = _revoke(client, "sess_admin_src", ADMIN).json()["data"]["remediation_id"]
    seed_session(vault, "sess_admin_dest", actor="someone.else", tenant_id=ADMIN_TENANT)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_admin_dest", ADMIN)
    assert resp.status_code == 200, resp.text


# ── apply: the error matrix ──────────────────────────────────────────────────

@pytest.mark.parametrize(
    "body",
    [{}, {"destination": "sess_x"}, {"destination_session_key": "s", "extra": 1},
     {"destination_session_key": None}, {"destination_session_key": ["s"]}],
    ids=["empty", "wrong-name", "unknown-field", "null", "wrong-type"],
)
def test_apply_with_a_malformed_body_is_422(api, pg_store, body):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_422")
    resp = _apply(client, rid, "unused", body=body)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


@pytest.mark.parametrize("blank", ["", "   "])
def test_apply_with_a_blank_destination_is_422(api, pg_store, blank):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_blank")
    resp = _apply(client, rid, blank)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_apply_for_an_unknown_id_is_404(api):
    client, _vault = api
    resp = _apply(client, _UNKNOWN_ID, "sess_x")
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


def test_apply_for_a_malformed_id_is_404(api):
    client, _vault = api
    resp = _apply(client, "not-a-uuid", "sess_x")
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


def test_apply_for_another_tenants_descriptor_is_404(api, pg_store):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_tenant")
    sql(pg_store, "UPDATE session_remediations SET tenant_id=%s WHERE remediation_id=%s",
        (ADMIN_TENANT, rid))
    resp = _apply(client, rid, "sess_x")
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "REMEDIATION_NOT_FOUND"


def test_apply_by_a_same_tenant_non_owner_is_403(api, pg_store):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_403")
    _destination(vault, "sess_apply_403_new")
    sql(pg_store, "UPDATE session_remediations SET owner_subject=%s WHERE remediation_id=%s",
        (OTHER_USER, rid))
    resp = _apply(client, rid, "sess_apply_403_new")
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "REMEDIATION_FORBIDDEN"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_caller_without_the_coarse_permission_is_refused(api, pg_store):
    """Auth default deny: ``sessions.manage`` is required BEFORE the owner gate."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_coarse")
    assert _get(client, rid, OTHER_USER).status_code == 403
    assert _apply(client, rid, "sess_x", OTHER_USER).status_code == 403


def test_apply_onto_another_owners_destination_is_403(api, pg_store, monkeypatch):
    """The destination must belong to the SAME owner — otherwise an owner could re-point
    their bindings onto somebody else's login session."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_dest403")
    _destination(vault, "sess_apply_dest403_new", actor=OTHER_USER)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_dest403_new")
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "REMEDIATION_FORBIDDEN"


def test_apply_of_a_time_expired_pending_descriptor_still_succeeds(api, pg_store, monkeypatch):
    """TTL is NOT a gate any more (spec session-rebind-ttl-decouple): a session revoked but
    never re-bound stays repairable no matter how long ago. A PENDING descriptor whose
    ``expires_at`` is far in the past still applies — only identity + liveness gate it."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_old")
    _destination(vault, "sess_apply_old_new")
    _expire(pg_store, rid, minutes=18 * 60)  # ~18 hours past expires_at (the real kind case)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_old_new")
    assert resp.status_code == 200, resp.text
    assert descriptor_row(pg_store, rid)["state"] == "applied"


def test_no_ttl_boundary_both_inside_and_far_past_apply(api, pg_store, monkeypatch):
    """There is no TTL window left: a descriptor just past its nominal expiry and one long
    past it BOTH apply. (Replaces the old exact-boundary test, which asserted a 410 at the
    30-minute mark.)"""
    client, vault = api
    alive_sessions(monkeypatch)
    rid, _ids = _prepare(client, pg_store, vault, "sess_ttl_a")
    _destination(vault, "sess_ttl_a_new")
    _expire(pg_store, rid, minutes=30)  # exactly at the former boundary
    assert _apply(client, rid, "sess_ttl_a_new").status_code == 200

    rid2, _ids2 = _prepare(client, pg_store, vault, "sess_ttl_b")
    _destination(vault, "sess_ttl_b_new")
    _expire(pg_store, rid2, minutes=10_000)  # week+ past
    assert _apply(client, rid2, "sess_ttl_b_new").status_code == 200


def test_pending_id_for_session_ignores_ttl(api, pg_store):
    """Store contract guard (spec session-rebind-ttl-decouple): the run-gate seam resolves
    a pending descriptor by identity, NOT by TTL — so a session revoked long ago still
    yields a remediation_id at run-start (the exact kind bug: an 18h-old descriptor was
    filtered out, dead-ending rebind)."""
    from services.runtime.session_remediation_store import pending_id_for_session

    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_seam_ttl")
    _expire(pg_store, rid, minutes=18 * 60)  # 18h past — would have been filtered before
    with pg_store._conn() as conn:
        got = pending_id_for_session(conn, tenant_id=TENANT, session_key="sess_seam_ttl")
    assert got == rid


def test_a_non_active_legacy_expired_row_is_still_410(api, pg_store, monkeypatch):
    """A duplicate/superseded legacy row left ``expired`` is not independently usable.

    The migration restores exactly one original snapshot and marks every loser. This case
    seeds an inactive row after startup to pin the typed compatibility response.
    """
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_legacy_exp")
    _destination(vault, "sess_legacy_exp_new")
    sql(pg_store, "UPDATE session_remediations SET state='expired' WHERE remediation_id=%s",
        (rid,))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_legacy_exp_new")
    assert resp.status_code == 410, resp.text
    body = resp.json()
    assert body["code"] == "REMEDIATION_EXPIRED"
    assert body["status"] == 410
    assert "expired" not in body["title"].lower()
    assert "hết hiệu lực" not in body["title"].lower()
    assert "expired" not in body["detail"].lower()
    assert "hết hiệu lực" not in body["detail"].lower()


def test_a_replayed_apply_is_409(api, pg_store, monkeypatch):
    """One-time consumption: the second call changes nothing and answers 409."""
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_replay")
    _destination(vault, "sess_apply_replay_new")
    _destination(vault, "sess_apply_replay_other")
    alive_sessions(monkeypatch)
    assert _apply(client, rid, "sess_apply_replay_new").status_code == 200
    replay = _apply(client, rid, "sess_apply_replay_other")
    assert replay.status_code == 409, replay.text
    assert replay.json()["code"] == "REMEDIATION_ALREADY_APPLIED"
    # The first destination still owns everything — the replay moved nothing.
    assert sql(pg_store, "SELECT session_ref FROM skill_recordings WHERE id=%s",
               (ids["recording_id"],))[0]["session_ref"] == "sess_apply_replay_new"
    assert descriptor_row(pg_store, rid)["destination_session_key"] == "sess_apply_replay_new"


def test_a_revoked_destination_is_409_session_not_ready(api, pg_store):
    """REAL producer: a revoked destination is dead from metadata alone."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_dead")
    _destination(vault, "sess_apply_dead_new")
    vault.revoke("sess_apply_dead_new", tenant_id=TENANT)
    resp = _apply(client, rid, "sess_apply_dead_new")
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "SESSION_NOT_READY"
    outcomes = body["session_outcomes"]
    assert len(outcomes) == 1
    assert outcomes[0]["session_key"] == "sess_apply_dead_new"
    assert (outcomes[0]["status"], outcomes[0]["reason"]) == ("dead", "REVOKED")
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_an_unverifiable_destination_is_409_session_not_ready(api, pg_store):
    """REAL producer: a never-captured destination is ``unknown/UNPROBEABLE``."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_unknown")
    _destination(vault, "sess_apply_unknown_new", status="active")
    resp = _apply(client, rid, "sess_apply_unknown_new")
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["code"] == "SESSION_NOT_READY"
    assert body["session_outcomes"][0]["status"] == "unknown"
    assert body["session_outcomes"][0]["reason"] == "UNPROBEABLE"


def test_a_missing_destination_is_409_session_not_ready(api, pg_store):
    """A non-existent (or cross-tenant) destination is reported as "not ready", so the
    route is never an existence oracle."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_nodest")
    resp = _apply(client, rid, "sess_apply_nodest_missing")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "SESSION_NOT_READY"


def test_a_cross_tenant_destination_is_409_session_not_ready(api, pg_store):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_xdest")
    seed_session(vault, "sess_apply_xdest_new", tenant_id=ADMIN_TENANT)
    resp = _apply(client, rid, "sess_apply_xdest_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "SESSION_NOT_READY"


def test_a_different_portal_destination_is_409_source_system_mismatch(api, pg_store,
                                                                     monkeypatch):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_portal")
    _destination(vault, "sess_apply_portal_new", source_system=OTHER_PORTAL)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_portal_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "SOURCE_SYSTEM_MISMATCH"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_recording_repointed_after_the_snapshot_is_409_stale(api, pg_store, monkeypatch):
    """Row-level staleness: a target that no longer points at the source is refused, so a
    repair can never steal a binding the owner re-assigned meanwhile."""
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_stale")
    _destination(vault, "sess_apply_stale_new")
    _destination(vault, "sess_apply_stale_third")
    sql(pg_store, "UPDATE skill_recordings SET session_ref=%s WHERE id=%s",
        ("sess_apply_stale_third", ids["recording_id"]))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_stale_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_STALE"
    # FULL rollback: the workflow bindings were NOT moved either.
    assert sql(pg_store, "SELECT count(*) AS n FROM workflow_session_bindings "
                         "WHERE session_key=%s", ("sess_apply_stale",))[0]["n"] == 2
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_workflow_binding_deleted_after_the_snapshot_is_409_stale(api, pg_store,
                                                                   monkeypatch):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_stale_wf")
    _destination(vault, "sess_apply_stale_wf_new")
    sql(pg_store, "DELETE FROM workflow_session_bindings WHERE session_key=%s AND scope=%s",
        ("sess_apply_stale_wf", "published"))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_stale_wf_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_STALE"
    assert sql(pg_store, "SELECT count(*) AS n FROM skill_recordings WHERE session_ref=%s",
               ("sess_apply_stale_wf",))[0]["n"] == 1


def test_a_tampered_target_set_is_409_stale(api, pg_store, monkeypatch):
    """Editing ``binding_targets`` in the row without the hash cannot drive a repair."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_tamper")
    _destination(vault, "sess_apply_tamper_new")
    sql(pg_store, "UPDATE session_remediations SET binding_targets = %s::jsonb "
                  "WHERE remediation_id = %s",
        ('[{"owner_kind": "recording", "recording_id": "rec_evil"}]', rid))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_tamper_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_STALE"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_tampered_target_set_also_fails_the_get(api, pg_store):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_get_tamper")
    sql(pg_store, "UPDATE session_remediations SET binding_targets = %s::jsonb "
                  "WHERE remediation_id = %s",
        ('[{"owner_kind": "portal", "portal": "evil"}]', rid))
    resp = _get(client, rid)
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_STALE"


def test_a_count_mismatch_is_409_stale(api, pg_store, monkeypatch):
    """The per-surface counts are re-asserted, not just the hash."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_counts")
    _destination(vault, "sess_apply_counts_new")
    import services.api._session_remediation_apply as apply_mod

    monkeypatch.setattr(
        apply_mod, "target_counts",
        lambda targets: {"recordings": 99, "workflow_bindings": 0, "worker_bindings": 0},
    )
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_counts_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_STALE"


def test_a_destination_with_blank_context_is_409_context_missing(api, pg_store, monkeypatch):
    """A legacy destination that cannot prove its owner/portal is refused before any
    mutation — the harness never infers that context from the caller."""
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_ctx")
    _destination(vault, "sess_apply_ctx_new")
    sql(pg_store, "UPDATE sessions SET actor=NULL WHERE key=%s", ("sess_apply_ctx_new",))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_ctx_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_destination_without_a_portal_is_409_context_missing(api, pg_store, monkeypatch):
    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_ctx2")
    _destination(vault, "sess_apply_ctx2_new")
    sql(pg_store, "UPDATE sessions SET source_system=NULL WHERE key=%s",
        ("sess_apply_ctx2_new",))
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_ctx2_new")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"


def test_the_store_never_updates_an_immutable_column():
    """Source-level guard: the ONLY columns any UPDATE in the snapshot store touches are
    ``state`` / ``applied_at`` / ``destination_session_key``. Authority (tenant/owner),
    the target set, the hash and the lifetime are write-once."""
    import inspect
    import re as _re

    from services.runtime import session_remediation_store as store_mod

    source = inspect.getsource(store_mod)
    immutable = ("tenant_id", "owner_subject", "action", "source_session_key",
                 "source_system", "binding_targets", "return_to", "target_set_hash",
                 "created_at", "expires_at", "remediation_id")
    for statement in _re.findall(r"UPDATE session_remediations SET (.+?)WHERE", source,
                                 _re.DOTALL):
        assigned = {m.group(1) for m in _re.finditer(r"(\w+)\s*=", statement)}
        assert not (assigned & set(immutable)), (statement, assigned)
        assert assigned <= {"state", "applied_at", "destination_session_key"}, assigned


def test_a_failure_during_consumption_rolls_every_mutation_back(api, pg_store, monkeypatch):
    """Attempted partial mutation → full rollback + 500 REMEDIATION_APPLY_FAILED."""
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_500")
    _destination(vault, "sess_apply_500_new")
    import services.api._session_remediation_apply as apply_mod

    def _boom(conn, remediation_id, *, destination_session_key, now=None):
        raise RuntimeError("consumption exploded")

    monkeypatch.setattr(apply_mod, "mark_applied", _boom)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_500_new")
    assert resp.status_code == 500, resp.text
    assert resp.json()["code"] == "REMEDIATION_APPLY_FAILED"
    # NOTHING moved, and the descriptor is still consumable.
    assert sql(pg_store, "SELECT session_ref FROM skill_recordings WHERE id=%s",
               (ids["recording_id"],))[0]["session_ref"] == "sess_apply_500"
    assert sql(pg_store, "SELECT count(*) AS n FROM workflow_session_bindings "
                         "WHERE session_key=%s", ("sess_apply_500",))[0]["n"] == 2
    assert sql(pg_store, "SELECT count(*) AS n FROM session_worker_binding "
                         "WHERE session_key=%s", ("sess_apply_500_new",))[0]["n"] == 0
    assert descriptor_row(pg_store, rid)["state"] == "pending"


def test_a_repoint_failure_rolls_back_and_never_half_applies(api, pg_store, monkeypatch):
    client, vault = api
    rid, ids = _prepare(client, pg_store, vault, "sess_apply_partial")
    _destination(vault, "sess_apply_partial_new")
    import services.api._session_remediation_apply as apply_mod

    def _boom(conn, targets, *, source_session_key, destination_session_key, tenant_id):
        conn.execute("UPDATE skill_recordings SET session_ref=%s WHERE id=%s",
                     (destination_session_key, ids["recording_id"]))
        raise RuntimeError("second target exploded")

    monkeypatch.setattr(apply_mod, "repoint_targets", _boom)
    alive_sessions(monkeypatch)
    resp = _apply(client, rid, "sess_apply_partial_new")
    assert resp.status_code == 500, resp.text
    assert resp.json()["code"] == "REMEDIATION_APPLY_FAILED"
    assert sql(pg_store, "SELECT session_ref FROM skill_recordings WHERE id=%s",
               (ids["recording_id"],))[0]["session_ref"] == "sess_apply_partial"
    assert descriptor_row(pg_store, rid)["state"] == "pending"


# ── TD-0077: the mandatory post-apply re-probe is not rejected by the cooldown ─

def _probe(client, key: str, username: str = OWNER):
    return client.post(f"/sessions/{key}/probe", headers=auth(client, username))


def test_post_apply_reprobe_bypasses_the_probe_cooldown(api, pg_store, monkeypatch):
    """TD-0077: the FE probes the destination to confirm it is alive, then applies; the
    apply proves it alive/VERIFIED and the mandatory post-apply RE-probe must NOT be
    rejected by the 1/20s per-session cooldown with a false 429. The bypass is ONE-TIME:
    a further probe still hits the cooldown."""
    from services.api._teams_rate_limit import _reset_rate_limits
    from services.tests._session_gate_fakes import alive_outcome

    client, vault = api
    _reset_rate_limits()

    # The probe route launches Chromium via the keyed producer; stub it to a canned
    # alive verdict so this test exercises the RATE-LIMIT path, not a real browser.
    async def _fake_probe(_vault, key, *, tenant_id=None):
        return alive_outcome(key)

    monkeypatch.setattr(
        "services.runtime.session_outcome.probe_session_outcome_for_key", _fake_probe
    )

    rid, _ids = _prepare(client, pg_store, vault, "sess_probe_cd")
    _destination(vault, "sess_probe_cd_new")

    # 1) FE probes the destination (consumes the cooldown token) → 200.
    assert _probe(client, "sess_probe_cd_new").status_code == 200
    # 2) An immediate re-probe is throttled → 429 (proves the cooldown is now active).
    assert _probe(client, "sess_probe_cd_new").status_code == 429

    # 3) Apply proves the destination alive/VERIFIED and grants the one-time bypass.
    alive_sessions(monkeypatch)
    assert _apply(client, rid, "sess_probe_cd_new").status_code == 200

    # 4) THE FIX: the post-apply re-probe bypasses the cooldown → 200 (no false 429).
    assert _probe(client, "sess_probe_cd_new").status_code == 200
    # 5) The grant is one-time: a further probe is throttled again → 429.
    assert _probe(client, "sess_probe_cd_new").status_code == 429


def test_probe_bypass_grant_is_one_time_and_isolated(api):
    """The grant/consume primitive is atomic one-time + keyed per (tenant, session)."""
    from services.api._teams_rate_limit import (
        _reset_rate_limits,
        consume_probe_bypass,
        grant_probe_bypass,
    )

    _reset_rate_limits()
    assert consume_probe_bypass(TENANT, "sess_x") is False  # nothing granted yet
    grant_probe_bypass(TENANT, "sess_x")
    assert consume_probe_bypass(TENANT, "sess_x") is True   # consumed once
    assert consume_probe_bypass(TENANT, "sess_x") is False  # one-time — not replayable
    # A grant for one session must not unlock another, nor another tenant.
    grant_probe_bypass(TENANT, "sess_x")
    assert consume_probe_bypass(TENANT, "sess_y") is False
    assert consume_probe_bypass("other_tenant", "sess_x") is False
    assert consume_probe_bypass(TENANT, "sess_x") is True


# ── after a successful apply, the run gate stops advertising the CTA ──────────

def test_a_consumed_descriptor_is_no_longer_offered_to_the_run_gate(api, pg_store,
                                                                   monkeypatch):
    from services.runtime.session_probe_types import (
        EvidenceKind,
        ProbeReason,
        TargetSource,
        make_outcome,
    )
    from services.runtime.session_run_gate import build_blocking_rows

    client, vault = api
    rid, _ids = _prepare(client, pg_store, vault, "sess_apply_cta")
    _destination(vault, "sess_apply_cta_new")
    dead = make_outcome("sess_apply_cta", reason=ProbeReason.REVOKED,
                        target_source=TargetSource.CATALOG,
                        evidence_kind=EvidenceKind.METADATA)
    assert build_blocking_rows({"sess_apply_cta": dead},
                               tenant_id=TENANT)[0].remediation_id == rid
    alive_sessions(monkeypatch)
    assert _apply(client, rid, "sess_apply_cta_new").status_code == 200
    assert build_blocking_rows({"sess_apply_cta": dead},
                               tenant_id=TENANT)[0].remediation_id is None
