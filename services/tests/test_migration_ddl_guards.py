"""TD-0122 — migration DDL guards must not swallow ALL exceptions.

``DO $$ … EXCEPTION WHEN others THEN NULL`` made a guarded ALTER idempotent but also
swallowed a lock-timeout (``lock_not_available``) into a GREEN-but-incomplete migrate.
Every guard was narrowed to its specific expected exception (duplicate_column /
duplicate_object / undefined_table / undefined_column / invalid_text_representation), so
an unexpected error now propagates.

Two guarantees are pinned:
  1. STRUCTURAL — no migration SQL still carries ``EXCEPTION WHEN others`` (scans the DDL
     string constants + the raw ``.sql`` files; docstrings/comments are excluded).
  2. BEHAVIOURAL (real PG) — a narrowed ``WHEN duplicate_column`` guard SWALLOWS a real
     duplicate-column error (idempotency preserved) yet RE-RAISES a genuinely unexpected
     error (``undefined_table``) instead of hiding it.
"""
from __future__ import annotations

import ast
import os
import pathlib

import pytest

_MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parents[1] / "runtime" / "migrations"
_PG = os.environ.get("AGENTOPS_TEST_PG_URL", "")


def _non_docstring_strings(tree: ast.AST) -> list[str]:
    """Every ``str`` constant in the module EXCEPT module/class/function docstrings.

    DDL lives in module-level list literals (``POSTGRES_* = [ "…", … ]``) and ``.append``
    args — all captured here. Docstrings (which is where the prose still *names* the old
    pattern to explain the fix) are the first ``Expr`` of a Module/Class/Function and are
    excluded; comments are not in the AST at all.
    """
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstring_ids.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstring_ids
    ]


def test_no_migration_ddl_swallows_all_exceptions():
    """No guarded DDL — in a ``.py`` DDL constant or a ``.sql`` file — still uses the
    catch-all ``EXCEPTION WHEN others`` handler."""
    offenders: list[str] = []

    # The ``migrations/`` package AND the sibling top-level phase modules
    # (``migrations_phase3.py`` / ``_phase4b`` / ``_phase4c``) that the fresh-DB migrate
    # chain also runs.
    py_files = list(_MIGRATIONS_DIR.rglob("*.py")) + list(
        _MIGRATIONS_DIR.parent.glob("migrations_phase*.py")
    )
    for py in sorted(set(py_files)):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for sql in _non_docstring_strings(tree):
            if "exception when others" in sql.lower():
                offenders.append(f"{py.name} (python DDL constant)")

    for sql_file in sorted(_MIGRATIONS_DIR.rglob("*.sql")):
        if "exception when others" in sql_file.read_text(encoding="utf-8").lower():
            offenders.append(f"{sql_file.relative_to(_MIGRATIONS_DIR)} (.sql)")

    assert offenders == [], (
        "migration DDL still swallows ALL exceptions (narrow to the specific expected "
        f"exception so a lock-timeout propagates): {offenders}"
    )


@pytest.mark.skipif(
    not _PG.startswith(("postgresql://", "postgres://")),
    reason="AGENTOPS_TEST_PG_URL (postgresql:// DSN) not set — real-PG lane only",
)
def test_narrowed_guard_swallows_expected_but_reraises_unexpected():
    """A narrowed ``WHEN duplicate_column OR undefined_table`` guard (the real ADD COLUMN
    guard shape) is idempotent for its EXPECTED errors — a duplicate column, and a table
    that the multi-pass fresh-DB migrate has not created YET — but a genuinely unexpected
    error is NOT swallowed. Two unexpected errors are pinned: ``undefined_column`` and,
    the canonical case the TD is about, a ``lock_not_available`` (lock timeout)."""
    import psycopg

    guard = (
        "DO $$ BEGIN {stmt}; "
        "EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL; END $$"
    )

    with psycopg.connect(_PG, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE td0122_probe (a int)")

            # EXPECTED #1 — a real duplicate column (42701) is swallowed (idempotency).
            cur.execute(guard.format(stmt="ALTER TABLE td0122_probe ADD COLUMN a int"))
            # EXPECTED #2 — a missing table (42P01) is swallowed: the fresh-DB migrate adds
            # some columns to tables a later phase creates, and re-runs once they exist.
            cur.execute(guard.format(stmt="ALTER TABLE td0122_absent_xyz ADD COLUMN a int"))
            # UNEXPECTED #1 — an undefined COLUMN (42703) is outside the caught set → raises.
            with pytest.raises(psycopg.errors.UndefinedColumn):
                cur.execute(
                    guard.format(stmt="ALTER TABLE td0122_probe ALTER COLUMN nope SET DEFAULT 1")
                )

    # UNEXPECTED #2 — a lock timeout (55P03) must NOT be swallowed into a green migrate.
    # A holder connection takes ACCESS EXCLUSIVE on a real table; the worker sets a short
    # ``lock_timeout`` and runs the guarded ALTER, which blocks then errors — and the narrow
    # handler lets that error propagate.
    holder = psycopg.connect(_PG)
    try:
        with holder.cursor() as hc:
            hc.execute("CREATE TABLE IF NOT EXISTS td0122_lock (a int)")
        holder.commit()
        with holder.cursor() as hc:
            hc.execute("LOCK TABLE td0122_lock IN ACCESS EXCLUSIVE MODE")  # held (open txn)
        with psycopg.connect(_PG, autocommit=True) as worker:
            with worker.cursor() as wc:
                wc.execute("SET lock_timeout = '200ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    wc.execute(guard.format(stmt="ALTER TABLE td0122_lock ADD COLUMN b int"))
        holder.rollback()
    finally:
        with holder.cursor() as hc:
            hc.execute("DROP TABLE IF EXISTS td0122_lock")
        holder.commit()
        holder.close()
