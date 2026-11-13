"""The persisted test template is keyed by migration fingerprint and never re-migrated.

TD-0558-era regression: ``agentos_flip_tmpl`` outlived the process that migrated it, so a
migration added later (``teach_step_recordings``) was missing from every clone.

TD-1013/1407/1421/1427: the fix for that re-migrated ONE shared template whenever the
fingerprint differed — but every worktree on the :5434 server shares it, and migrations
are additive, so a DROP DEFAULT / CHECK constraint added by another tree survived under
this tree's fingerprint (``tenant_id_not_blank`` ⇒ 6 failed + 3 errors). Now the
template NAME embeds the fingerprint, and an existing database whose stamp is not
exactly ours is dropped and built fresh — never migrated on top of.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest

from . import _pg_admin


def _admin() -> str:
    return _pg_admin.swap_db(os.environ["AGENTOPS_TEST_PG_URL"], "postgres")


def _fp() -> str:
    return "mig:" + uuid.uuid4().hex


def _migrate_counter(calls: list[str]):
    def migrate(dsn: str) -> None:
        calls.append(dsn)
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (id TEXT)")
    return migrate


def _plant_foreign_state(admin: str, db: str, stamp: str | None) -> None:
    """A database left by ANOTHER tree: carries a constraint our migrations never add."""
    _pg_admin.execute(admin, f'CREATE DATABASE "{db}"')
    with psycopg.connect(_pg_admin.swap_db(admin, db), autocommit=True) as con:
        con.execute("CREATE TABLE schema_migrations (id TEXT)")
        con.execute("CREATE TABLE foreign_t (tenant_id TEXT "
                    "CONSTRAINT tenant_id_not_blank CHECK (tenant_id <> ''))")
    if stamp is not None:
        _pg_admin.set_database_fingerprint(admin, db, stamp)


def _has_foreign_table(admin: str, db: str) -> bool:
    with psycopg.connect(_pg_admin.swap_db(admin, db)) as con:
        return con.execute("SELECT to_regclass('public.foreign_t')").fetchone()[0] is not None


def test_two_fingerprints_give_distinct_template_and_worker_names():
    a, b = "mig:" + "a" * 32, "mig:" + "b" * 32
    assert _pg_admin.template_name(a) == "agentos_flip_tmpl_aaaaaaaa"
    assert _pg_admin.template_name(a) != _pg_admin.template_name(b)
    assert _pg_admin.worker_db_name(a, "gw0") == "agentos_flip_aaaaaaaa_gw0"
    assert _pg_admin.worker_db_name(a, "gw0") != _pg_admin.worker_db_name(b, "gw0")
    for name in (_pg_admin.template_name(a), _pg_admin.worker_db_name(a, "gw15")):
        assert len(name) <= 63 and _pg_admin._HARNESS_DB_RE.fullmatch(name)


@pytest.mark.parametrize("bad", ["", "mig:", "mig:XYZ12345", "agentos_flip_tmpl"])
def test_a_non_fingerprint_fails_loud(bad):
    with pytest.raises(ValueError):
        _pg_admin.template_name(bad)


@pytest.mark.parametrize("stamp", ["other", None], ids=["foreign-stamp", "unstamped"])
def test_a_template_carrying_foreign_state_is_rebuilt_not_reused(stamp):
    admin, fp = _admin(), _fp()
    name = _pg_admin.template_name(fp)
    calls: list[str] = []
    try:
        _plant_foreign_state(admin, name, _fp() if stamp == "other" else None)
        _pg_admin.ensure_template(admin, name, _migrate_counter(calls), fingerprint=fp)
        assert len(calls) == 1
        assert not _has_foreign_table(admin, name), "foreign constraint survived"
        assert _pg_admin.database_fingerprint(admin, name) == fp
    finally:
        _pg_admin._TEMPLATE_READY.discard(name)
        _pg_admin.drop_clone(admin, name)


def test_a_template_with_our_fingerprint_is_reused_without_migrating():
    admin, fp = _admin(), _fp()
    name = _pg_admin.template_name(fp)
    calls: list[str] = []
    migrate = _migrate_counter(calls)
    try:
        _pg_admin.ensure_template(admin, name, migrate, fingerprint=fp)
        _pg_admin._TEMPLATE_READY.discard(name)  # a later pytest process
        _pg_admin.ensure_template(admin, name, migrate, fingerprint=fp)
        assert len(calls) == 1
    finally:
        _pg_admin._TEMPLATE_READY.discard(name)
        _pg_admin.drop_clone(admin, name)


def test_a_worker_db_with_a_foreign_stamp_is_recloned():
    admin, fp = _admin(), _fp()
    tmpl, db = _pg_admin.template_name(fp), _pg_admin.worker_db_name(fp, "gw0")
    try:
        _pg_admin.ensure_template(admin, tmpl, _migrate_counter([]), fingerprint=fp)
        _plant_foreign_state(admin, db, _fp())
        _pg_admin.ensure_worker_db(admin, db, tmpl, fp)
        assert not _has_foreign_table(admin, db)
        assert _pg_admin.database_fingerprint(admin, db) == fp
    finally:
        _pg_admin._TEMPLATE_READY.discard(tmpl)
        _pg_admin.drop_clone(admin, db)
        _pg_admin.drop_clone(admin, tmpl)


def test_fingerprint_tracks_migration_sources(tmp_path: Path):
    mig = tmp_path / "services" / "runtime" / "migrations"
    mig.mkdir(parents=True)
    (mig / "a.py").write_text("X = 1\n")
    before = _pg_admin.migration_fingerprint(tmp_path)
    (mig / "b.py").write_text("CREATE = 'new table'\n")
    assert _pg_admin.migration_fingerprint(tmp_path) != before
