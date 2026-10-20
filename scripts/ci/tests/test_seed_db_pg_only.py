"""TD-0418: scripts/seed_db.py is Postgres-only — one writer, one dialect.

The SQLite branches (``?`` placeholders, sqlite-style ON CONFLICT) were dead code
that had to be edited twice per shape change. These tests pin the single psycopg
path and the refusal of a non-``postgresql://`` DSN.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEED = ROOT / "scripts/seed_db.py"
PY = sys.executable


def _load_seed():
    spec = importlib.util.spec_from_file_location("seed_db_under_test", SEED)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _Cursor:
    def __init__(self, log: list[tuple[str, tuple]]) -> None:
        self._log = log

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, sql: str, params: tuple) -> None:
        self._log.append((sql, params))


class _Conn:
    def __init__(self) -> None:
        self.log: list[tuple[str, tuple]] = []
        self.commits = 0

    def cursor(self) -> _Cursor:
        return _Cursor(self.log)

    def commit(self) -> None:
        self.commits += 1


def test_seed_functions_take_no_dialect_and_write_through_psycopg_cursor() -> None:
    seed = _load_seed()
    conn = _Conn()
    workflows = seed.seed_workflows(conn)
    workers = seed.seed_workers(conn)
    assert workflows > 0 and workers > 0
    assert len(conn.log) == workflows + workers
    for sql, _params in conn.log:
        assert "%s" in sql and "?" not in sql, sql
        assert "ON CONFLICT (" in sql and "EXCLUDED." in sql
    assert conn.commits == 2


def test_seed_source_has_no_sqlite_branch() -> None:
    src = SEED.read_text(encoding="utf-8")
    assert "dialect" not in src
    assert "VALUES (?" not in src
    assert "excluded." not in src  # sqlite-style lowercase upsert alias


def test_seed_refuses_a_non_postgres_dsn() -> None:
    env = {**os.environ, "AGENTOS_DB_URL": "sqlite:///tmp/seed.db"}
    out = subprocess.run(
        [PY, str(SEED)], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )
    assert out.returncode == 1
    assert "must be a postgresql:// URL" in out.stderr
