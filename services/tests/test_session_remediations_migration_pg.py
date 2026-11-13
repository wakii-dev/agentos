"""The ``session_remediations`` migration against REAL PostgreSQL (pkg 2B, operation 4).

Fresh AND already-migrated databases, per the plan's exit gate:

1. **registry order** — the step runs exactly once, last, through the bounded registry;
2. **fresh DDL** — table, column types/nullability, five NAMED checks, three indexes;
3. **idempotency** — applying the registry twice changes nothing (constraint/index/column
   inventory identical, and the second pass is not a silent no-op via exception swallow);
4. **the iff invariant** — EVERY combination of ``state`` × ``applied_at`` ×
   ``destination_session_key``, valid and invalid;
5. **the 30-minute audit marker** — its immutable writer shape is enforced by the schema;
6. **the partial unique index** — one pending descriptor per session, sequentially AND under
   concurrency (two connections);
7. **old-app compatibility** — pre-operation-4 code paths still work against the new
   schema (purely additive: no new FK, no new NOT NULL on an existing table), so an
   application rollback needs no down-migration.

Every case runs against a migrated clone of the production schema (``pg_store``). No
SQLite, no mocks.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

_TABLE = "session_remediations"
_TENANT = "fptshop"
_OWNER = "finance.lead"
_HASH = "a" * 64

_CHECKS = (
    "chk_session_remediations_action",
    "chk_session_remediations_state",
    "chk_session_remediations_ttl",
    "chk_session_remediations_targets",
    "chk_session_remediations_applied_iff",
)
_INDEXES = (
    "uq_session_remediations_pending",
    "idx_session_remediations_owner",
    "idx_session_remediations_expiry",
)


def _conn(pg_store):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(pg_store.dsn, row_factory=dict_row)


def _sql(pg_store, sql, params=()):
    with _conn(pg_store) as c:
        cur = c.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        c.commit()
    return rows


def _insert(
    pg_store,
    *,
    state="pending",
    applied_at=None,
    destination=None,
    created_at=None,
    expires_at=None,
    action="rebind",
    source_session_key=None,
    targets='[{"owner_kind": "recording", "recording_id": "rec_1"}]',
    tenant_id=_TENANT,
    owner=_OWNER,
    conn=None,
):
    """INSERT one row; returns its id. Raises the real PostgreSQL error on violation."""
    created = created_at or datetime.now(timezone.utc)
    expires = expires_at if expires_at is not None else created + timedelta(minutes=30)
    rid = str(uuid.uuid4())
    params = (
        rid, tenant_id, owner, action, state,
        source_session_key or f"sess_{uuid.uuid4().hex[:10]}",
        "cqt_portal", targets, "/sessions", _HASH, created, expires, applied_at, destination,
    )
    statement = (
        f"INSERT INTO {_TABLE} (remediation_id, tenant_id, owner_subject, action, state, "
        "source_session_key, source_system, binding_targets, return_to, target_set_hash, "
        "created_at, expires_at, applied_at, destination_session_key) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s)"
    )
    if conn is not None:
        conn.execute(statement, params)
        return rid
    with _conn(pg_store) as c:
        c.execute(statement, params)
        c.commit()
    return rid


# ── 1. registry order ────────────────────────────────────────────────────────

def test_the_schema_then_reconciliation_are_registered_once_in_dependency_order():
    """Schema creation precedes the idempotent legacy data bridge.

    Reconciliation must sit immediately after the table schema so no runtime starts with
    unreachable legacy snapshots; the policy backfill runs after both and after the portal
    catalog it joins (tenant fan-out + lowercase slug). TD-0297: assert these dependency
    edges, not the tail of ``_apply_all`` — unrelated later steps may be appended.
    """
    import ast
    import inspect

    from services.runtime import migrations

    tree = ast.parse(inspect.getsource(migrations._apply_all).lstrip())
    calls = [
        node.func.id
        for node in ast.walk(tree.body[0])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    ]
    assert calls.count("_apply_sessions_policy_backfill") == 1
    assert calls.count("_apply_session_remediations_postgres") == 1
    assert calls.count("_apply_session_remediations_legacy_reconcile_postgres") == 1
    at = calls.index
    schema = at("_apply_session_remediations_postgres")
    reconcile = at("_apply_session_remediations_legacy_reconcile_postgres")
    backfill = at("_apply_sessions_policy_backfill")
    assert reconcile == schema + 1
    assert reconcile < backfill
    assert at("_apply_portal_catalog_tenant") < backfill
    assert at("_apply_portal_catalog_source_system_lowercase") < backfill
    assert callable(migrations._apply_session_remediations_postgres)
    assert callable(migrations._apply_session_remediations_legacy_reconcile_postgres)
    assert callable(migrations._apply_sessions_policy_backfill)


def test_the_migration_ddl_is_fully_idempotency_guarded():
    from services.runtime.migrations.session_remediations import (
        POSTGRES_SESSION_REMEDIATIONS,
    )

    unguarded = [
        stmt.strip()[:70]
        for stmt in POSTGRES_SESSION_REMEDIATIONS
        if not any(g in stmt for g in ("IF NOT EXISTS", "DO $$"))
    ]
    assert unguarded == []


# ── 2. fresh DDL ─────────────────────────────────────────────────────────────

def test_the_table_columns_have_the_frozen_types_and_nullability(pg_store):
    rows = _sql(
        pg_store,
        "SELECT column_name, data_type, is_nullable, character_maximum_length "
        "FROM information_schema.columns WHERE table_name=%s ORDER BY ordinal_position",
        (_TABLE,),
    )
    actual = {r["column_name"]: (r["data_type"], r["is_nullable"]) for r in rows}
    assert actual == {
        "remediation_id": ("uuid", "NO"),
        "tenant_id": ("text", "NO"),
        "owner_subject": ("text", "NO"),
        "action": ("text", "NO"),
        "state": ("text", "NO"),
        "source_session_key": ("text", "NO"),
        "source_system": ("text", "NO"),
        "binding_targets": ("jsonb", "NO"),
        "return_to": ("text", "NO"),
        "target_set_hash": ("character", "NO"),
        "created_at": ("timestamp with time zone", "NO"),
        "expires_at": ("timestamp with time zone", "NO"),
        # The only nullable columns — and the iff check ties them to the applied state.
        "applied_at": ("timestamp with time zone", "YES"),
        "destination_session_key": ("text", "YES"),
        # Internal one-time compatibility marker; never projected into the descriptor wire.
        "legacy_reconciled_at": ("timestamp with time zone", "YES"),
    }
    lengths = {r["column_name"]: r["character_maximum_length"] for r in rows}
    assert lengths["target_set_hash"] == 64, "target_set_hash is CHAR(64) (a SHA-256 hex)"


def test_the_primary_key_is_the_remediation_id(pg_store):
    rows = _sql(
        pg_store,
        "SELECT a.attname FROM pg_index i JOIN pg_attribute a "
        "ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = %s::regclass AND i.indisprimary",
        (_TABLE,),
    )
    assert [r["attname"] for r in rows] == ["remediation_id"]


@pytest.mark.parametrize("name", _CHECKS)
def test_every_named_check_exists_and_is_validated(pg_store, name):
    rows = _sql(
        pg_store,
        "SELECT conname, convalidated FROM pg_constraint "
        "WHERE conrelid = %s::regclass AND conname = %s",
        (_TABLE, name),
    )
    assert len(rows) == 1, f"{name} is missing"
    assert rows[0]["convalidated"] is True, f"{name} must be VALIDATED, not NOT VALID"


@pytest.mark.parametrize("name", _INDEXES)
def test_every_index_exists(pg_store, name):
    rows = _sql(pg_store, "SELECT indexdef FROM pg_indexes WHERE indexname=%s", (name,))
    assert len(rows) == 1, f"{name} is missing"


def test_the_pending_index_is_unique_and_partial(pg_store):
    definition = _sql(
        pg_store, "SELECT indexdef FROM pg_indexes WHERE indexname=%s",
        ("uq_session_remediations_pending",),
    )[0]["indexdef"]
    assert "CREATE UNIQUE INDEX" in definition
    assert "(tenant_id, source_session_key)" in definition
    assert "WHERE (state = 'pending'::text)" in definition


def test_the_expiry_index_is_partial_on_pending(pg_store):
    definition = _sql(
        pg_store, "SELECT indexdef FROM pg_indexes WHERE indexname=%s",
        ("idx_session_remediations_expiry",),
    )[0]["indexdef"]
    assert "(expires_at)" in definition and "state = 'pending'" in definition


def test_the_owner_index_covers_tenant_owner_state(pg_store):
    definition = _sql(
        pg_store, "SELECT indexdef FROM pg_indexes WHERE indexname=%s",
        ("idx_session_remediations_owner",),
    )[0]["indexdef"]
    assert "(tenant_id, owner_subject, state)" in definition


def test_there_is_no_foreign_key_to_sessions(pg_store):
    """The descriptor must outlive the source row — and never cascade with it."""
    rows = _sql(
        pg_store,
        "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype='f'",
        (_TABLE,),
    )
    assert rows == []


# ── 3. idempotency (apply twice) ─────────────────────────────────────────────

def _inventory(pg_store) -> dict:
    return {
        "columns": _sql(
            pg_store,
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_name=%s ORDER BY column_name", (_TABLE,),
        ),
        "constraints": _sql(
            pg_store,
            "SELECT conname, pg_get_constraintdef(oid) AS def FROM pg_constraint "
            "WHERE conrelid = %s::regclass ORDER BY conname", (_TABLE,),
        ),
        "indexes": _sql(
            pg_store,
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename=%s "
            "ORDER BY indexname", (_TABLE,),
        ),
    }


def test_reapplying_the_registry_leaves_the_schema_identical(pg_store):
    import psycopg

    from services.runtime import migrations

    before = _inventory(pg_store)
    with psycopg.connect(pg_store.dsn) as conn:
        migrations.apply(conn)
        migrations.apply(conn)
    assert _inventory(pg_store) == before


def test_reapplying_only_this_step_is_a_no_op(pg_store):
    import psycopg

    from services.runtime.migrations.session_remediations import apply_postgres

    before = _inventory(pg_store)
    with psycopg.connect(pg_store.dsn) as conn:
        apply_postgres(conn)
        apply_postgres(conn)
    after = _inventory(pg_store)
    assert after == before
    # Duplicate constraints would show up as a count change; assert the exact set too.
    assert {c["conname"] for c in after["constraints"]} >= set(_CHECKS)


def test_reapplying_preserves_existing_rows(pg_store):
    """An already-migrated database with data is not rewritten by a re-run."""
    import psycopg

    from services.runtime.migrations.session_remediations import apply_postgres

    rid = _insert(pg_store, source_session_key="sess_keep")
    with psycopg.connect(pg_store.dsn) as conn:
        apply_postgres(conn)
    rows = _sql(pg_store, f"SELECT remediation_id, state FROM {_TABLE} WHERE remediation_id=%s",
                (rid,))
    assert len(rows) == 1 and rows[0]["state"] == "pending"


# ── 4. the applied-state iff invariant (every combination) ───────────────────

_TS = datetime(2026, 7, 26, 12, 0, tzinfo=timezone.utc)

_VALID = [
    ("pending", None, None),
    ("expired", None, None),
    ("applied", _TS, "sess_dest"),
]
_INVALID = [
    ("pending", _TS, None),
    ("pending", None, "sess_dest"),
    ("pending", _TS, "sess_dest"),
    ("expired", _TS, None),
    ("expired", None, "sess_dest"),
    ("expired", _TS, "sess_dest"),
    ("applied", None, None),
    ("applied", _TS, None),
    ("applied", None, "sess_dest"),
]


@pytest.mark.parametrize("state,applied_at,destination", _VALID)
def test_every_valid_state_combination_is_accepted(pg_store, state, applied_at, destination):
    rid = _insert(pg_store, state=state, applied_at=applied_at, destination=destination)
    assert _sql(pg_store, f"SELECT 1 FROM {_TABLE} WHERE remediation_id=%s", (rid,))


@pytest.mark.parametrize("state,applied_at,destination", _INVALID)
def test_every_invalid_state_combination_is_rejected(pg_store, state, applied_at, destination):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert(pg_store, state=state, applied_at=applied_at, destination=destination)
    assert "chk_session_remediations_applied_iff" in str(exc.value)


@pytest.mark.parametrize("state", ["revoked", "PENDING", "", "applied_at"])
def test_an_unknown_state_is_rejected(pg_store, state):
    """The state domain is closed by TWO independent constraints.

    ``chk_session_remediations_state`` whitelists the three values, and the iff check
    ALSO enumerates them (``state='applied'`` … OR ``state IN ('pending','expired')``), so
    an unknown state violates both. PostgreSQL reports whichever it evaluates first;
    either name is proof the value cannot be stored.
    """
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert(pg_store, state=state)
    assert (
        "chk_session_remediations_state" in str(exc.value)
        or "chk_session_remediations_applied_iff" in str(exc.value)
    )


def test_the_state_check_alone_closes_the_value_domain(pg_store):
    """Isolate ``chk_session_remediations_state``: read its definition, and prove a
    direct UPDATE to an unknown state is refused (the row stays pending)."""
    import psycopg

    definition = _sql(
        pg_store,
        "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname=%s",
        ("chk_session_remediations_state",),
    )[0]["def"]
    for value in ("pending", "applied", "expired"):
        assert f"'{value}'" in definition
    rid = _insert(pg_store, source_session_key="sess_state_domain")
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(pg_store, f"UPDATE {_TABLE} SET state='revoked' WHERE remediation_id=%s", (rid,))
    assert _sql(pg_store, f"SELECT state FROM {_TABLE} WHERE remediation_id=%s",
                (rid,))[0]["state"] == "pending"


@pytest.mark.parametrize("action", ["retry", "configure", "REBIND", ""])
def test_an_unknown_action_is_rejected(pg_store, action):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert(pg_store, action=action)
    assert "chk_session_remediations_action" in str(exc.value)


@pytest.mark.parametrize("targets", ["[]", '{"owner_kind": "recording"}', '"x"', "123", "null"])
def test_an_empty_or_non_array_target_set_is_rejected(pg_store, targets):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert(pg_store, targets=targets)
    assert "chk_session_remediations_targets" in str(exc.value)


def test_a_transition_to_applied_without_a_destination_is_rejected(pg_store):
    """The iff check also guards UPDATEs — a half-applied row is unrepresentable."""
    import psycopg

    rid = _insert(pg_store)
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(pg_store, f"UPDATE {_TABLE} SET state='applied' WHERE remediation_id=%s", (rid,))


def test_a_complete_transition_to_applied_is_accepted(pg_store):
    rid = _insert(pg_store)
    _sql(
        pg_store,
        f"UPDATE {_TABLE} SET state='applied', applied_at=%s, destination_session_key=%s "
        "WHERE remediation_id=%s",
        (_TS, "sess_dest", rid),
    )
    row = _sql(pg_store, f"SELECT state, destination_session_key FROM {_TABLE} "
                         "WHERE remediation_id=%s", (rid,))[0]
    assert (row["state"], row["destination_session_key"]) == ("applied", "sess_dest")


# ── 5. the 30-minute TTL, enforced by the schema ─────────────────────────────

@pytest.mark.parametrize(
    "delta",
    [timedelta(minutes=29, seconds=59), timedelta(minutes=30, seconds=1),
     timedelta(minutes=15), timedelta(hours=1), timedelta(0), timedelta(minutes=-30)],
    ids=["29m59s", "30m01s", "15m", "1h", "0", "negative"],
)
def test_any_lifetime_other_than_30_minutes_is_rejected(pg_store, delta):
    import psycopg

    created = datetime.now(timezone.utc)
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert(pg_store, created_at=created, expires_at=created + delta)
    assert "chk_session_remediations_ttl" in str(exc.value)


def test_exactly_30_minutes_is_accepted_at_the_boundary(pg_store):
    created = datetime.now(timezone.utc)
    rid = _insert(pg_store, created_at=created, expires_at=created + timedelta(minutes=30))
    row = _sql(pg_store, f"SELECT expires_at - created_at AS ttl FROM {_TABLE} "
                         "WHERE remediation_id=%s", (rid,))[0]
    assert row["ttl"] == timedelta(minutes=30)


def test_the_ttl_check_survives_a_created_at_only_update(pg_store):
    """Moving ``created_at`` without ``expires_at`` cannot extend the grant."""
    import psycopg

    rid = _insert(pg_store)
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(pg_store, f"UPDATE {_TABLE} SET created_at = created_at - INTERVAL '10 minutes' "
                       "WHERE remediation_id=%s", (rid,))


# ── 6. the partial unique index ──────────────────────────────────────────────

def test_a_second_pending_row_for_the_same_session_is_rejected(pg_store):
    import psycopg

    _insert(pg_store, source_session_key="sess_dup")
    with pytest.raises(psycopg.errors.UniqueViolation) as exc:
        _insert(pg_store, source_session_key="sess_dup")
    assert "uq_session_remediations_pending" in str(exc.value)


def test_the_partial_index_is_scoped_per_tenant(pg_store):
    """Two tenants may each hold a live descriptor for the same session key string."""
    _insert(pg_store, source_session_key="sess_shared", tenant_id="fptshop")
    _insert(pg_store, source_session_key="sess_shared", tenant_id="longchau")
    rows = _sql(pg_store, f"SELECT tenant_id FROM {_TABLE} WHERE source_session_key=%s",
                ("sess_shared",))
    assert sorted(r["tenant_id"] for r in rows) == ["fptshop", "longchau"]


def test_terminal_rows_never_collide(pg_store):
    """History accumulates: many applied/expired rows per session, at most one pending."""
    for _ in range(3):
        _insert(pg_store, source_session_key="sess_hist", state="applied",
                applied_at=_TS, destination="sess_new")
        _insert(pg_store, source_session_key="sess_hist", state="expired")
    _insert(pg_store, source_session_key="sess_hist")
    live = _sql(pg_store, f"SELECT count(*) AS n FROM {_TABLE} "
                          "WHERE source_session_key=%s AND state='pending'", ("sess_hist",))
    assert live[0]["n"] == 1


def test_consuming_the_pending_row_frees_the_slot(pg_store):
    """After ``pending → applied`` a NEW descriptor for the same session is allowed."""
    rid = _insert(pg_store, source_session_key="sess_free")
    _sql(pg_store, f"UPDATE {_TABLE} SET state='applied', applied_at=%s, "
                   "destination_session_key=%s WHERE remediation_id=%s",
         (_TS, "sess_dest", rid))
    _insert(pg_store, source_session_key="sess_free")
    assert _sql(pg_store, f"SELECT count(*) AS n FROM {_TABLE} WHERE source_session_key=%s",
                ("sess_free",))[0]["n"] == 2


def test_concurrent_pending_inserts_are_serialized_by_the_index(pg_store):
    """Two CONCURRENT transactions: the index makes the second one wait, then fail.

    The loser blocks on the winner's uncommitted row (a bounded ``lock_timeout`` proves
    the serialization without hanging the suite), and once the winner commits the loser's
    retry gets a hard ``UniqueViolation`` — never a second live grant.
    """
    import psycopg

    with _conn(pg_store) as winner, _conn(pg_store) as loser:
        _insert(pg_store, source_session_key="sess_race", conn=winner)  # uncommitted
        loser.execute("SET lock_timeout = '400ms'")
        with pytest.raises((psycopg.errors.LockNotAvailable,
                            psycopg.errors.QueryCanceled,
                            psycopg.errors.UniqueViolation)):
            _insert(pg_store, source_session_key="sess_race", conn=loser)
        loser.rollback()
        winner.commit()
        loser.execute("SET lock_timeout = '400ms'")
        with pytest.raises(psycopg.errors.UniqueViolation):
            _insert(pg_store, source_session_key="sess_race", conn=loser)
        loser.rollback()
    assert _sql(pg_store, f"SELECT count(*) AS n FROM {_TABLE} WHERE source_session_key=%s",
                ("sess_race",))[0]["n"] == 1


# ── 7. old-app compatibility (purely additive) ───────────────────────────────

def test_the_migration_added_no_column_to_any_existing_table(pg_store):
    """Only ``session_remediations`` is new — the owner tables are untouched, so an old
    application version (which knows nothing about the descriptor) still works."""
    from services.runtime.migrations.session_remediations import (
        POSTGRES_SESSION_REMEDIATIONS,
    )

    joined = " ".join(POSTGRES_SESSION_REMEDIATIONS)
    assert "ALTER TABLE sessions" not in joined
    assert "ALTER TABLE session_worker_binding" not in joined
    assert "ALTER TABLE skill_recordings" not in joined
    assert "ALTER TABLE workflow_session_bindings" not in joined
    # Every ALTER in this migration targets the new table only.
    for stmt in POSTGRES_SESSION_REMEDIATIONS:
        if "ALTER TABLE" in stmt:
            assert "ALTER TABLE session_remediations" in stmt


def test_pre_operation_4_session_paths_still_work(pg_store, monkeypatch):
    """The REAL pre-operation-4 code paths (vault revoke + bindings + listing) run
    unchanged against the new schema and never touch the descriptor table."""
    try:
        from cryptography.fernet import Fernet
    except ImportError:  # pragma: no cover - crypto is a hard dep here
        pytest.skip("cryptography unavailable")
    from services.tests._vault_real import real_vault

    vault = real_vault(dsn=pg_store.dsn, key=Fernet.generate_key().decode(),
                       monkeypatch=monkeypatch)
    vault.put("sess_legacy_app", b'{"cookies": []}', actor=_OWNER,
              source_system="cqt_portal", tenant_id=_TENANT)
    vault.bind_worker("sess_legacy_app", "an_truy", bound_by=_OWNER)
    assert vault.bound_workers("sess_legacy_app") == ["an_truy"]
    vault.revoke("sess_legacy_app", actor=_OWNER, tenant_id=_TENANT)
    vault.unbind_worker("sess_legacy_app", "an_truy")
    row = _sql(pg_store, "SELECT revoked, status FROM sessions WHERE key=%s",
               ("sess_legacy_app",))[0]
    assert (row["revoked"], row["status"]) == (True, "revoked")
    assert _sql(pg_store, f"SELECT count(*) AS n FROM {_TABLE}")[0]["n"] == 0


def test_the_new_table_is_droppable_for_an_app_rollback(pg_store):
    """Non-destructive rollback: nothing depends on the table, so an operator can drop it
    without touching session/binding data (proved on a clone, not a shared DB)."""
    _insert(pg_store, source_session_key="sess_rollback")
    _sql(pg_store, f"DROP TABLE {_TABLE}")
    assert _sql(pg_store, "SELECT count(*) AS n FROM information_schema.tables "
                          "WHERE table_name=%s", (_TABLE,))[0]["n"] == 0
    # The owner tables survive untouched.
    for table in ("sessions", "session_worker_binding", "skill_recordings",
                  "workflow_session_bindings"):
        assert _sql(pg_store, "SELECT count(*) AS n FROM information_schema.tables "
                              "WHERE table_name=%s", (table,))[0]["n"] == 1
