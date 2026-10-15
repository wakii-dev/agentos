#!/usr/bin/env python3
"""Seed database with workflow templates and worker configs.

Reads templates/*.json → inserts into workflows table.
Updates workers with config_json from bootstrap_finance data.
Idempotent (ON CONFLICT DO UPDATE).

Usage:
    AGENTOS_DB_URL=postgresql://agentos:agentos@localhost:5432/agentos python scripts/seed_db.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure repo root is importable
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEMPLATE_DIR = ROOT / "templates"


def seed_workflows(conn, dialect: str) -> int:
    """Insert workflow templates into DB. Returns count."""
    count = 0
    for path in sorted(TEMPLATE_DIR.glob("*.json")):
        if path.name.startswith("_"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        wf_id = data.get("id", path.stem)
        name = data.get("name", "")
        description = data.get("description", "")
        version = data.get("version", "1.0.0")
        domain = data.get("domain", "")
        owner_role = data.get("owner_role", "")

        if dialect == "postgres":
            from psycopg.types.json import Json
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
                    "definition_json, status, created_by) "
                    # 'published', NOT v2's 'active': the v3 workflow lifecycle is
                    # draft·tested·published·deprecated·archived (ONE owner:
                    # services/runtime/migrations/_status_vocab.py, which renders
                    # chk_workflows_status). 'active' violated that CHECK and left the
                    # api pod in Init:Error on a fresh database. The v2→v3 ETL performs
                    # the same 'active'→'published' mapping (_core_ddl_lifecycle.py).
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 'published', 'seed') "
                    "ON CONFLICT (id) DO UPDATE SET "
                    "name=EXCLUDED.name, description=EXCLUDED.description, "
                    "version=EXCLUDED.version, definition_json=EXCLUDED.definition_json, "
                    "updated_at=NOW()",
                    (wf_id, name, description, version, domain, owner_role, Json(data)),
                )
        else:
            conn.execute(
                "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
                "definition_json, status, created_by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'published', 'seed') "
                "ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, description=excluded.description, "
                "version=excluded.version, definition_json=excluded.definition_json",
                (wf_id, name, description, version, domain, owner_role, json.dumps(data)),
            )
        count += 1
    conn.commit()
    return count


def seed_workers(conn, dialect: str) -> int:
    """Update workers with config_json. Returns count."""
    from services.runtime.workers.bootstrap_finance import _FINANCE_WORKERS, _HUMAN_WORKER

    count = 0
    all_workers = _FINANCE_WORKERS + [_HUMAN_WORKER]

    for defn in all_workers:
        worker_id = defn["worker_id"]
        display_name = defn["display_name"]
        # No skill-type column on ``workers`` in v3 (OQ-22 / ADR-0058 §6): the skill
        # type is derived from the capability links seeded below, so nothing to read
        # off the roster dict here.
        owner_role = defn["owner_role"]
        risk_level = defn["risk_level"]

        if dialect == "postgres":
            with conn.cursor() as cur:
                cur.execute(
                    # No skill-type column in v3 — same writer shape as
                    # ``migrations_run._WORKER_UPSERT_PG``; the skill type is derived
                    # from the capability links seeded below.
                    "INSERT INTO workers (worker_id, display_name, owner_role, version, "
                    "status, risk_level) "
                    "VALUES (%s, %s, %s, '1.0.0', 'active', %s) "
                    "ON CONFLICT (worker_id) DO UPDATE SET "
                    "display_name=EXCLUDED.display_name, "
                    "owner_role=EXCLUDED.owner_role, risk_level=EXCLUDED.risk_level, "
                    "updated_at=NOW()",
                    (worker_id, display_name, owner_role, risk_level),
                )
        else:
            conn.execute(
                "INSERT INTO workers (worker_id, display_name, owner_role, version, "
                "status, risk_level) "
                "VALUES (?, ?, ?, '1.0.0', 'active', ?) "
                "ON CONFLICT(worker_id) DO UPDATE SET "
                "display_name=excluded.display_name, "
                "owner_role=excluded.owner_role, risk_level=excluded.risk_level",
                (worker_id, display_name, owner_role, risk_level),
            )
        count += 1
    conn.commit()
    return count


def main() -> int:
    # DB URL via the central config getter (no scattered env reads). Postgres-only:
    # the deployment mandate has no SQLite/filesystem fallback.
    from services.api.config import get_db_url

    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        print("[seed_db] ERROR: AGENTOS_DB_URL must be a postgresql:// URL", file=sys.stderr)
        return 1
    import psycopg
    from psycopg.rows import dict_row
    try:
        conn = psycopg.connect(url, row_factory=dict_row)
    except Exception as exc:
        print(f"[seed_db] ERROR: Cannot connect to database: {exc}", file=sys.stderr)
        return 1
    dialect = "postgres"

    # No schema pre-step. The v2 seed applied a kind→archetype column rename here so an
    # initContainer seeding a live v2 DB would not crash; AgentOS v3 is a NEW database
    # created with the final names (``migrations/agentos_core``) and the rename module was
    # deleted with the rest of the v2 history steps — there is nothing to rename.

    try:
        wf_count = seed_workflows(conn, dialect)
        print(f"[seed_db] Seeded {wf_count} workflows")

        worker_count = seed_workers(conn, dialect)
        print(f"[seed_db] Seeded {worker_count} workers")
    except Exception as exc:
        print(f"[seed_db] ERROR: Seed failed: {exc}", file=sys.stderr)
        conn.close()
        return 1
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
