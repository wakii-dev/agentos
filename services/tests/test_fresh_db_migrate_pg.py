"""Fresh-DB migration + executor placeholder regression — REAL PostgreSQL lane.

Gated on ``AGENTOPS_TEST_PG_URL`` (a ``postgresql://`` DSN to a throwaway-capable
PG server, e.g. the kind cluster PG via port-forward). Skipped when unset so the
default suite is unaffected; the CI ``pg`` lane and ``make test-pg`` set it.

These reproduce-then-prove the two defects found + fixed on 2026-06-17 (see
``docs/plans/test-harness-pg-only-2026-06-17.html`` + ``docs/_handoff/scan-data-integrity.md``):

  * **D1 (P0)** — a brand-new EMPTY database must migrate to a COMPLETE schema in a
    single ``python -m services.runtime.migrate`` pass (fresh-env bootstrap /
    disaster recovery). It previously crashed with
    ``UndefinedTable: relation "workflows" does not exist`` (and then ``"tasks"``)
    because Phase-4 tenant-augmentation steps referenced tables that phase3/phase4b
    create later. SQLite tests never caught it (the whole class is PG-only).

  * **C4 (P1)** — the in-process ``Executor`` must use psycopg ``%s`` placeholders,
    not ``?`` (``?`` raises ``ProgrammingError`` on Postgres; it was masked by the
    SQLite ``TestStore``).
"""
from __future__ import annotations

import os
import re
import uuid

import psycopg
import pytest

_PG = os.environ.get("AGENTOPS_TEST_PG_URL", "")

pytestmark = pytest.mark.skipif(
    not _PG.startswith(("postgresql://", "postgres://")),
    reason="AGENTOPS_TEST_PG_URL (postgresql:// DSN) not set — real-PG lane only",
)


def _swap_db(dsn: str, db: str) -> str:
    """Return ``dsn`` pointing at database ``db`` on the same server (keeps creds)."""
    return re.sub(r"/[^/?]+(\?|$)", "/" + db + r"\1", dsn)


@pytest.fixture
def fresh_pg_db():
    """Create a brand-new EMPTY throwaway database; drop it after the test.

    Never touches the dev/app database — a uniquely-named DB is created on the
    same server and dropped in teardown.
    """
    name = f"agentos_fresh_{uuid.uuid4().hex[:12]}"
    admin = _swap_db(_PG, "postgres")
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}"')
        c.execute(f'CREATE DATABASE "{name}"')
    try:
        yield _swap_db(_PG, name)
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{name}"')


def test_fresh_db_migrate_exit_zero_and_full_schema(fresh_pg_db, monkeypatch):
    """D1: migrate exits 0 on an empty DB and produces workflows + tasks + their
    ``tenant_id`` columns (the columns whose absence is a P0 cross-tenant leak)."""
    from services.runtime import migrate as migrate_mod

    monkeypatch.setenv("AGENTOS_DB_URL", fresh_pg_db)
    assert migrate_mod.main() == 0, "fresh-DB migrate must succeed (D1)"

    with psycopg.connect(fresh_pg_db) as c:
        for tbl in ("workflows", "tasks", "runs", "skills", "contributions"):
            got = c.execute("SELECT to_regclass(%s)", (f"public.{tbl}",)).fetchone()[0]
            assert got == tbl, f"{tbl} must exist after a fresh migrate"
        for tbl in ("workflows", "tasks"):
            present = c.execute(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name=%s AND column_name='tenant_id'",
                (tbl,),
            ).fetchone()[0]
            assert present, f"{tbl}.tenant_id must be created on a fresh DB (D1)"


def test_fresh_db_migrate_is_idempotent(fresh_pg_db, monkeypatch):
    """A second migrate pass on the same DB must also exit 0 (idempotent)."""
    from services.runtime import migrate as migrate_mod

    monkeypatch.setenv("AGENTOS_DB_URL", fresh_pg_db)
    assert migrate_mod.main() == 0
    assert migrate_mod.main() == 0  # re-run must not crash
    with psycopg.connect(fresh_pg_db) as c:  # spec run-input-sample-file AD-1, fresh path
        role = c.execute(
            "SELECT column_default FROM information_schema.columns WHERE table_schema="
            "'public' AND table_name='workflow_stored_templates' AND column_name='role'",
        ).fetchone()
        indexes = {r[0] for r in c.execute(
            "SELECT indexname FROM pg_indexes WHERE tablename='workflow_stored_templates'")}
    assert role is not None and "'stored'" in str(role[0])
    assert "uq_workflow_stored_templates_role_version" in indexes
    assert "uq_workflow_stored_templates_version" not in indexes


def test_executor_uses_pyformat_placeholders():
    """C4: the executor must never bind a raw '?' placeholder on a psycopg cursor.

    The C4 fix routes EVERY executor DB statement through ``store._exec`` /
    ``store._fetch*``, which translate ``?`` → ``%s`` for the PG dialect
    (``store.py``: ``cur.execute(sql.replace("?", "%s"), params)``). A ``?`` inside
    an ``_exec``-wrapped statement is therefore correct — and proven at runtime by
    the route/run suites that execute workflows on real PG. The regression this
    guards against is a RAW ``<conn|cursor>.execute("…?…")`` that bypasses the
    translator (``?`` raises ``ProgrammingError`` on psycopg).
    """
    import inspect
    import re

    from services.runtime import executor

    src = inspect.getsource(executor)
    # No raw cursor/connection .execute(...) carrying a '?' placeholder — those
    # would bypass store._exec's dialect translation and break on psycopg.
    raw_qmark = re.findall(r"\b\w+\.execute\(\s*[\"'][^\"']*\?", src)
    assert not raw_qmark, (
        f"C4 regression: raw psycopg execute with '?' bypasses store._exec: {raw_qmark}")
    # Parameterized writes go through the translating store._exec helper.
    assert "self.store._exec(" in src, "executor must route DB writes through store._exec"
