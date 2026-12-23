"""Phase 4A/4B migration runner (standalone CLI).

Applies (up) or rolls back (down) the Phase 4A/4B schema against the database in
``AGENTOS_DB_URL``. Optionally seeds the bootstrap digital workers from
``services.runtime.workers.registry``.

PostgreSQL only — uses ``migrations/phase4/postgres.sql`` (or
``postgres_down.sql`` for ``--down``) via psycopg 3.

v3 ordering note
----------------
``apply_up`` now applies ``migrations.agentos_core`` FIRST. The phase-4 SQL no
longer creates the digital-workforce tables (that is ``agentos_core``'s job, SDD
ch.2.3), and ``phase4b_tasks_extend.sql`` declares
``tasks.assigned_worker_id REFERENCES workers(worker_id)`` — so ``workers`` has to
exist before it runs. This mirrors the boot/deploy path, where
``migrations._apply_all`` also runs ``agentos_core`` first; both paths therefore
build the same schema.

CLI
---
::

    python -m services.runtime.migrations_run            # up
    python -m services.runtime.migrations_run --down     # down (drop)
    python -m services.runtime.migrations_run --seed     # up + seed bootstrap workers
    python -m services.runtime.migrations_run --url URL  # override env
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Any

from services.runtime.tenant_stamp import HO_TENANT, inherited_tenant_params, inherited_tenant_sql
from services.runtime.workers.db import connect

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
    """Apply the AgentOS core + Phase 4A/4B schema. Returns the base SQL basename."""
    from services.runtime.migrations import agentos_core

    # Core first: the phase-4 SQL references ``workers`` / ``runs`` but no longer
    # creates them.
    agentos_core.apply_postgres(conn)
    sql = _read_sql("postgres.sql")
    with conn.cursor() as cur:
        cur.execute(sql)
        for ext_name in _POSTGRES_EXTENSIONS:
            cur.execute(_read_sql(ext_name))
    conn.commit()
    return "postgres.sql"


def apply_down(conn: Any) -> str:
    """Roll back the Phase 4A/4B schema (NOT the core workforce tables — see
    ``postgres_down.sql``). Returns the basename of the SQL file used."""
    sql = _read_sql("postgres_down.sql")
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    return "postgres_down.sql"


# ── Bootstrap worker seeding ────────────────────────────────────────────────

# No ``archetype`` column: a worker's skill types come from
# ``job_roles.default_skill_types`` (OQ-22 / ADR-0058 §6), so the registry's skill
# type is deliberately NOT written here.
#
# ``tenant_id``: the bootstrap roster is platform-owned → the head office
# (``tenant_stamp``, TD-1207 — never ''). Written on INSERT only: the conflict branch
# does NOT touch it, so a persona ``org_seed.assign_bootstrap_personas`` (or an admin)
# re-homed to a chain keeps that home on every boot.
_WORKER_UPSERT_PG = """
INSERT INTO workers
    (worker_id, display_name, owner_role, version, status, risk_level, tenant_id)
VALUES
    (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (worker_id) DO UPDATE SET
    display_name = EXCLUDED.display_name,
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

# The capability link inherits its worker's tenant (TD-1207).
_LINK_UPSERT_PG = f"""
INSERT INTO worker_capabilities (worker_id, capability, priority, tenant_id)
VALUES (%s, %s, %s, {inherited_tenant_sql("workers", "worker_id")})
ON CONFLICT (worker_id, capability) DO UPDATE SET priority = EXCLUDED.priority
"""


def seed_bootstrap_workers(conn: Any) -> int:
    """Insert/update the bootstrap digital workers from the singleton registry.

    Returns the number of workers written. Idempotent.
    """
    from services.runtime.workers.registry import worker_registry

    specs = worker_registry.list_all()

    with conn.cursor() as cur:
        for spec in specs:
            cur.execute(_WORKER_UPSERT_PG, (
                spec.worker_id, spec.display_name, spec.owner_role,
                spec.version, spec.status, spec.risk_level, HO_TENANT,
            ))
            for i, cap in enumerate(spec.capabilities):
                cur.execute(_CAP_UPSERT_PG, (cap.name, cap.description))
                cur.execute(_LINK_UPSERT_PG, (
                    spec.worker_id, cap.name, i,
                    *inherited_tenant_params(None, spec.worker_id)))
    conn.commit()
    return len(specs)


# ── CLI ─────────────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m services.runtime.migrations_run",
        description="Apply or roll back the Phase 4A/4B schema.",
    )
    p.add_argument("--down", action="store_true",
                   help="Roll back instead of applying.")
    p.add_argument("--seed", action="store_true",
                   help="After up-migration, seed the bootstrap digital workers.")
    p.add_argument("--url", default=None,
                   help="Override the configured database URL for this invocation.")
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
                n = seed_bootstrap_workers(conn)
                print(f"[migrations_run] seed OK — wrote {n} bootstrap workers")
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - best-effort close; the process is exiting
            pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
