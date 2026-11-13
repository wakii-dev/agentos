"""Database connection abstraction for Phase 4A modules.

PostgreSQL is the only supported dialect.

Connects through ``db_pool.direct_connect`` (TD-0274) so the connection carries the
app session timeouts; ``row_factory=psycopg.rows.dict_row`` as before.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator


def connect(url: str) -> Any:
    """Open a PostgreSQL connection. Raises RuntimeError for non-postgres URLs."""
    if not url or not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError(
            "AGENTOS_DB_URL must be a postgresql:// URL. "
            f"Got: {url!r}"
        )
    from psycopg.rows import dict_row

    from services.runtime.db_pool import direct_connect
    return direct_connect(url, row_factory=dict_row)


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
