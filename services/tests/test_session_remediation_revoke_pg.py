"""``POST /sessions/{id}/revoke`` — the atomic pre-revoke snapshot, on REAL PostgreSQL.

MR394 package 2B operation 4. Real API + real ``SessionVault`` + real migrated schema, so
every assertion below is read back out of PostgreSQL.

What is proved here:

* the frozen envelope ``{ok:true,data:{status,session_key,remediation_id}}``;
* a proven ZERO-owner session revokes with ``remediation_id: null``;
* all THREE owner tables (four target shapes) are captured, order-normalized, hashed and
  counted BEFORE the unbind — including the delegation fields the unbind destroys;
* authorization: owner ✓ · admin ✓ · same-tenant non-owner ``403`` · missing/cross-tenant
  ``404`` (indistinguishable);
* legacy blank ``actor``/``source_system`` with owners present → ``409
  REMEDIATION_CONTEXT_MISSING`` **before any mutation**, and never a back-filled actor;
* a forced snapshot failure rolls the ENTIRE transaction back (session still active,
  bindings intact, no descriptor) and answers ``500 SESSION_REVOKE_FAILED``;
* the run-gate seam then hands that ``remediation_id`` to a rejection row.
"""
from __future__ import annotations

import pytest

from services.tests._remediation_fixtures import (  # noqa: F401 - `api` is a fixture
    ADMIN,
    ADMIN_TENANT,
    BLOB,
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


def _revoke(client, key: str, username: str = OWNER):
    return client.post(f"/sessions/{key}/revoke", headers=auth(client, username))


def _session_row(pg_store, key: str) -> dict:
    rows = sql(pg_store, "SELECT revoked, status, actor, encrypted FROM sessions WHERE key=%s",
               (key,))
    return dict(rows[0]) if rows else {}


# ── the frozen envelope ──────────────────────────────────────────────────────

def test_revoke_envelope_is_ok_data_with_a_null_id_for_a_zero_owner_session(api, pg_store):
    """A genuinely unbound session revokes WITHOUT a descriptor — there is nothing to
    repair, so the CTA must not exist (``remediation_id: null``, not a dangling id)."""
    client, vault = api
    seed_session(vault, "sess_zero")
    resp = _revoke(client, "sess_zero")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "ok": True,
        "data": {"status": "revoked", "session_key": "sess_zero", "remediation_id": None},
    }
    row = _session_row(pg_store, "sess_zero")
    assert (row["revoked"], row["status"]) == (True, "revoked")
    assert bytes(row["encrypted"]) == b"", "revoke is a soft-delete that wipes the secret"
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0


def test_revoke_with_owners_returns_a_descriptor_id(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_owned")
    seed_all_four_owners(pg_store, vault, "sess_owned")
    resp = _revoke(client, "sess_owned")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert set(data) == {"status", "session_key", "remediation_id"}
    assert data["status"] == "revoked" and data["session_key"] == "sess_owned"
    assert data["remediation_id"], "an owned session must carry a repair descriptor"


def test_descriptor_creation_is_audited_even_with_zero_worker_bindings(api, pg_store):
    """TD-0075: a session whose only owner is a RECORDING (no worker binding) mints a
    30-minute remediation grant but unbinds NOTHING. The create must be audited on its own
    (``session.remediation.created``) — before the fix only ``session.unbound`` was written,
    so this grant was created without any audit row."""
    client, vault = api
    seed_session(vault, "sess_rec_only")
    # A recording owner only — deliberately NO vault.bind_worker, so unbind_all finds nothing.
    seed_recording(pg_store, "rec_only", worker_id="an_rec_only", session_key="sess_rec_only")

    resp = _revoke(client, "sess_rec_only")
    assert resp.status_code == 200, resp.text
    rid = resp.json()["data"]["remediation_id"]
    assert rid, "a recording owner must produce a repair descriptor"

    events = sql(
        pg_store,
        "SELECT event_type, payload_json FROM audit_events "
        "WHERE payload_json->>'source_session_key' = %s "
        "   OR payload_json->>'session_id' = %s",
        ("sess_rec_only", "sess_rec_only"),
    )
    types = [e["event_type"] for e in events]
    assert "session.remediation.created" in types, types
    # No worker binding existed → the unbound audit must NOT fire (it would have been the
    # ONLY audit before the fix, and it is absent here).
    assert "session.unbound" not in types, types

    created = next(e for e in events if e["event_type"] == "session.remediation.created")
    payload = created["payload_json"]
    assert payload["remediation_id"] == rid
    assert payload["source_session_key"] == "sess_rec_only"
    assert payload["target_set_hash"], "the audit must carry the integrity hash"
    # Counts describe the captured set with NO per-target detail leaked.
    assert payload["counts"] == {"recordings": 1, "workflow_bindings": 0, "worker_bindings": 0}


def test_descriptor_reuse_on_second_revoke_is_not_re_audited_as_created(api, pg_store):
    """TD-0075: only a genuine CREATE emits ``session.remediation.created``. A second revoke
    that REUSES the first (still-pending) descriptor must NOT emit a duplicate create-audit."""
    client, vault = api
    seed_session(vault, "sess_rec_twice")
    seed_recording(pg_store, "rec_twice", worker_id="an_rec_twice", session_key="sess_rec_twice")

    first = _revoke(client, "sess_rec_twice")
    assert first.status_code == 200, first.text
    second = _revoke(client, "sess_rec_twice")
    assert second.status_code == 200, second.text
    assert second.json()["data"]["remediation_id"] == first.json()["data"]["remediation_id"]

    created = sql(
        pg_store,
        "SELECT count(*) AS n FROM audit_events "
        "WHERE event_type = 'session.remediation.created' "
        "  AND payload_json->>'source_session_key' = %s",
        ("sess_rec_twice",),
    )
    assert created[0]["n"] == 1, "the create-audit must fire exactly once (create, not reuse)"


# ── the snapshot content: all three owner tables ─────────────────────────────

def test_the_snapshot_captures_every_canonical_owner_shape(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_four")
    ids = seed_all_four_owners(pg_store, vault, "sess_four")
    rid = _revoke(client, "sess_four").json()["data"]["remediation_id"]
    row = descriptor_row(pg_store, rid)
    assert row["binding_targets"] == expected_targets(ids)
    assert row["state"] == "pending"
    assert row["action"] == "rebind"
    assert row["tenant_id"] == TENANT
    assert row["owner_subject"] == OWNER
    assert row["source_session_key"] == "sess_four"
    assert row["source_system"] == PORTAL
    assert row["return_to"] == "/sessions"
    assert row["applied_at"] is None and row["destination_session_key"] is None


def test_the_snapshot_hash_and_counts_describe_the_captured_set(api, pg_store):
    from services.runtime.session_remediation import (
        normalize_targets,
        target_counts,
        target_set_hash,
    )

    client, vault = api
    seed_session(vault, "sess_hash")
    ids = seed_all_four_owners(pg_store, vault, "sess_hash")
    rid = _revoke(client, "sess_hash").json()["data"]["remediation_id"]
    row = descriptor_row(pg_store, rid)
    targets = normalize_targets(row["binding_targets"])
    assert row["target_set_hash"] == target_set_hash(targets)
    assert target_counts(targets) == {
        "recordings": 1, "workflow_bindings": 2, "worker_bindings": 1
    }
    assert ids["recording_id"] in str(row["binding_targets"])


def test_the_snapshot_preserves_delegation_the_unbind_destroys(api, pg_store):
    """``service_eligible``/``authorized_by``/``bound_by`` live only on the binding row the
    revoke DELETES — without the snapshot a repair would silently drop the owner's
    unattended-reuse authorization."""
    client, vault = api
    seed_session(vault, "sess_deleg")
    ids = seed_all_four_owners(pg_store, vault, "sess_deleg")
    rid = _revoke(client, "sess_deleg").json()["data"]["remediation_id"]
    worker_target = next(
        t for t in descriptor_row(pg_store, rid)["binding_targets"]
        if t["owner_kind"] == "worker"
    )
    assert worker_target == {
        "owner_kind": "worker", "worker_id": ids["direct_worker"], "service_eligible": True,
        "authorized_by": ADMIN, "bound_by": OWNER,
    }
    # …and the row itself is gone, which is exactly why the snapshot had to be taken first.
    assert sql(pg_store, "SELECT count(*) AS n FROM session_worker_binding "
                         "WHERE session_key=%s", ("sess_deleg",))[0]["n"] == 0


def test_the_snapshot_is_written_before_the_unbind_and_the_surviving_rows_stay(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_order")
    seed_all_four_owners(pg_store, vault, "sess_order")
    rid = _revoke(client, "sess_order").json()["data"]["remediation_id"]
    row = descriptor_row(pg_store, rid)
    assert row["created_at"] is not None
    # Recording + workflow bindings SURVIVE a revoke (they still point at the dead
    # session); the apply is what re-points them.
    assert sql(pg_store, "SELECT count(*) AS n FROM skill_recordings WHERE session_ref=%s",
               ("sess_order",))[0]["n"] == 1
    assert sql(pg_store, "SELECT count(*) AS n FROM workflow_session_bindings "
                         "WHERE session_key=%s", ("sess_order",))[0]["n"] == 2


def test_the_ttl_is_exactly_thirty_minutes(api, pg_store):
    from datetime import timedelta

    client, vault = api
    seed_session(vault, "sess_ttl")
    seed_all_four_owners(pg_store, vault, "sess_ttl")
    rid = _revoke(client, "sess_ttl").json()["data"]["remediation_id"]
    row = descriptor_row(pg_store, rid)
    assert row["expires_at"] - row["created_at"] == timedelta(minutes=30)


def test_only_this_tenants_owner_rows_are_captured(api, pg_store):
    """A same-key binding in another tenant is NOT part of this descriptor."""
    client, vault = api
    seed_session(vault, "sess_scope")
    seed_recording(pg_store, "rec_mine", worker_id="an_mine", session_key="sess_scope")
    seed_recording(pg_store, "rec_theirs", worker_id="an_theirs", session_key="sess_scope",
                   tenant_id="longchau")
    rid = _revoke(client, "sess_scope").json()["data"]["remediation_id"]
    captured = {t.get("recording_id") for t in descriptor_row(pg_store, rid)["binding_targets"]}
    assert captured == {"rec_mine"}


# ── authorization ────────────────────────────────────────────────────────────

def test_the_owner_may_revoke(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_owner_ok")
    assert _revoke(client, "sess_owner_ok").status_code == 200


def test_an_admin_may_revoke_a_session_in_its_own_tenant(api, pg_store):
    """``platform.admin`` bypasses the OWNER check (not the tenant scope — the only
    seeded admin lives in ``long_chau``, so the session is seeded there)."""
    client, vault = api
    seed_session(vault, "sess_admin", actor="other.user", tenant_id=ADMIN_TENANT)
    resp = _revoke(client, "sess_admin", ADMIN)
    assert resp.status_code == 200, resp.text
    assert _session_row(pg_store, "sess_admin")["revoked"] is True


def test_an_admin_from_another_tenant_still_gets_404(api, pg_store):
    """Admin is not a tenant bypass: the scope is checked before the owner gate."""
    client, vault = api
    seed_session(vault, "sess_admin_cross", tenant_id=TENANT)
    resp = _revoke(client, "sess_admin_cross", ADMIN)
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "SESSION_NOT_FOUND"
    assert _session_row(pg_store, "sess_admin_cross")["revoked"] is False


def test_a_same_tenant_non_owner_is_denied(api, pg_store):
    """Coarse ``sessions.manage`` is not enough: the fine-grained owner gate refuses."""
    client, vault = api
    seed_session(vault, "sess_not_mine", actor="other.user")
    resp = _revoke(client, "sess_not_mine")
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "PERMISSION_DENIED"
    assert _session_row(pg_store, "sess_not_mine")["revoked"] is False


def test_an_unknown_session_is_404(api):
    client, _vault = api
    resp = _revoke(client, "sess_does_not_exist")
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "SESSION_NOT_FOUND"


def test_a_cross_tenant_session_is_indistinguishable_from_missing(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_other_tenant", tenant_id="longchau")
    resp = _revoke(client, "sess_other_tenant")
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "SESSION_NOT_FOUND"
    assert _session_row(pg_store, "sess_other_tenant")["revoked"] is False


def test_an_unauthenticated_revoke_is_refused(api):
    client, _vault = api
    assert client.post("/sessions/sess_x/revoke").status_code in (401, 403)


# ── legacy actor/source: fail closed, never back-filled ──────────────────────

def test_a_blank_actor_with_owners_is_409_before_any_mutation(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_blank_actor", tenant_id=ADMIN_TENANT)
    seed_all_four_owners(pg_store, vault, "sess_blank_actor", tenant_id=ADMIN_TENANT,
                         suffix="_ba")
    sql(pg_store, "UPDATE sessions SET actor=NULL WHERE key=%s", ("sess_blank_actor",))
    # An admin passes the OWNER gate, so this reaches the context check specifically.
    resp = _revoke(client, "sess_blank_actor", ADMIN)
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"
    # Nothing was mutated: not revoked, bindings intact, no descriptor.
    assert _session_row(pg_store, "sess_blank_actor")["revoked"] is False
    assert sql(pg_store, "SELECT count(*) AS n FROM session_worker_binding "
                         "WHERE session_key=%s", ("sess_blank_actor",))[0]["n"] == 1
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0


def test_a_blank_source_system_with_owners_is_409_before_any_mutation(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_blank_src")
    seed_all_four_owners(pg_store, vault, "sess_blank_src", suffix="_bs")
    sql(pg_store, "UPDATE sessions SET source_system=NULL WHERE key=%s", ("sess_blank_src",))
    resp = _revoke(client, "sess_blank_src")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"
    assert _session_row(pg_store, "sess_blank_src")["revoked"] is False
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0


def test_a_blank_actor_is_never_back_filled_from_the_caller(api, pg_store):
    client, vault = api
    seed_session(vault, "sess_no_backfill", tenant_id=ADMIN_TENANT)
    seed_all_four_owners(pg_store, vault, "sess_no_backfill", tenant_id=ADMIN_TENANT,
                         suffix="_nb")
    sql(pg_store, "UPDATE sessions SET actor=%s WHERE key=%s", ("   ", "sess_no_backfill"))
    assert _revoke(client, "sess_no_backfill", ADMIN).status_code == 409
    assert (_session_row(pg_store, "sess_no_backfill")["actor"] or "").strip() == ""


def test_a_blank_actor_zero_owner_session_needs_an_admin(api, pg_store):
    """A blank actor can never equal a username, so the owner gate makes the zero-owner
    revoke admin-only — by construction, not by a special case."""
    client, vault = api
    seed_session(vault, "sess_blank_zero", tenant_id=ADMIN_TENANT)
    sql(pg_store, "UPDATE sessions SET actor=NULL WHERE key=%s", ("sess_blank_zero",))
    # A non-admin in the OWNING tenant is denied…
    seed_session(vault, "sess_blank_zero_mine")
    sql(pg_store, "UPDATE sessions SET actor=NULL WHERE key=%s", ("sess_blank_zero_mine",))
    denied = _revoke(client, "sess_blank_zero_mine")
    assert denied.status_code == 403, denied.text
    assert denied.json()["code"] == "PERMISSION_DENIED"
    # …while the admin of that session's tenant revokes it with a null descriptor.
    allowed = _revoke(client, "sess_blank_zero", ADMIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["remediation_id"] is None


def _write_legacy_binding_row(pg_store, statement, params) -> None:
    """Reproduce a row written BEFORE ``wsb_scope_identity_check`` existed.

    The migration adds that CHECK ``NOT VALID`` on purpose: rows already in a database
    are never re-checked, so an untypeable legacy row stays reachable in production.
    New writes are refused, so the test recreates the real history — drop the CHECK,
    write the row, then re-run the REAL migration (``apply_postgres``), which re-adds
    the constraint ``NOT VALID`` over the legacy row exactly as a deploy would."""
    import psycopg

    from services.runtime.migrations.workflow_session_bindings import apply_postgres

    sql(pg_store, "ALTER TABLE workflow_session_bindings "
                  "DROP CONSTRAINT IF EXISTS wsb_scope_identity_check")
    sql(pg_store, statement, params)
    with psycopg.connect(pg_store.dsn) as conn:
        apply_postgres(conn)
    assert sql(pg_store, "SELECT convalidated FROM pg_constraint "
                         "WHERE conname='wsb_scope_identity_check'") == [
        {"convalidated": False}], "the migration must keep the CHECK NOT VALID"


def test_a_legacy_row_with_an_unknown_workflow_scope_fails_closed(api, pg_store):
    """An owner row the closed union cannot type is a refusal, never a guess."""
    client, vault = api
    seed_session(vault, "sess_bad_scope")
    seed_all_four_owners(pg_store, vault, "sess_bad_scope")
    _write_legacy_binding_row(
        pg_store,
        "UPDATE workflow_session_bindings SET team_session_id=NULL "
        "WHERE session_key=%s AND scope='draft'", ("sess_bad_scope",))
    resp = _revoke(client, "sess_bad_scope")
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"
    assert _session_row(pg_store, "sess_bad_scope")["revoked"] is False


# ── forced rollback ──────────────────────────────────────────────────────────

def test_a_snapshot_failure_rolls_the_whole_transaction_back(api, pg_store, monkeypatch):
    """Snapshot → revoke → unbind is ONE unit: a failing snapshot leaves the session
    usable and every binding in place, and answers a typed 500."""
    client, vault = api
    seed_session(vault, "sess_rollback")
    seed_all_four_owners(pg_store, vault, "sess_rollback")
    import services.api._session_revoke_service as service

    def _boom(conn, descriptor):
        raise RuntimeError("snapshot write exploded")

    monkeypatch.setattr(service, "insert_pending", _boom)
    resp = _revoke(client, "sess_rollback")
    assert resp.status_code == 500, resp.text
    assert resp.json()["code"] == "SESSION_REVOKE_FAILED"
    row = _session_row(pg_store, "sess_rollback")
    assert (row["revoked"], row["status"]) == (False, "captured")
    assert bytes(row["encrypted"]) != b"", "the secret must survive a rolled-back revoke"
    assert sql(pg_store, "SELECT count(*) AS n FROM session_worker_binding "
                         "WHERE session_key=%s", ("sess_rollback",))[0]["n"] == 1
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0


def test_an_unbind_failure_rolls_the_snapshot_back_too(api, pg_store, monkeypatch):
    client, vault = api
    seed_session(vault, "sess_unbind_fail")
    seed_all_four_owners(pg_store, vault, "sess_unbind_fail")
    import services.api._session_revoke_service as service

    def _boom(conn, *, session_key):
        raise RuntimeError("unbind exploded")

    monkeypatch.setattr(service, "unbind_all", _boom)
    resp = _revoke(client, "sess_unbind_fail")
    assert resp.status_code == 500, resp.text
    assert resp.json()["code"] == "SESSION_REVOKE_FAILED"
    assert _session_row(pg_store, "sess_unbind_fail")["revoked"] is False
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0


def test_revoking_twice_reuses_the_first_complete_descriptor(api, pg_store):
    """Recording/workflow owners SURVIVE a revoke, so a second revoke resolves owners
    again. It must REUSE the first (complete, pre-unbind) descriptor — one live grant per
    session, and the delegation fields the first snapshot captured are not lost."""
    client, vault = api
    seed_session(vault, "sess_twice")
    seed_all_four_owners(pg_store, vault, "sess_twice", suffix="_tw")
    first = _revoke(client, "sess_twice").json()["data"]["remediation_id"]
    second = _revoke(client, "sess_twice")
    assert second.status_code == 200, second.text
    assert second.json()["data"]["remediation_id"] == first
    live = sql(pg_store, "SELECT count(*) AS n FROM session_remediations "
                         "WHERE source_session_key=%s AND state='pending'", ("sess_twice",))
    assert live[0]["n"] == 1
    # The reused descriptor still carries the worker binding the first revoke deleted.
    kinds = [t["owner_kind"] for t in descriptor_row(pg_store, first)["binding_targets"]]
    assert kinds.count("worker") == 1


def test_an_already_revoked_legacy_session_without_context_never_guesses(api, pg_store):
    """Legacy revoked state + surviving owners + blank actor → 409, not an invented owner.
    The session was already revoked, so there is no complete snapshot to lean on, and the
    harness refuses rather than minting authority for somebody."""
    client, vault = api
    seed_session(vault, "sess_legacy_revoked", tenant_id=ADMIN_TENANT)
    seed_all_four_owners(pg_store, vault, "sess_legacy_revoked", tenant_id=ADMIN_TENANT,
                         suffix="_lr")
    sql(pg_store, "UPDATE sessions SET revoked=TRUE, status='revoked', actor=NULL "
                  "WHERE key=%s", ("sess_legacy_revoked",))
    resp = _revoke(client, "sess_legacy_revoked", ADMIN)
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "REMEDIATION_CONTEXT_MISSING"
    assert sql(pg_store, "SELECT count(*) AS n FROM session_remediations")[0]["n"] == 0
    # The surviving owner rows are untouched — nothing was guessed or re-pointed.
    assert sql(pg_store, "SELECT count(*) AS n FROM skill_recordings WHERE session_ref=%s",
               ("sess_legacy_revoked",))[0]["n"] == 1


def test_an_already_revoked_session_with_context_still_captures_the_snapshot(api, pg_store):
    """The repair path stays available for a session revoked before this feature existed:
    its surviving owners are snapshotted on the next revoke."""
    client, vault = api
    seed_session(vault, "sess_legacy_ok")
    seed_all_four_owners(pg_store, vault, "sess_legacy_ok", suffix="_lo")
    sql(pg_store, "UPDATE sessions SET revoked=TRUE, status='revoked' WHERE key=%s",
        ("sess_legacy_ok",))
    resp = _revoke(client, "sess_legacy_ok")
    assert resp.status_code == 200, resp.text
    rid = resp.json()["data"]["remediation_id"]
    assert rid
    assert descriptor_row(pg_store, rid)["state"] == "pending"


# ── the run-gate seam ────────────────────────────────────────────────────────

def test_the_seam_hands_the_live_descriptor_id_to_the_run_gate(api, pg_store):
    """End-to-end through the ONE seam: a revoked session's rejection row now carries the
    remediation id, and the whole ``RunSessionOutcome`` stays coherent."""
    from services.runtime.session_probe_types import (
        EvidenceKind,
        ProbeReason,
        TargetSource,
        make_outcome,
    )
    from services.runtime.session_run_gate import build_blocking_rows

    client, vault = api
    seed_session(vault, "sess_seam")
    seed_all_four_owners(pg_store, vault, "sess_seam")
    rid = _revoke(client, "sess_seam").json()["data"]["remediation_id"]
    dead = make_outcome("sess_seam", reason=ProbeReason.REVOKED,
                        target_source=TargetSource.CATALOG,
                        evidence_kind=EvidenceKind.METADATA)
    rows = build_blocking_rows({"sess_seam": dead}, tenant_id=TENANT)
    assert len(rows) == 1
    assert rows[0].remediation_id == rid
    assert rows[0].recommended_action.value == "rebind"


def test_the_seam_answers_none_for_another_tenant(api, pg_store):
    from services.runtime.session_remediation_ref import pending_remediation_id
    from services.runtime.session_run_outcome import RecommendedAction

    client, vault = api
    seed_session(vault, "sess_seam_tenant")
    seed_all_four_owners(pg_store, vault, "sess_seam_tenant")
    _revoke(client, "sess_seam_tenant")
    assert pending_remediation_id(
        tenant_id="longchau", session_key="sess_seam_tenant",
        action=RecommendedAction.REBIND,
    ) is None


@pytest.mark.parametrize("action", ["retry", "configure"])
def test_the_seam_answers_none_for_a_non_remediable_action(api, pg_store, action):
    from services.runtime.session_remediation_ref import pending_remediation_id
    from services.runtime.session_run_outcome import RecommendedAction

    client, vault = api
    seed_session(vault, "sess_seam_action")
    seed_all_four_owners(pg_store, vault, "sess_seam_action")
    _revoke(client, "sess_seam_action")
    assert pending_remediation_id(
        tenant_id=TENANT, session_key="sess_seam_action",
        action=RecommendedAction(action),
    ) is None


def test_the_seam_answers_none_once_the_descriptor_is_terminal(api, pg_store):
    from services.runtime.session_remediation_ref import pending_remediation_id
    from services.runtime.session_run_outcome import RecommendedAction

    client, vault = api
    seed_session(vault, "sess_seam_done")
    seed_all_four_owners(pg_store, vault, "sess_seam_done")
    rid = _revoke(client, "sess_seam_done").json()["data"]["remediation_id"]
    sql(pg_store, "UPDATE session_remediations SET state='applied', applied_at=NOW(), "
                  "destination_session_key=%s WHERE remediation_id=%s", ("sess_new", rid))
    assert pending_remediation_id(
        tenant_id=TENANT, session_key="sess_seam_done", action=RecommendedAction.REBIND,
    ) is None


def test_the_seam_returns_id_for_overdue_pending_audit_marker(api, pg_store):
    from services.runtime.session_remediation_ref import pending_remediation_id
    from services.runtime.session_run_outcome import RecommendedAction

    client, vault = api
    seed_session(vault, "sess_seam_old")
    seed_all_four_owners(pg_store, vault, "sess_seam_old")
    rid = _revoke(client, "sess_seam_old").json()["data"]["remediation_id"]
    sql(pg_store, "UPDATE session_remediations SET created_at = created_at - INTERVAL '31 "
                  "minutes', expires_at = expires_at - INTERVAL '31 minutes' "
                  "WHERE remediation_id=%s", (rid,))
    assert pending_remediation_id(
        tenant_id=TENANT, session_key="sess_seam_old", action=RecommendedAction.REBIND,
    ) == rid


def test_the_seam_still_has_exactly_one_production_call_site():
    """Operation 4 kept the seam contract: nothing else imports the lookup."""
    import pathlib

    services_root = pathlib.Path(__file__).resolve().parents[1]
    callers = [
        str(path.relative_to(services_root))
        for path in sorted(services_root.rglob("*.py"))
        if "tests" not in path.parts
        and path.name != "session_remediation_ref.py"
        and "pending_remediation_id" in path.read_text(encoding="utf-8")
    ]
    assert callers == ["runtime/session_run_gate.py"], callers
