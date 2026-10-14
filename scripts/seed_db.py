#!/usr/bin/env python3
"""Seed database with workflow templates and agent configs.

Reads templates/*.json → inserts into workflows table.
Updates agents with config_json from bootstrap_finance data.
Idempotent (ON CONFLICT DO UPDATE).

Usage:
    AGENTOPS_DB_URL=postgresql://agentops:agentops@localhost:5432/agentops python scripts/seed_db.py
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
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', 'seed') "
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
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', 'seed') "
                "ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, description=excluded.description, "
                "version=excluded.version, definition_json=excluded.definition_json",
                (wf_id, name, description, version, domain, owner_role, json.dumps(data)),
            )
        count += 1
    conn.commit()
    return count


def seed_agents(conn, dialect: str) -> int:
    """Update agents with config_json. Returns count."""
    from services.runtime.agents.bootstrap_finance import _FINANCE_AGENTS, _HUMAN_AGENT

    count = 0
    all_agents = _FINANCE_AGENTS + [_HUMAN_AGENT]

    from services.runtime.agents.registry import archetype_for_agent

    for defn in all_agents:
        agent_id = defn["agent_id"]
        display_name = defn["display_name"]
        # AgentKind removed: the `archetype` column holds the archetype, derived from
        # the agent's capabilities (roster dicts carry no "kind"/"archetype" key).
        archetype = archetype_for_agent(defn.get("capabilities", []))
        owner_role = defn["owner_role"]
        risk_level = defn["risk_level"]

        if dialect == "postgres":
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO agents (agent_id, display_name, archetype, owner_role, version, "
                    "status, risk_level) "
                    "VALUES (%s, %s, %s, %s, '1.0.0', 'active', %s) "
                    "ON CONFLICT (agent_id) DO UPDATE SET "
                    "display_name=EXCLUDED.display_name, archetype=EXCLUDED.archetype, "
                    "owner_role=EXCLUDED.owner_role, risk_level=EXCLUDED.risk_level, "
                    "updated_at=NOW()",
                    (agent_id, display_name, archetype, owner_role, risk_level),
                )
        else:
            conn.execute(
                "INSERT INTO agents (agent_id, display_name, archetype, owner_role, version, "
                "status, risk_level) "
                "VALUES (?, ?, ?, ?, '1.0.0', 'active', ?) "
                "ON CONFLICT(agent_id) DO UPDATE SET "
                "display_name=excluded.display_name, archetype=excluded.archetype, "
                "owner_role=excluded.owner_role, risk_level=excluded.risk_level",
                (agent_id, display_name, archetype, owner_role, risk_level),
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
        print("[seed_db] ERROR: AGENTOPS_DB_URL must be a postgresql:// URL", file=sys.stderr)
        return 1
    import psycopg
    from psycopg.rows import dict_row
    try:
        conn = psycopg.connect(url, row_factory=dict_row)
    except Exception as exc:
        print(f"[seed_db] ERROR: Cannot connect to database: {exc}", file=sys.stderr)
        return 1
    dialect = "postgres"

    # Schema hygiene BEFORE seeding: this seed runs as an initContainer, i.e. BEFORE
    # the main api container applies migrations. On a live DB whose agents column is
    # still the legacy ``kind``, seeding ``archetype`` would raise "column archetype
    # does not exist" and crash-loop the pod. Apply the idempotent, data-preserving
    # rename here first (no-op once renamed / on fresh DBs that already declare
    # ``archetype``). Mirrors the lesson from the type_id init-crash.
    try:
        from services.runtime.migrations.agents_rename_kind_to_archetype import (
            apply_postgres as _apply_archetype_rename,
        )
        _apply_archetype_rename(conn)
    except Exception as exc:  # noqa: BLE001 — best-effort; a fresh DB has no agents table yet
        print(f"[seed_db] NOTE: archetype rename pre-step skipped ({exc})", file=sys.stderr)

    try:
        wf_count = seed_workflows(conn, dialect)
        print(f"[seed_db] Seeded {wf_count} workflows")

        agent_count = seed_agents(conn, dialect)
        print(f"[seed_db] Seeded {agent_count} agents")
    except Exception as exc:
        print(f"[seed_db] ERROR: Seed failed: {exc}", file=sys.stderr)
        conn.close()
        return 1
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
