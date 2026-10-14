"""Phase 4A migration runner.

Applies (up) or rolls back (down) the Phase 4A schema against the database
indicated by ``AGENTOPS_DB_URL``.  Optionally seeds the 7 bootstrap agents
from :mod:`services.runtime.agents.registry`.

PostgreSQL only — uses ``migrations/phase4/postgres.sql``
(or ``postgres_down.sql`` when ``--down`` is passed) via psycopg 3.

CLI
---
::

    python -m services.runtime.migrations_run            # up
    python -m services.runtime.migrations_run --down     # down (drop)
    python -m services.runtime.migrations_run --seed     # up + seed 7 agents
    python -m services.runtime.migrations_run --url URL  # override env
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Any

from services.runtime.agents.db import connect

# Directory containing the per-dialect SQL files.
SQL_DIR = pathlib.Path(__file__).parent / "migrations" / "phase4"


def _read_sql(name: str) -> str:
    """Read a SQL file from ``SQL_DIR``; fail loudly if missing."""
    path = SQL_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Migration SQL not found: {path}")
    return path.read_text(encoding="utf-8")


# Extra SQL files applied after the base script.
_POSTGRES_EXTENSIONS = (
    "phase4b_tasks_extend.sql",
)


def apply_up(conn: Any) -> str:
    """Apply the Phase 4A + 4B schema. Returns the basename of the base SQL file."""
    sql = _read_sql("postgres.sql")
    with conn.cursor() as cur:
        cur.execute(sql)
        for ext_name in _POSTGRES_EXTENSIONS:
            cur.execute(_read_sql(ext_name))
    conn.commit()
    return "postgres.sql"


def apply_down(conn: Any) -> str:
    """Roll back the Phase 4A schema. Returns the basename of the SQL file used."""
    sql = _read_sql("postgres_down.sql")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    return "postgres_down.sql"


# ── Agent seeding ───────────────────────────────────────────────────────────


_AGENT_UPSERT_PG = """
INSERT INTO agents
    (agent_id, display_name, archetype, owner_role, version, status, risk_level)
VALUES
    (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (agent_id) DO UPDATE SET
    display_name = EXCLUDED.display_name,
    archetype    = EXCLUDED.archetype,
    owner_role   = EXCLUDED.owner_role,
    version      = EXCLUDED.version,
    status       = EXCLUDED.status,
    risk_level   = EXCLUDED.risk_level
"""

_CAP_UPSERT_PG = """
INSERT INTO capabilities (name, description)
VALUES (%s, %s)
ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description
"""

_LINK_UPSERT_PG = """
INSERT INTO agent_capabilities (agent_id, capability_name, priority)
VALUES (%s, %s, %s)
ON CONFLICT (agent_id, capability_name) DO UPDATE SET priority = EXCLUDED.priority
"""


def seed_bootstrap_agents(conn: Any) -> int:
    """Insert/update the 7 bootstrap agents from the singleton registry.

    Returns the number of agents written. Idempotent.
    """
    from services.runtime.agents.registry import agent_registry

    specs = agent_registry.list_all()

    with conn.cursor() as cur:
        for spec in specs:
            cur.execute(_AGENT_UPSERT_PG, (
                spec.agent_id, spec.display_name, spec.archetype,
                spec.owner_role, spec.version, spec.status, spec.risk_level,
            ))
            for i, cap in enumerate(spec.capabilities):
                cur.execute(_CAP_UPSERT_PG, (cap.name, cap.description))
                cur.execute(_LINK_UPSERT_PG, (spec.agent_id, cap.name, i))
    conn.commit()
    return len(specs)


# ── CLI ─────────────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m services.runtime.migrations_run",
        description="Apply or roll back the Phase 4A schema.",
    )
    p.add_argument("--down", action="store_true",
                   help="Roll back instead of applying.")
    p.add_argument("--seed", action="store_true",
                   help="After up-migration, seed the 7 bootstrap agents.")
    p.add_argument("--url", default=None,
                   help="Override AGENTOPS_DB_URL for this invocation.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    from services.api.config import get_db_url
    url = args.url or get_db_url()
    conn = connect(url)
    try:
        if args.down:
            name = apply_down(conn)
            print(f"[migrations_run] down OK — applied {name}")
        else:
            name = apply_up(conn)
            print(f"[migrations_run] up   OK — applied {name}")
            if args.seed:
                n = seed_bootstrap_agents(conn)
                print(f"[migrations_run] seed OK — wrote {n} bootstrap agents")
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
