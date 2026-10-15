"""Lossless legacy-expired remediation reconciliation on real PostgreSQL.

The migration must revive the ORIGINAL immutable snapshot once, never reconstruct targets
from rows left after revoke, and never let duplicate losers reappear on a later boot.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from services.runtime.session_remediation import RecordingTarget, build_remediation
from services.runtime.session_remediation_store import insert_pending
from services.tests._remediation_fixtures import (
    ADMIN,
    OWNER,
    PORTAL,
    TENANT,
    api,  # noqa: F401 - pytest fixture
    auth,
    descriptor_row,
    expected_targets,
    seed_all_four_owners,
    seed_session,
    sql,
)
from services.tests._session_gate_fakes import alive_sessions


def _run_reconciliation(pg_store) -> None:
    import psycopg

    from services.runtime.migrations.session_remediations_legacy_reconcile import (
        apply_postgres,
    )

    with psycopg.connect(pg_store.dsn) as conn:
        apply_postgres(conn)


def _insert_expired(
    pg_store,
    *,
    remediation_id: str,
    source: str,
    created_at: datetime,
    recording_id: str,
) -> None:
    descriptor = build_remediation(
        remediation_id=remediation_id,
        action="rebind",
        tenant_id=TENANT,
        owner_subject=OWNER,
        source_session_key=source,
        source_system=PORTAL,
        targets=[RecordingTarget(recording_id=recording_id)],
        return_to="/sessions",
        created_at=created_at,
    )
    with pg_store._conn() as conn:
        insert_pending(conn, descriptor)
        conn.execute(
            "UPDATE session_remediations SET state = 'expired' "
            "WHERE remediation_id = %s",
            (remediation_id,),
        )


def _state_rows(pg_store, source: str) -> list[dict]:
    return sql(
        pg_store,
        "SELECT remediation_id::text AS remediation_id, state, binding_targets, "
        "target_set_hash, created_at, expires_at, legacy_reconciled_at "
        "FROM session_remediations WHERE tenant_id = %s AND source_session_key = %s "
        "ORDER BY created_at, remediation_id",
        (TENANT, source),
    )


def test_preexisting_expired_full_snapshot_runs_gets_applies_and_replays_once(
    api, pg_store, monkeypatch
):
    """DB → run refusal → GET/panel → apply every target → replay conflict."""
    from services.runtime.session_probe_types import (
        EvidenceKind,
        ProbeReason,
        TargetSource,
        make_outcome,
    )
    from services.runtime.session_run_gate import build_blocking_rows

    client, vault = api
    source, destination = "sess_legacy_full_src", "sess_legacy_full_dst"
    seed_session(vault, source)
    ids = seed_all_four_owners(pg_store, vault, source, suffix="_legacy_full")
    revoked = client.post(f"/sessions/{source}/revoke", headers=auth(client, OWNER))
    assert revoked.status_code == 200, revoked.text
    original_id = revoked.json()["data"]["remediation_id"]
    sql(
        pg_store,
        "UPDATE session_remediations SET state = 'expired' WHERE remediation_id = %s",
        (original_id,),
    )
    before = descriptor_row(pg_store, original_id)
    assert before["binding_targets"] == expected_targets(ids)
    assert before["state"] == "expired"

    _run_reconciliation(pg_store)
    restored = descriptor_row(pg_store, original_id)
    assert restored["state"] == "pending"
    for immutable in (
        "tenant_id",
        "owner_subject",
        "action",
        "source_session_key",
        "source_system",
        "binding_targets",
        "return_to",
        "target_set_hash",
        "created_at",
        "expires_at",
    ):
        assert restored[immutable] == before[immutable]
    from services.runtime.session_remediation import normalize_targets, target_counts

    assert target_counts(normalize_targets(restored["binding_targets"])) == {
        "recordings": 1,
        "workflow_bindings": 2,
        "worker_bindings": 1,
    }

    dead = make_outcome(
        source,
        reason=ProbeReason.REVOKED,
        target_source=TargetSource.CATALOG,
        evidence_kind=EvidenceKind.METADATA,
    )
    refusal = build_blocking_rows({source: dead}, tenant_id=TENANT)
    assert len(refusal) == 1
    assert refusal[0].remediation_id == original_id

    loaded = client.get(
        f"/session-remediations/{original_id}", headers=auth(client, OWNER)
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["data"]["binding_targets"] == expected_targets(ids)

    seed_session(vault, destination)
    alive_sessions(monkeypatch)
    applied = client.post(
        f"/session-remediations/{original_id}/apply",
        json={"destination_session_key": destination},
        headers=auth(client, OWNER),
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["data"]["updated"] == {
        "recordings": 1,
        "workflow_bindings": 2,
        "worker_bindings": 1,
    }
    assert sql(
        pg_store,
        "SELECT count(*) AS n FROM skill_recordings WHERE id = %s AND session_ref = %s",
        (ids["recording_id"], destination),
    )[0]["n"] == 1
    assert sql(
        pg_store,
        "SELECT count(*) AS n FROM workflow_session_bindings WHERE session_key = %s",
        (destination,),
    )[0]["n"] == 2
    direct = sql(
        pg_store,
        "SELECT service_eligible, authorized_by, bound_by FROM session_worker_binding "
        "WHERE session_key = %s AND worker_id = %s",
        (destination, ids["direct_worker"]),
    )
    assert len(direct) == 1
    assert (direct[0]["service_eligible"], direct[0]["authorized_by"], direct[0]["bound_by"]) == (
        True,
        ADMIN,
        OWNER,
    )

    second = client.post(
        f"/session-remediations/{original_id}/apply",
        json={"destination_session_key": destination},
        headers=auth(client, OWNER),
    )
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "REMEDIATION_ALREADY_APPLIED"
    assert descriptor_row(pg_store, original_id)["destination_session_key"] == destination


def test_duplicate_expired_rows_choose_created_at_then_id_and_never_revive(pg_store):
    base = datetime(2026, 7, 1, 8, 0, tzinfo=timezone.utc)
    groups = {
        "sess_legacy_created_order": [
            ("00000000-0000-0000-0000-000000000002", base, "rec_original"),
            ("00000000-0000-0000-0000-000000000001", base + timedelta(seconds=1), "rec_later"),
        ],
        "sess_legacy_id_tie": [
            ("00000000-0000-0000-0000-000000000012", base, "rec_high_id"),
            ("00000000-0000-0000-0000-000000000011", base, "rec_low_id"),
        ],
    }
    for source, rows in groups.items():
        for remediation_id, created_at, recording_id in rows:
            _insert_expired(
                pg_store,
                remediation_id=remediation_id,
                source=source,
                created_at=created_at,
                recording_id=recording_id,
            )
    before = {source: _state_rows(pg_store, source) for source in groups}

    _run_reconciliation(pg_store)
    created_rows = _state_rows(pg_store, "sess_legacy_created_order")
    tie_rows = _state_rows(pg_store, "sess_legacy_id_tie")
    assert [(r["remediation_id"], r["state"]) for r in created_rows] == [
        ("00000000-0000-0000-0000-000000000002", "pending"),
        ("00000000-0000-0000-0000-000000000001", "expired"),
    ]
    assert [(r["remediation_id"], r["state"]) for r in tie_rows] == [
        ("00000000-0000-0000-0000-000000000011", "pending"),
        ("00000000-0000-0000-0000-000000000012", "expired"),
    ]
    assert all(r["legacy_reconciled_at"] is not None for r in created_rows + tie_rows)
    for source, old_rows in before.items():
        new_rows = _state_rows(pg_store, source)
        old_immutable = {
            r["remediation_id"]: (r["binding_targets"], r["target_set_hash"], r["created_at"], r["expires_at"])
            for r in old_rows
        }
        assert {
            r["remediation_id"]: (r["binding_targets"], r["target_set_hash"], r["created_at"], r["expires_at"])
            for r in new_rows
        } == old_immutable

    for winner in (
        "00000000-0000-0000-0000-000000000002",
        "00000000-0000-0000-0000-000000000011",
    ):
        sql(
            pg_store,
            "UPDATE session_remediations SET state = 'applied', applied_at = NOW(), "
            "destination_session_key = %s WHERE remediation_id = %s",
            (f"dest_{winner[-2:]}", winner),
        )
    _run_reconciliation(pg_store)
    assert [r["state"] for r in _state_rows(pg_store, "sess_legacy_created_order")] == [
        "applied",
        "expired",
    ]
    assert [r["state"] for r in _state_rows(pg_store, "sess_legacy_id_tie")] == [
        "applied",
        "expired",
    ]


def test_pending_competitor_wins_and_legacy_expired_stays_skipped(pg_store):
    source = "sess_legacy_pending_competitor"
    base = datetime(2026, 7, 1, 8, 0, tzinfo=timezone.utc)
    old_id = "00000000-0000-0000-0000-000000000021"
    pending_id = "00000000-0000-0000-0000-000000000022"
    _insert_expired(
        pg_store,
        remediation_id=old_id,
        source=source,
        created_at=base,
        recording_id="rec_old",
    )
    pending = build_remediation(
        remediation_id=pending_id,
        action="rebind",
        tenant_id=TENANT,
        owner_subject=OWNER,
        source_session_key=source,
        source_system=PORTAL,
        targets=[RecordingTarget(recording_id="rec_pending")],
        return_to="/sessions",
        created_at=base + timedelta(minutes=1),
    )
    with pg_store._conn() as conn:
        insert_pending(conn, pending)

    _run_reconciliation(pg_store)
    rows = {r["remediation_id"]: r for r in _state_rows(pg_store, source)}
    assert rows[old_id]["state"] == "expired"
    assert rows[old_id]["legacy_reconciled_at"] is not None
    assert rows[pending_id]["state"] == "pending"

    sql(
        pg_store,
        "UPDATE session_remediations SET state = 'applied', applied_at = NOW(), "
        "destination_session_key = %s WHERE remediation_id = %s",
        ("sess_competitor_dest", pending_id),
    )
    _run_reconciliation(pg_store)
    rows = {r["remediation_id"]: r for r in _state_rows(pg_store, source)}
    assert rows[old_id]["state"] == "expired", "a skipped legacy loser must never revive"
    assert rows[pending_id]["state"] == "applied"


def test_applied_competitor_wins_and_legacy_expired_never_revives(pg_store):
    source = "sess_legacy_applied_competitor"
    base = datetime(2026, 7, 1, 8, 0, tzinfo=timezone.utc)
    old_id = "00000000-0000-0000-0000-000000000031"
    applied_id = "00000000-0000-0000-0000-000000000032"
    _insert_expired(
        pg_store,
        remediation_id=old_id,
        source=source,
        created_at=base,
        recording_id="rec_original_expired",
    )
    applied = build_remediation(
        remediation_id=applied_id,
        action="rebind",
        tenant_id=TENANT,
        owner_subject=OWNER,
        source_session_key=source,
        source_system=PORTAL,
        targets=[RecordingTarget(recording_id="rec_applied")],
        return_to="/sessions",
        created_at=base + timedelta(minutes=1),
    )
    with pg_store._conn() as conn:
        insert_pending(conn, applied)
        conn.execute(
            "UPDATE session_remediations SET state = 'applied', applied_at = NOW(), "
            "destination_session_key = %s WHERE remediation_id = %s",
            ("sess_applied_destination", applied_id),
        )

    _run_reconciliation(pg_store)
    rows = {r["remediation_id"]: r for r in _state_rows(pg_store, source)}
    assert rows[old_id]["state"] == "expired"
    assert rows[old_id]["legacy_reconciled_at"] is not None
    assert rows[applied_id]["state"] == "applied"

    _run_reconciliation(pg_store)
    rows = {r["remediation_id"]: r for r in _state_rows(pg_store, source)}
    assert rows[old_id]["state"] == "expired"
    assert rows[applied_id]["state"] == "applied"
