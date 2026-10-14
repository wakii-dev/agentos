"""Shared helpers for the team-session store seam suites.

Extracted at MR394 Stage 18 / Package 3B when the seam characterization outgrew the
500-line file budget and had to split into
``test_teams_session_store_seams.py`` (row-lock / compare-and-set doors) and
``test_teams_session_store_dsn_guard.py`` (DSN guard + SQL inventory). Both import
from here so no helper is duplicated.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
from pathlib import Path

import pytest

from services.api.teams_session_store import TeamsSessionStore

TENANT = "fptshop"
OWNER = "finance.lead"

SERVICES = Path(__file__).resolve().parents[1]
PRODUCTION_ROOTS = ("api", "runtime", "domain", "infra")


def pg_dsn() -> str:
    """The isolated per-test PostgreSQL DSN. Fails loud on a non-PG harness."""
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.fail("PG-only characterization: AGENTOPS_DB_URL must be a postgresql:// DSN")
    return dsn


def store() -> TeamsSessionStore:
    return TeamsSessionStore(pg_dsn())


def production_py_files() -> list[Path]:
    files: list[Path] = []
    for root in PRODUCTION_ROOTS:
        base = SERVICES / root
        if base.is_dir():
            files.extend(sorted(base.rglob("*.py")))
    return files


def rel(path: Path) -> str:
    return path.relative_to(SERVICES).as_posix()


def code_of(func) -> str:
    """Source of ``func`` with docstring and comments removed.

    Assertions about the SQL a method issues must read the CODE, not the prose —
    these docstrings deliberately name the constructs the code must or must not
    contain, so a raw ``getsource`` check would match its own documentation. Note
    ``ast.unparse`` normalises string quoting, so match SQL fragments rather than
    whole quoted literals.
    """
    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    fn = tree.body[0]
    assert isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    if ast.get_docstring(fn) is not None:
        fn.body = fn.body[1:]
    return ast.unparse(fn)


def calls_names(path: Path, names: set[str]) -> bool:
    """True when ``path`` contains a real CALL to any name in ``names``.

    AST-based on purpose: a text scan matches the class name inside comments and
    docstrings, which is not an instantiation.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else None
        )
        if called in names:
            return True
    return False


__all__ = [
    "OWNER",
    "PRODUCTION_ROOTS",
    "SERVICES",
    "TENANT",
    "calls_names",
    "code_of",
    "pg_dsn",
    "production_py_files",
    "rel",
    "store",
]
