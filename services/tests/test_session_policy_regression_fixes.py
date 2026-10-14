"""Regression pins for the 2026-07-27 pre-deploy audit findings — REAL PostgreSQL.

Three defects the audit reproduced against real data, each pinned here so it cannot return:

* **TD-0118 (P0)** — every pre-existing session carried a blank ``success_pattern``. Two
  independent layers resolve one when the portal has it — read-time resolution from the
  portal catalog, and a converging backfill step — so the fast-path is available. Since
  D-1 a *missing* pattern no longer forces ``INVALID_POLICY`` at the policy tier; a
  navigable target flows to the browser probe (the differential decides), and the policy
  fallback must still never INVENT a pattern when none exists anywhere.
* **TD-0081 (P0)** — ``sessions_target_source`` wrapped its ALTER in
  ``EXCEPTION WHEN others THEN NULL``, so a lock timeout produced a GREEN migration with the
  column absent (then: every run blocked, every session write raising). The swallow is gone
  and a post-migrate assertion covers the whole class of swallowed DDL.
* **TD-0119 (P1)** — the recording-capture lane blanked ``sessions.entity`` because
  ``_write_meta`` assigned every column it was not given. ``entity`` is load-bearing for
  ``find_session_by_entity`` and ``foreach bind_by="entity"``.
"""
from __future__ import annotations

import pytest

from services.runtime import migrations
from services.runtime.migrations.sessions_policy_backfill import (
    apply_postgres as apply_policy_backfill,
)
from services.runtime.session_outcome import policy_outcome
from services.tests._vault_real import real_vault

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")

_TENANT = "fptshop"


@pytest.fixture
def vault(pg_store, monkeypatch):
    return real_vault(
        dsn=pg_store.dsn, key=Fernet.generate_key().decode(), monkeypatch=monkeypatch
    )


def _sql(pg_store, sql, params=()):
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        cur = c.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        c.commit()
    return rows


def _seed_portal(pg_store, source_system: str, pattern: str | None) -> None:
    _sql(
        pg_store,
        # TD-0140: the catalog is per-tenant, so the row is seeded INTO the tenant under
        # test and the conflict target is the full PRIMARY KEY.
        "INSERT INTO portal_catalog(source_system, tenant_id, display_name, login_url, "
        "success_pattern) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, source_system) DO UPDATE "
        "SET success_pattern = EXCLUDED.success_pattern, login_url = EXCLUDED.login_url",
        (source_system, _TENANT, source_system.title(), f"https://{source_system}.test/login", pattern),
    )


def _seed_legacy_session(pg_store, key: str, source_system: str) -> None:
    """A row exactly as legacy data looks: captured, with no policy columns at all."""
    _sql(
        pg_store,
        "INSERT INTO sessions(key, actor, encrypted, status, source_system, success_pattern, "
        "target_url, target_source, tenant_id) "
        "VALUES (%s, 'someone', %s, 'captured', %s, NULL, NULL, NULL, %s)",
        (key, b"opaque", source_system, _TENANT),
    )


def _blank_policy(pg_store, key: str) -> None:
    """Undo the migration-time backfill so a test exercises the READ path alone."""
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern=NULL, target_url=NULL, target_source=NULL "
        "WHERE key=%s",
        (key,),
    )


# ── TD-0118: the policy must resolve, and must still fail closed ──────────────


def test_legacy_session_resolves_policy_from_catalog_at_read_time(pg_store, vault):
    """A blank stored pattern resolves from the catalog, so the gate stops refusing."""
    _seed_portal(pg_store, "regpaid", "dashboard|home")
    _seed_legacy_session(pg_store, "reg_ok", "regpaid")
    _blank_policy(pg_store, "reg_ok")

    ctx = vault.probe_context("reg_ok", tenant_id=_TENANT)

    assert ctx is not None
    assert ctx.success_pattern == "dashboard|home"
    assert ctx.target_url == "https://regpaid.test/login"
    # The provenance stays honest: the value came from the catalog, not from the row.
    assert ctx.target_source == "catalog"
    # And the typed producer no longer forces a refusal.
    assert policy_outcome(ctx, session_key="reg_ok") is None


def test_policy_is_never_invented_when_no_pattern_exists_anywhere(pg_store, vault):
    """The fallback must never INVENT a policy: with no pattern in the row or the catalog
    the resolved pattern stays ``None``. Since D-1 that is no longer an ``INVALID_POLICY``
    block at the policy tier — a navigable target (here the catalog ``login_url``) flows on
    to the browser probe, where the differential enforces fail-closed. So ``policy_outcome``
    returns ``None`` and the pattern is still not fabricated."""
    _seed_portal(pg_store, "regnopat", None)
    _seed_legacy_session(pg_store, "reg_nopat", "regnopat")
    _blank_policy(pg_store, "reg_nopat")

    ctx = vault.probe_context("reg_nopat", tenant_id=_TENANT)
    outcome = policy_outcome(ctx, session_key="reg_nopat")

    assert ctx is not None and ctx.success_pattern is None
    # No pattern was invented; the policy tier no longer convicts a navigable target.
    assert outcome is None


def test_a_session_that_carries_its_own_policy_is_never_overridden(pg_store, vault):
    """The stored value wins; the catalog is a fallback, not an authority."""
    _seed_portal(pg_store, "regboth", "catalog_pattern")
    _seed_legacy_session(pg_store, "reg_own", "regboth")
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern='own_pattern', target_url='https://own.test/x', "
        "target_source='explicit' WHERE key='reg_own'",
    )

    ctx = vault.probe_context("reg_own", tenant_id=_TENANT)

    assert ctx.success_pattern == "own_pattern"
    assert ctx.target_url == "https://own.test/x"
    assert ctx.target_source == "explicit"


def test_a_blank_string_policy_is_treated_as_absent_not_as_a_value(pg_store, vault):
    """Whitespace is the shape legacy data actually has; it must resolve, not refuse."""
    _seed_portal(pg_store, "regblank", "ok|done")
    _seed_legacy_session(pg_store, "reg_blank", "regblank")
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern='   ', target_url='  ', target_source='  ' "
        "WHERE key='reg_blank'",
    )

    ctx = vault.probe_context("reg_blank", tenant_id=_TENANT)

    assert ctx.success_pattern == "ok|done"
    assert ctx.target_source == "catalog"
    assert policy_outcome(ctx, session_key="reg_blank") is None


def test_backfill_converges_blank_rows_and_is_idempotent(pg_store):
    """The migration step fills only what is blank, and a rerun changes nothing."""
    import psycopg

    _seed_portal(pg_store, "regfill", "ok|done")
    _seed_legacy_session(pg_store, "reg_fill", "regfill")
    _seed_legacy_session(pg_store, "reg_keep", "regfill")
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern='mine', target_url='https://mine.test', "
        "target_source='explicit' WHERE key='reg_keep'",
    )
    _blank_policy(pg_store, "reg_fill")

    with psycopg.connect(pg_store.dsn) as conn:
        first = apply_policy_backfill(conn)
        second = apply_policy_backfill(conn)

    filled = _sql(
        pg_store,
        "SELECT success_pattern, target_url, target_source FROM sessions WHERE key='reg_fill'",
    )[0]
    kept = _sql(
        pg_store,
        "SELECT success_pattern, target_url, target_source FROM sessions WHERE key='reg_keep'",
    )[0]

    assert first >= 1
    assert second == 0, "a second run must be a no-op"
    assert filled["success_pattern"] == "ok|done"
    assert filled["target_url"] == "https://regfill.test/login"
    assert filled["target_source"] == "catalog"
    assert kept["success_pattern"] == "mine", "must never overwrite a stored policy"
    assert kept["target_source"] == "explicit"


def test_backfill_never_records_a_false_catalog_provenance(pg_store, vault):
    """``target_source`` is the provenance of the TARGET, not of the pattern.

    Senior review 2026-07-27: the first cut stamped ``target_source='catalog'`` on ANY row
    whose provenance column was blank — including a row carrying its OWN target, which then
    asserted the target came from a catalog it never read. Read path and stored column must
    agree, and both must stay silent rather than claim a false origin.
    """
    import psycopg

    _seed_portal(pg_store, "regprov", "ok|done")
    _seed_legacy_session(pg_store, "reg_prov", "regprov")
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern='own_pat', target_url='https://own.test/x', "
        "target_source=NULL WHERE key='reg_prov'",
    )
    # …and a row that carries its own TARGET but no pattern: the pattern resolves from the
    # catalog while the target does not, so the provenance still may not say 'catalog'.
    _seed_legacy_session(pg_store, "reg_prov2", "regprov")
    _sql(
        pg_store,
        "UPDATE sessions SET success_pattern=NULL, target_url='https://own.test/y', "
        "target_source=NULL WHERE key='reg_prov2'",
    )

    read_before = vault.probe_context("reg_prov2", tenant_id=_TENANT)
    assert read_before.success_pattern == "ok|done", "the pattern must still resolve"
    assert read_before.target_url == "https://own.test/y", "the row's own target wins"
    assert read_before.target_source is None, "read path must not claim catalog provenance"

    with psycopg.connect(pg_store.dsn) as conn:
        apply_policy_backfill(conn)

    for key, pattern in (("reg_prov", "own_pat"), ("reg_prov2", "ok|done")):
        row = _sql(
            pg_store,
            "SELECT success_pattern, target_url, target_source FROM sessions WHERE key=%s",
            (key,),
        )[0]
        assert row["success_pattern"] == pattern
        assert row["target_url"].startswith("https://own.test/")
        assert row["target_source"] is None, f"{key} recorded a provenance it did not have"
        assert vault.probe_context(key, tenant_id=_TENANT).target_source is None


def test_backfill_converges_when_the_catalog_login_url_is_blank(pg_store):
    """Every WHERE predicate must be one the SET can satisfy, or the step never converges.

    Senior review 2026-07-27: ``POST /portal-catalog`` does not validate ``login_url``
    (ledger TD-0079), so a blank one is storable. Keying the predicate on "target is blank"
    alone made those rows match on EVERY pod boot — an endless rewrite of a hot table.
    """
    import psycopg

    _sql(
        pg_store,
        "INSERT INTO portal_catalog(source_system, tenant_id, display_name, login_url, "
        "success_pattern) "
        "VALUES ('regwsurl',%s,'Regwsurl','   ','ok|done') "
        "ON CONFLICT (tenant_id, source_system) "
        "DO UPDATE SET login_url=EXCLUDED.login_url, success_pattern=EXCLUDED.success_pattern",
        (_TENANT,),
    )
    _seed_legacy_session(pg_store, "reg_wsurl", "regwsurl")
    _blank_policy(pg_store, "reg_wsurl")

    with psycopg.connect(pg_store.dsn) as conn:
        apply_policy_backfill(conn)
        second = apply_policy_backfill(conn)

    row = _sql(
        pg_store,
        "SELECT success_pattern, target_url, target_source FROM sessions WHERE key='reg_wsurl'",
    )[0]
    assert second == 0, "a blank catalog login_url must not make the step rewrite forever"
    assert row["success_pattern"] == "ok|done", "the pattern is still filled"
    assert row["target_url"] is None, "a blank login_url is not a target"
    assert row["target_source"] is None, "no target resolved ⇒ no provenance claimed"


# ── TD-0081: a swallowed DDL failure must never pass as a green migration ─────


def test_target_source_migration_does_not_swallow_failures():
    """The DDL is plain: no ``EXCEPTION WHEN others`` wrapper may return success."""
    from services.runtime.migrations import sessions_target_source as step

    joined = "\n".join(step.POSTGRES_DDL)
    assert "EXCEPTION" not in joined.upper(), (
        "a swallowed ALTER lets a lock timeout report success with the column absent"
    )
    assert "ADD COLUMN IF NOT EXISTS target_source" in joined


def test_required_schema_assertion_fires_when_a_column_is_missing(pg_store):
    """The class-level guard: an incomplete schema is loud, never a green deploy."""
    import psycopg

    with psycopg.connect(pg_store.dsn) as conn:
        migrations.assert_required_schema(conn)  # baseline: a complete schema passes

        conn.execute("ALTER TABLE sessions DROP COLUMN target_source")
        conn.commit()
        try:
            with pytest.raises(RuntimeError) as err:
                migrations.assert_required_schema(conn)
            assert "sessions.target_source" in str(err.value)
        finally:
            conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS target_source TEXT")
            conn.commit()


def test_required_schema_assertion_fires_when_a_table_is_missing(pg_store):
    import psycopg

    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute("ALTER TABLE session_remediations RENAME TO session_remediations_tmp")
        conn.commit()
        try:
            with pytest.raises(RuntimeError) as err:
                migrations.assert_required_schema(conn)
            assert "session_remediations" in str(err.value)
        finally:
            conn.execute("ALTER TABLE session_remediations_tmp RENAME TO session_remediations")
            conn.commit()


def test_required_schema_guard_is_not_satisfied_by_another_schema(pg_store):
    """The guard must resolve what the APPLICATION resolves, not any same-named leftover.

    Senior review 2026-07-27: the first cut queried ``information_schema`` by table name
    alone, so a stray ``leftover.sessions`` (or ``leftover.session_remediations``) satisfied
    it while ``public.sessions`` was still missing the column the running code reads — the
    guard passing while the app breaks, which is the exact failure it exists to prevent.
    """
    import psycopg

    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS leftover")
        conn.execute("CREATE TABLE leftover.sessions (target_source TEXT)")
        conn.execute("CREATE TABLE leftover.session_remediations (id TEXT)")
        conn.execute("ALTER TABLE sessions DROP COLUMN target_source")
        conn.execute("ALTER TABLE session_remediations RENAME TO session_remediations_tmp")
        conn.commit()
        try:
            with pytest.raises(RuntimeError) as err:
                migrations.assert_required_schema(conn)
            message = str(err.value)
            assert "sessions.target_source" in message
            assert "session_remediations" in message
        finally:
            conn.execute("ALTER TABLE session_remediations_tmp RENAME TO session_remediations")
            conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS target_source TEXT")
            conn.execute("DROP SCHEMA IF EXISTS leftover CASCADE")
            conn.commit()


# ── TD-0119: an omitted key must never blank a stored column ─────────────────


def test_partial_meta_write_preserves_a_stored_entity(pg_store, vault):
    """The recording lane writes a reduced meta; ``entity`` must survive it."""
    _seed_portal(pg_store, "regent", "ok")
    _seed_legacy_session(pg_store, "reg_entity", "regent")
    _sql(pg_store, "UPDATE sessions SET entity='ENTITY-ALPHA' WHERE key='reg_entity'")

    # Exactly the shape the recording-capture lane sends: a name, no entity.
    vault._write_meta(
        "reg_entity",
        {"name": "renamed", "target_url": "https://regent.test/login",
         "success_pattern": "ok", "status": "captured"},
        tenant_id=_TENANT,
    )

    row = _sql(pg_store, "SELECT entity, name FROM sessions WHERE key='reg_entity'")[0]
    assert row["entity"] == "ENTITY-ALPHA", "a partial meta write must not blank the entity"
    assert row["name"] == "renamed"


def test_an_explicitly_supplied_entity_still_wins(pg_store, vault):
    _seed_portal(pg_store, "regent2", "ok")
    _seed_legacy_session(pg_store, "reg_entity2", "regent2")
    _sql(pg_store, "UPDATE sessions SET entity='OLD' WHERE key='reg_entity2'")

    vault._write_meta(
        "reg_entity2", {"name": "n", "entity": "NEW", "status": "captured"}, tenant_id=_TENANT
    )

    assert _sql(
        pg_store, "SELECT entity FROM sessions WHERE key='reg_entity2'"
    )[0]["entity"] == "NEW"


def test_partial_meta_write_preserves_stored_policy_columns(pg_store, vault):
    """TD-0123: a reduced ``_write_meta`` (only name + status — the shape a status
    transition or a recording-capture ``base_meta`` sends) must NOT null the stored
    ``target_url`` / ``success_pattern``. Before the fix only entity/source_system/
    target_source were COALESCE'd, so an omitted policy column was silently blanked —
    wiping a probe policy a user or the portal catalog had configured.
    """
    _seed_portal(pg_store, "polkeep", "ok")
    _seed_legacy_session(pg_store, "pol_keep", "polkeep")
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s, name=%s, status=%s "
        "WHERE key='pol_keep'",
        ("https://polkeep.test/app", "dash|home", "Keep Me", "captured"),
    )

    # Reduced write via the TENANT-scoped branch: target_url/success_pattern omitted.
    vault._write_meta("pol_keep", {"name": "Renamed", "status": "expired"}, tenant_id=_TENANT)

    row = _sql(
        pg_store,
        "SELECT name, status, target_url, success_pattern FROM sessions WHERE key='pol_keep'",
    )[0]
    assert row["target_url"] == "https://polkeep.test/app", "target_url must survive a partial write"
    assert row["success_pattern"] == "dash|home", "success_pattern must survive a partial write"
    # …while the columns that WERE supplied are applied.
    assert row["name"] == "Renamed"
    assert row["status"] == "expired"


def test_partial_meta_write_preserves_policy_on_unscoped_branch(pg_store, vault):
    """The same guarantee on the tenant-UNSCOPED ``_write_meta`` branch (both SQL branches
    were fixed together under TD-0123)."""
    _seed_portal(pg_store, "polkeep2", "ok")
    _seed_legacy_session(pg_store, "pol_keep2", "polkeep2")
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s WHERE key='pol_keep2'",
        ("https://polkeep2.test/app", "home|ok"),
    )

    vault._write_meta("pol_keep2", {"name": "Only Name"})  # no tenant_id → unscoped branch

    row = _sql(
        pg_store,
        "SELECT name, target_url, success_pattern FROM sessions WHERE key='pol_keep2'",
    )[0]
    assert row["target_url"] == "https://polkeep2.test/app"
    assert row["success_pattern"] == "home|ok"
    assert row["name"] == "Only Name"
