"""Migration: SoT-closeout tables + seed-from-code (sot-closeout A1, §3 Part A).

Closes the remaining hardcoded backend registries by moving their DATA/METADATA
into Postgres as the source of truth. The executable parts — tool handlers, skill-
type validation semantics, redaction logic — STAY in code.

What this module owns in v3
---------------------------
* ``tool_catalog`` — METADATA for the built-in MCP tools (description, risk_level,
  delegation_level, enabled). The Python HANDLERS stay in code, bound by tool name;
  only the editable metadata is DB-backed. Seeded from the live tool registry.
* the **seed** for ``skill_types`` — label, bilingual label, delegation level and
  default tools for the built-in skill types, materialised from the live
  ``skill_types`` registry so the DB row IS the metadata the code registers
  (seed-then-load parity, with an in-code fallback on any DB error).

What moved out
--------------
* ``agent_archetypes`` → the table is now ``skill_types`` and its **DDL belongs to
  ``agentos_core``** (it gained ``tenant_id`` / ``spec_json`` / ``origin`` /
  ``approved_by`` so an APPROVED proposal is durable instead of living in process
  memory). Only the seed stays here.
* ``departments`` → replaced by the tenant-scoped, parent-linked ``org_units``
  (SDD ch.2.3; v2's ``departments.slug`` was a GLOBAL primary key, so a tree could
  not hang off it). No DDL and no DB seed here any more: an organisation tree is
  tenant data and T-1 seeds the real one. ``seed_departments()`` is KEPT because
  ``departments_store`` uses it as its in-memory fail-safe list.

Mirrors the ``domains`` migration shape: one ``apply_postgres(conn)`` wired into
``migrations/__init__.apply``. Vietnamese strings are i18n display labels.
"""
from __future__ import annotations

import json

# ── Organisation-unit seed (display metadata for the functional groupings) ────
# Each unit links to a governing ``domain`` (a vertical slug in the ``domains``
# catalog) so the UI derives unit → domain from data. ``domain_filters`` preserves
# the grouping (one unit may surface templates from several related domain slugs).
# NOT inserted into the database by this migration — see the module docstring.
_ORG_UNIT_SEED: tuple[dict, ...] = (
    {"slug": "finance", "name": "Tài chính", "domain": "finance",
     "domain_filters": ["finance", "tax", "tax_reconciliation", "cash", "cod"],
     "icon": "DollarSign", "display_order": 10},
    {"slug": "hr", "name": "Nhân sự", "domain": "hr",
     "domain_filters": ["hr", "payroll"],
     "icon": "Users", "display_order": 20},
    {"slug": "procurement", "name": "Mua hàng", "domain": "general",
     "domain_filters": ["procurement", "po"],
     "icon": "Package", "display_order": 30},
    # NOTE: "longchau" is a TENANT brand (chain ``long_chau``), NOT an organisation
    # unit. v2 had it as a global department row and needed a corrective DELETE
    # migration to remove it; v3 simply never seeds it. Do NOT re-add it here.
    {"slug": "bank", "name": "Ngân hàng", "domain": "finance",
     "domain_filters": ["bank", "reconciliation"],
     "icon": "Landmark", "display_order": 50},
)


def seed_departments() -> list[dict]:
    """JSON-safe copy of the organisation-unit seed.

    Still named ``seed_departments`` because it is imported under that name by
    ``departments_store`` as its in-memory fail-safe list; the data it returns is
    the ``org_units`` display metadata.
    """
    return [json.loads(json.dumps(d)) for d in _ORG_UNIT_SEED]


POSTGRES_DDL = [
    # ── tool_catalog (METADATA only — handlers stay in code) ──────────────────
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
]


def _seed(conn) -> None:
    """Idempotent seed of ``tool_catalog`` + ``skill_types`` from the in-code
    registries. ``ON CONFLICT DO NOTHING`` so a re-run — and any admin edit — is
    never clobbered."""
    from psycopg.types.json import Json

    with conn.cursor() as cur:
        for t in _tool_seed_rows():
            cur.execute(
                "INSERT INTO tool_catalog "
                "(name, description, risk_level, delegation_level, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, TRUE, 'seed') "
                "ON CONFLICT (name) DO NOTHING",
                (t["name"], t["description"], t["risk_level"], t["delegation_level"]),
            )
        for a in _skill_type_seed_rows():
            # tenant_id stays NULL = platform-wide (the built-in types);
            # origin defaults to 'builtin' in the DDL.
            cur.execute(
                "INSERT INTO skill_types "
                "(type_id, label, label_en, delegation_level, default_tools, enabled, updated_by) "
                "VALUES (%s, %s, %s, %s, %s, TRUE, 'seed') "
                "ON CONFLICT (type_id) DO NOTHING",
                (a["type_id"], a["label"], a.get("label_en") or a["label"],
                 a["delegation_level"], Json(a["default_tools"])),
            )
            # #1620 backfill: a row seeded before its code EN label existed carries the
            # VN fallback (label_en = label). Upgrade it ONLY while still seed-owned —
            # an admin edit (updated_by ≠ 'seed') is never clobbered. Idempotent.
            if a.get("label_en") and a["label_en"] != a["label"]:
                cur.execute(
                    "UPDATE skill_types SET label_en = %s, updated_at = NOW() "
                    "WHERE type_id = %s AND updated_by = 'seed' "
                    "AND (label_en = '' OR label_en = label)",
                    (a["label_en"], a["type_id"]),
                )
    conn.commit()


def _tool_seed_rows() -> list[dict]:
    """Materialise built-in tool metadata from the live ToolRegistry seed (the one
    code source). Imported lazily so this migration stays import-safe."""
    try:
        from ..tools.tool_catalog_seed import tool_seed_rows
        return tool_seed_rows()
    except Exception:  # donor skeleton: tool/skill engine removed — catalog seeds empty
        return []


def _skill_type_seed_rows() -> list[dict]:
    """Materialise built-in skill-type metadata from the live ``skill_types``
    registry (the one code source). Imported lazily so this stays import-safe."""
    try:
        from ..skill_types.skill_type_seed import skill_type_seed_rows
        return skill_type_seed_rows()
    except Exception:  # donor skeleton: skill-type registry removed — seeds empty
        return []


def apply_postgres(conn) -> None:
    """Apply the SoT-closeout DDL + seed. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
    _seed(conn)
