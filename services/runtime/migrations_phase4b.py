"""Phase 4B migration helper — tasks + contributions extension.

PostgreSQL only. Applied via CLI or ensure_phase4b() at boot.

CLI
---
::

    AGENTOS_DB_URL=postgresql://... \\
        python -m services.runtime.migrations_phase4b
    AGENTOS_DB_URL=... \\
        python -m services.runtime.migrations_phase4b --down

Both paths are idempotent.
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Any

from services.runtime.migrations._lock_retry import run_with_lock_retry
def _connect(url: str):
    """Inline of the removed ``workers.db.connect`` (workflow engine cleanup):
    PostgreSQL-only, dict rows, app session timeouts via ``db_pool``."""
    if not url or not url.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("AGENTOS_DB_URL must be a postgresql:// URL.")
    from psycopg.rows import dict_row
    from services.runtime.db_pool import direct_connect
    return direct_connect(url, row_factory=dict_row)


SQL_DIR = pathlib.Path(__file__).parent / "migrations" / "phase4"

_POSTGRES_FILE = "phase4b_tasks_extend.sql"


def _read_sql(name: str) -> str:
    path = SQL_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Migration SQL not found: {path}")
    return path.read_text(encoding="utf-8")


# ── Postgres ────────────────────────────────────────────────────────────────


def _apply_postgres(conn: Any) -> None:
    """Apply the Phase 4B extension SQL against a live Postgres connection.

    The ONE chokepoint of ``apply_up`` / ``ensure_phase4b`` / the CLI, so every path runs under
    the shared short ``lock_timeout`` + retry (#2666) instead of waiting on a lock forever."""
    sql = _read_sql(_POSTGRES_FILE)

    def _run() -> None:
        with conn.cursor() as cur:
            cur.execute(sql)

    run_with_lock_retry(conn, _run)   # commits on success, RESETs lock_timeout always


def _apply_postgres_down(conn: Any) -> None:
    """Drop Phase 4B objects from Postgres. Idempotent."""
    with conn.cursor() as cur:
        cur.execute("""
            DROP TRIGGER IF EXISTS trg_tasks_updated_at ON tasks;
            DROP INDEX IF EXISTS idx_tasks_status;
            DROP INDEX IF EXISTS idx_tasks_assigned_worker;
            DROP INDEX IF EXISTS idx_tasks_parent;
            DROP INDEX IF EXISTS idx_tasks_creator_role;
            DROP INDEX IF EXISTS idx_tasks_due_at;
            DROP INDEX IF EXISTS idx_contributions_task;
            DROP TABLE IF EXISTS tasks;
        """)
    conn.commit()


# ── Public API ──────────────────────────────────────────────────────────────


def apply_up(conn: Any) -> str:
    """Apply Phase 4B schema."""
    _apply_postgres(conn)
    return "phase4b_tasks_extend.sql"


def apply_down(conn: Any) -> str:
    """Roll back Phase 4B schema."""
    _apply_postgres_down(conn)
    return "phase4b_postgres_down"


def ensure_phase4b(store: Any) -> None:
    """Lazy-apply Phase 4B against a runtime Store's connection.

    Idempotent — safe to call on every API boot. Only applies to postgres stores.
    """
    if store is None:
        return
    if getattr(store, "dialect", None) != "postgres":
        return
    with store._conn() as c:
        _apply_postgres(c)


# ── CLI ─────────────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m services.runtime.migrations_phase4b",
        description="Apply or roll back the Phase 4B (tasks + contributions) schema.",
    )
    p.add_argument("--down", action="store_true",
                   help="Roll back instead of applying.")
    p.add_argument("--url", default=None,
                   help="Override AGENTOS_DB_URL for this invocation.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    from services.api.config import get_db_url
    url = args.url or get_db_url()
    conn = _connect(url)
    try:
        if args.down:
            name = apply_down(conn)
            print(f"[migrations_phase4b] down OK — {name}")
        else:
            name = apply_up(conn)
            print(f"[migrations_phase4b] up   OK — {name}")
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - best-effort close; the CLI process is exiting
            pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
