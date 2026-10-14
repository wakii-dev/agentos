"""Migration: SoT-closeout aggressive-migrate tables (sot-closeout A1, §3 Part A).

Closes the remaining hardcoded BE registries by moving their DATA/METADATA into
Postgres as the source of truth (the executable parts — tool handlers, archetype
validation semantics, redaction logic — STAY in code; see the keep-code boundary
in docs/specs/sot-closeout-and-caching-layer.html §2).

Three tables (idempotent DDL + idempotent seed-from-code):

  * ``departments``      — department catalog (FE dropdown / Templates dept filter)
                           with a ``domain`` (vertical) link column so the FE maps
                           dept → domain from the DB instead of a substring map.
                           No prior table existed; seeded from the FE's hardcoded
                           ``DEPARTMENTS`` grouping.
  * ``tool_catalog``     — METADATA for the built-in MCP tools (description,
                           risk_level, delegation_level, enabled). The Python
                           HANDLERS stay code, bound by tool name; only the
                           editable metadata is DB-backed. Seeded from
                           ``tools.builtin_tools`` registrations.
  * ``agent_archetypes`` — METADATA for the base agent archetypes (label,
                           delegation_level, default_tools, enabled). The archetype
                           SEMANTICS (config_schema validation) stay code; only the
                           editable metadata is DB-backed. Seeded from
                           ``agent_types`` registrations.

Seed-then-load parity: each store seeds the SAME data the code registers, then
loads metadata FROM the DB; on any DB error it falls back to the in-code seed, so
behaviour is identical whether the read hits the DB or the fallback (fail-safe).

Mirrors the ``domains`` migration: one ``apply_postgres(conn)`` wired into
``migrations/__init__.apply``. All seed values mirror the authoritative in-code
constants; Vietnamese strings are i18n display labels (allowed in seed).
"""
from __future__ import annotations

import json

# ── Department seed (mirrors the FE's hardcoded DEPARTMENTS grouping) ──────────
# Each department links to a governing ``domain`` (vertical slug in the ``domains``
# catalog) so the FE derives dept → domain from the DB. The ``domain_filters`` list
# preserves the FE's substring grouping (a dept may surface templates from several
# related domain slugs). ``'all'`` is the FE-only "show everything" pseudo-dept and
# is NOT seeded (the FE renders it client-side).
_DEPARTMENT_SEED: tuple[dict, ...] = (
    {"slug": "finance", "name": "Tài chính", "domain": "finance",
     "domain_filters": ["finance", "tax", "tax_reconciliation", "cash", "cod"],
     "icon": "DollarSign", "display_order": 10},
    {"slug": "hr", "name": "Nhân sự", "domain": "hr",
     "domain_filters": ["hr", "payroll"],
     "icon": "Users", "display_order": 20},
    {"slug": "procurement", "name": "Mua hàng", "domain": "general",
     "domain_filters": ["procurement", "po"],
     "icon": "Package", "display_order": 30},
    # NOTE: "longchau" is a TENANT brand (chain ``long_chau``), NOT a global
    # department. It was removed from this catalog (a tenant brand mis-modeled as a
    # global department surfaced a confusing, structurally-empty tab to every
    # tenant). See migrations/departments_longchau_cleanup.py for the corrective
    # DELETE on already-seeded DBs. Do NOT re-add it here.
    {"slug": "bank", "name": "Ngân hàng", "domain": "finance",
     "domain_filters": ["bank", "reconciliation"],
     "icon": "Landmark", "display_order": 50},
)


def seed_departments() -> list[dict]:
    """JSON-safe copy of the department seed (single source for the in-memory store)."""
    return [json.loads(json.dumps(d)) for d in _DEPARTMENT_SEED]


POSTGRES_DDL = [
    # ── departments (catalog + domain/vertical link) ──────────────────────────
    """
    CREATE TABLE IF NOT EXISTS departments (
        slug           TEXT PRIMARY KEY,
        name           TEXT NOT NULL,
        domain         TEXT NOT NULL DEFAULT 'general',
        domain_filters JSONB NOT NULL DEFAULT '[]',
        icon           TEXT NOT NULL DEFAULT '',
        display_order  INTEGER NOT NULL DEFAULT 100,
        enabled        BOOLEAN NOT NULL DEFAULT TRUE,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_departments_domain ON departments(domain)",
    # ── tool_catalog (METADATA only — handlers stay code) ─────────────────────
    """
    CREATE TABLE IF NOT EXISTS tool_catalog (
        name             TEXT PRIMARY KEY,
        description      TEXT NOT NULL DEFAULT '',
        risk_level       TEXT NOT NULL DEFAULT 'medium',
        delegation_level TEXT NOT NULL DEFAULT 'L1',
        enabled          BOOLEAN NOT NULL DEFAULT TRUE,
        updated_by       TEXT NOT NULL DEFAULT 'seed',
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # ── agent_archetypes (METADATA only — config_schema validation stays code) ─
    """
    CREATE TABLE IF NOT EXISTS agent_archetypes (
        type_id          TEXT PRIMARY KEY,
        label            TEXT NOT NULL DEFAULT '',
        label_en         TEXT NOT NULL DEFAULT '',
        delegation_level INTEGER NOT NULL DEFAULT 0,
        default_tools    JSONB NOT NULL DEFAULT '[]',
        enabled          BOOLEAN NOT NULL DEFAULT TRUE,
        updated_by       TEXT NOT NULL DEFAULT 'seed',
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # R-7: bilingual archetype (Tổ/Team) label on already-seeded DBs (idempotent).
    "ALTER TABLE agent_archetypes ADD COLUMN IF NOT EXISTS label_en TEXT NOT NULL DEFAULT ''",
]


def _seed(conn) -> None:
    """Idempotent seed of all three tables from the in-code constants. The tool +
    archetype seeds are materialised from the live code registries so the DB row IS
    the same metadata the code registers (seed-then-load parity). ON CONFLICT DO
    NOTHING so re-runs + admin edits are never clobbered."""
    from psycopg.types.json import Json

    with conn.cursor() as cur:
        for d in _DEPARTMENT_SEED:
            cur.execute(
                "INSERT INTO departments "
                "(slug, name, domain, domain_filters, icon, display_order) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (slug) DO NOTHING",
                (d["slug"], d["name"], d["domain"],
                 Json(d["domain_filters"]), d["icon"], d["display_order"]),
            )
        for t in _tool_seed_rows():
            cur.execute(
                "INSERT INTO tool_catalog "
                "(name, description, risk_level, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, TRUE, 'seed') "
                "ON CONFLICT (name) DO NOTHING",
                (t["name"], t["description"], t["risk_level"], t["delegation_level"]),
            )
        for a in _archetype_seed_rows():
            cur.execute(
                "INSERT INTO agent_archetypes "
                "(type_id, label, label_en, delegation_level, default_tools, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, TRUE, 'seed') "
                "ON CONFLICT (type_id) DO NOTHING",
                (a["type_id"], a["label"], a.get("label_en") or a["label"],
                 a["delegation_level"], Json(a["default_tools"])),
            )
            # Backfill label_en on rows seeded BEFORE this column existed (only when
            # still blank — never clobber an admin-edited label_en).
            cur.execute(
                "UPDATE agent_archetypes SET label_en = %s "
                "WHERE type_id = %s AND (label_en IS NULL OR label_en = '')",
                (a.get("label_en") or a["label"], a["type_id"]),
            )
    conn.commit()


def _tool_seed_rows() -> list[dict]:
    """Materialise the built-in tool metadata from the live ToolRegistry seed (the
    single code source). Imported lazily so this migration module stays import-safe."""
    from ..tools.tool_catalog_seed import tool_seed_rows
    return tool_seed_rows()


def _archetype_seed_rows() -> list[dict]:
    """Materialise the base archetype metadata from the live agent_types registry
    (the single code source). Imported lazily so this stays import-safe."""
    from ..agent_types.archetype_seed import archetype_seed_rows
    return archetype_seed_rows()


def apply_postgres(conn) -> None:
    """Apply the SoT-closeout DDL + seed. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
    _seed(conn)
