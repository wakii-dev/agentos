"""Destination-session TOCTOU guards for remediation apply, on real PostgreSQL.

Each mutation runs at the liveness-probe seam: phase 1 has already snapshotted the
session, no row lock is held, and phase 3 has not started.  The phase-3 ``FOR UPDATE``
read must reject stale authority/version proof before moving any target or consuming the
descriptor.
"""
from __future__ import annotations

from services.tests._remediation_fixtures import (
    OTHER_PORTAL,
    OTHER_USER,
    OWNER,
    TENANT,
    api,  # noqa: F401 - pytest fixture
    auth,
    descriptor_row,
    seed_all_four_owners,
    seed_session,
    sql,
)
from services.tests._session_gate_fakes import alive_sessions


def _prepare(client, pg_store, vault, source: str, destination: str):
    seed_session(vault, source)
    ids = seed_all_four_owners(pg_store, vault, source, suffix=f"_{source[-6:]}")
    revoked = client.post(f"/sessions/{source}/revoke", headers=auth(client, OWNER))
    assert revoked.status_code == 200, revoked.text
    remediation_id = revoked.json()["data"]["remediation_id"]
    seed_session(vault, destination)
    return remediation_id, ids


def _apply(client, remediation_id: str, destination: str):
    return client.post(
        f"/session-remediations/{remediation_id}/apply",
        json={"destination_session_key": destination},
        headers=auth(client, OWNER),
    )


def _mutate_at_probe(monkeypatch, callback) -> None:
    import services.api._session_remediation_apply as apply_mod

    async def probe_then_mutate(vault, descriptor, destination_key, *, tenant_id):
        callback()

    monkeypatch.setattr(apply_mod, "_assert_destination_live", probe_then_mutate)


def _assert_zero_target_mutations(pg_store, remediation_id: str, ids: dict, source: str,
                                  destination: str) -> None:
    recording = sql(
        pg_store, "SELECT session_ref FROM skill_recordings WHERE id = %s",
        (ids["recording_id"],),
    )[0]
    assert recording["session_ref"] == source
    workflows = sql(
        pg_store,
        "SELECT count(*) AS n FROM workflow_session_bindings WHERE session_key = %s",
        (source,),
    )[0]
    assert workflows["n"] == 2
    assert sql(
        pg_store,
        "SELECT count(*) AS n FROM session_worker_binding WHERE session_key = %s",
        (destination,),
    )[0]["n"] == 0
    assert descriptor_row(pg_store, remediation_id)["state"] == "pending"


def test_owner_transfer_during_probe_is_403_and_moves_nothing(api, pg_store, monkeypatch):
    client, vault = api
    source, destination = "sess_race_owner_src", "sess_race_owner_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store, "UPDATE sessions SET actor = %s WHERE key = %s AND tenant_id = %s",
            (OTHER_USER, destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "REMEDIATION_FORBIDDEN"
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_revoke_during_probe_is_not_ready_and_moves_nothing(api, pg_store, monkeypatch):
    client, vault = api
    source, destination = "sess_race_revoke_src", "sess_race_revoke_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET revoked = TRUE, status = 'revoked' "
            "WHERE key = %s AND tenant_id = %s",
            (destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "SESSION_NOT_READY"
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_recapture_generation_bump_during_probe_requires_retry(api, pg_store, monkeypatch):
    client, vault = api
    source, destination = "sess_race_recapture_src", "sess_race_recapture_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    before = sql(
        pg_store, "SELECT credential_generation FROM sessions WHERE key = %s",
        (destination,),
    )[0]["credential_generation"]

    def recapture() -> None:
        seed_session(vault, destination)

    _mutate_at_probe(monkeypatch, recapture)
    response = _apply(client, rid, destination)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "SESSION_NOT_READY"
    after = sql(
        pg_store, "SELECT credential_generation FROM sessions WHERE key = %s",
        (destination,),
    )[0]["credential_generation"]
    assert after == before + 1, "the seam must exercise a real credential replacement"
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_portal_change_during_probe_is_typed_mismatch_and_moves_nothing(
    api, pg_store, monkeypatch
):
    client, vault = api
    source, destination = "sess_race_portal_src", "sess_race_portal_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET source_system = %s WHERE key = %s AND tenant_id = %s",
            (OTHER_PORTAL, destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "SOURCE_SYSTEM_MISMATCH"
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_unchanged_destination_proof_applies_atomically(api, pg_store, monkeypatch):
    client, vault = api
    source, destination = "sess_race_stable_src", "sess_race_stable_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    alive_sessions(monkeypatch)

    response = _apply(client, rid, destination)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["updated"] == {
        "recordings": 1,
        "workflow_bindings": 2,
        "worker_bindings": 1,
    }
    assert descriptor_row(pg_store, rid)["state"] == "applied"
    assert sql(
        pg_store, "SELECT session_ref FROM skill_recordings WHERE id = %s",
        (ids["recording_id"],),
    )[0]["session_ref"] == destination


def _assert_not_ready_problem(response) -> None:
    assert response.status_code == 409, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 409
    assert body["code"] == "SESSION_NOT_READY"
    assert body["category"] == "conflict"
    assert body["type"].endswith("/session-not-ready")
    assert body["session_outcomes"] == []
    assert body["retryable"] is False
    assert body["trace_id"]


def test_status_only_drift_during_probe_is_not_ready_and_moves_nothing(
    api, pg_store, monkeypatch
):
    client, vault = api
    source, destination = "sess_race_status_src", "sess_race_status_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET status = 'active' WHERE key = %s AND tenant_id = %s",
            (destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    _assert_not_ready_problem(response)
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_expires_at_drift_during_probe_is_not_ready_and_moves_nothing(
    api, pg_store, monkeypatch
):
    client, vault = api
    source, destination = "sess_race_expiry_src", "sess_race_expiry_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET expires_at = clock_timestamp() + INTERVAL '2 hours' "
            "WHERE key = %s AND tenant_id = %s",
            (destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    _assert_not_ready_problem(response)
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_derived_expiry_crossing_during_probe_is_not_ready_and_moves_nothing(
    api, pg_store, monkeypatch
):
    """The stored timestamp is unchanged; only PostgreSQL's derived expiry flips."""
    import time

    client, vault = api
    source, destination = "sess_race_elapsed_src", "sess_race_elapsed_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    sql(
        pg_store,
        "UPDATE sessions SET expires_at = clock_timestamp() + INTERVAL '250 milliseconds' "
        "WHERE key = %s AND tenant_id = %s",
        (destination, TENANT),
    )
    _mutate_at_probe(monkeypatch, lambda: time.sleep(0.4))

    response = _apply(client, rid, destination)
    _assert_not_ready_problem(response)
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_tenant_identity_drift_during_probe_is_not_ready_and_moves_nothing(
    api, pg_store, monkeypatch
):
    """Changing tenant makes the exact key+tenant phase-3 snapshot disappear."""
    from services.tests._remediation_fixtures import FOREIGN_TENANT

    client, vault = api
    source, destination = "sess_race_tenant_src", "sess_race_tenant_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET tenant_id = %s WHERE key = %s AND tenant_id = %s",
            (FOREIGN_TENANT, destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    _assert_not_ready_problem(response)
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)


def test_key_identity_drift_during_probe_is_not_ready_and_moves_nothing(
    api, pg_store, monkeypatch
):
    """Changing the primary key invalidates the destination identity proof."""
    client, vault = api
    source, destination = "sess_race_key_src", "sess_race_key_dst"
    rid, ids = _prepare(client, pg_store, vault, source, destination)
    _mutate_at_probe(
        monkeypatch,
        lambda: sql(
            pg_store,
            "UPDATE sessions SET key = %s WHERE key = %s AND tenant_id = %s",
            (destination + "_moved", destination, TENANT),
        ),
    )

    response = _apply(client, rid, destination)
    _assert_not_ready_problem(response)
    _assert_zero_target_mutations(pg_store, rid, ids, source, destination)
