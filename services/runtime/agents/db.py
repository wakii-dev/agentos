"""Database connection abstraction for Phase 4A modules.

PostgreSQL is the only supported dialect.

Context7-verified: psycopg 3.2.10 — uses psycopg.connect() with
row_factory=psycopg.rows.dict_row (current stable API, not deprecated).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator


def connect(url: str) -> Any:
    """Open a PostgreSQL connection. Raises RuntimeError for non-postgres URLs."""
    if not url or not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError(
            "AGENTOPS_DB_URL must be a postgresql:// URL. "
            f"Got: {url!r}"
        )
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(url, row_factory=dict_row)


def dialect_of(conn: Any) -> str:
    """Return 'postgres' — the only supported dialect."""
    return "postgres"


def as_dict(row: Any) -> dict:
    """Convert a row to a plain dict."""
    if row is None:
        return {}
    if isinstance(row, dict):
        return row
    return dict(row)


@contextmanager
def transaction(conn: Any) -> Iterator[Any]:
    """Context manager: begin/commit/rollback."""
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
