"""The persisted test template is re-migrated when the migration code changes.

Regression: ``agentos_flip_tmpl`` outlives the process that migrated it, and
``ensure_template`` only checked that ``schema_migrations`` existed — so a migration
added later (``teach_step_recordings``) was missing from every per-test clone and
unrelated chat-worker tests failed with ``relation "teach_step_recordings" does not
exist``. Red when the fingerprint check in ``_pg_admin.ensure_template`` is removed.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg

from . import _pg_admin


def _admin() -> str:
    return _pg_admin.swap_db(os.environ["AGENTOPS_TEST_PG_URL"], "postgres")


def _migrate_counter(calls: list[str]):
    def migrate(dsn: str) -> None:
        calls.append(dsn)
        with psycopg.connect(dsn, autocommit=True) as con:
            con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (id TEXT)")
    return migrate


def test_template_is_remigrated_only_when_fingerprint_changes():
    admin = _admin()
    name = f"agentos_t_fp_{uuid.uuid4().hex[:10]}"
    calls: list[str] = []
    migrate = _migrate_counter(calls)
    try:
        _pg_admin.ensure_template(admin, name, migrate, fingerprint="mig:a")
        assert len(calls) == 1
        assert _pg_admin.database_fingerprint(admin, name) == "mig:a"

        _pg_admin._TEMPLATE_READY.discard(name)  # a later pytest process
        _pg_admin.ensure_template(admin, name, migrate, fingerprint="mig:a")
        assert len(calls) == 1  # same migration code ⇒ reused as is

        _pg_admin._TEMPLATE_READY.discard(name)
        _pg_admin.ensure_template(admin, name, migrate, fingerprint="mig:b")
        assert len(calls) == 2  # migration code changed ⇒ migrated again
        assert _pg_admin.database_fingerprint(admin, name) == "mig:b"
    finally:
        _pg_admin._TEMPLATE_READY.discard(name)
        _pg_admin.drop_clone(admin, name)


def test_fingerprint_tracks_migration_sources(tmp_path: Path):
    mig = tmp_path / "services" / "runtime" / "migrations"
    mig.mkdir(parents=True)
    (mig / "a.py").write_text("X = 1\n")
    before = _pg_admin.migration_fingerprint(tmp_path)
    (mig / "b.py").write_text("CREATE = 'new table'\n")
    assert _pg_admin.migration_fingerprint(tmp_path) != before
