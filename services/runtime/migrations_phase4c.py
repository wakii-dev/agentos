"""Phase 4C migration helper — policy_decisions extension.

PostgreSQL only. Applied via CLI or ensure_phase4c() at boot.

CLI
---
::

    AGENTOS_DB_URL=postgresql://... \\
        python -m services.runtime.migrations_phase4c
    AGENTOS_DB_URL=... \\
        python -m services.runtime.migrations_phase4c --down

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

_POSTGRES_FILE = "phase4c_policy_extend.sql"


def _read_sql(name: str) -> str:
    path = SQL_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Migration SQL not found: {path}")
    return path.read_text(encoding="utf-8")


# ── Postgres ────────────────────────────────────────────────────────────────


def _apply_postgres(conn: Any) -> None:
    """Apply the Phase 4C SQL. The ONE chokepoint of ``apply_up`` / ``ensure_phase4c`` / the CLI,
    so every path runs under the shared short ``lock_timeout`` + retry (#2666)."""
    sql = _read_sql(_POSTGRES_FILE)

    def _run() -> None:
        with conn.cursor() as cur:
            cur.execute(sql)

    run_with_lock_retry(conn, _run)   # commits on success, RESETs lock_timeout always


def _apply_postgres_down(conn: Any) -> None:
    """Drop the indexes + CHECK constraint added by UP. Columns kept (data-safe)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            DROP INDEX IF EXISTS idx_policy_decisions_policy_name;
            DROP INDEX IF EXISTS idx_policy_decisions_effect;
            DROP INDEX IF EXISTS idx_policy_decisions_decided_at;
            ALTER TABLE policy_decisions
                DROP CONSTRAINT IF EXISTS chk_policy_decisions_effect;
            """
        )
    conn.commit()


# ── Public API ──────────────────────────────────────────────────────────────


def apply_up(conn: Any) -> str:
    """Apply Phase 4C schema."""
    _apply_postgres(conn)
    return _POSTGRES_FILE


def apply_down(conn: Any) -> str:
    """Roll back Phase 4C schema."""
    _apply_postgres_down(conn)
    return "phase4c_postgres_down"


def ensure_phase4c(store: Any) -> None:
    """Lazy-apply Phase 4C against a runtime Store's connection.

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
        prog="python -m services.runtime.migrations_phase4c",
        description="Apply or roll back the Phase 4C policy_decisions extension.",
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
            print(f"[migrations_phase4c] down OK — {name}")
        else:
            name = apply_up(conn)
            print(f"[migrations_phase4c] up   OK — {name}")
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - best-effort close; the CLI process is exiting
            pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
