"""Phase 3 — workflow template seed.

**The DDL that used to live here is gone.** ``workflows``, ``workflow_versions``
and ``workflow_schedules`` — plus the ``agents`` column extensions — are now
created by the single DDL owner ``migrations/agentos_core.py`` (SDD ch.2.3,
B-P1-06), complete and in one place, with explicit constraint names and the v3
lifecycle vocabulary. Spreading a table's real shape across a CREATE here and
ALTERs in four other modules is precisely what that finding was about.

``PHASE3_DDL`` is therefore empty and ``apply_phase3`` / ``ensure_phase3`` are
no-ops. The deploy gate (``services/runtime/migrate.py``) and the API lifespan
(``services/api/_app_bootstrap.py``) no longer call them (TD-0387). They remain
ONLY as compat names for the callers outside that change's ownership —
``ai/eval/kb_golden_synth.py`` and the test harness (``services/tests/conftest.py``,
``test_migration_registry_split.py``). Delete this module once those drop the call;
do not add a new caller.

``seed_workflow_templates`` below is SUPERSEDED and has no production caller: the
API lifespan seeds through ``workflow_versions.seed_workflow_templates``, which
leaves a human-edited row alone (this one's ``ON CONFLICT DO UPDATE`` would
overwrite it). Do not call it. Historic note on what it did: the baked template
catalog on disk → rows in ``workflows``. One behaviour change for v3: a seeded template
lands as ``'published'``, not ``'active'`` — ``'active'`` is not in the v3
workflow vocabulary at all (``draft · tested · published · deprecated ·
archived``), and the ETL applies the same ``'active' → 'published'`` mapping to v2
rows (SDD 2.5, fact-fix #1).

PostgreSQL only. Idempotent.
"""
from __future__ import annotations

from typing import Any

# Intentionally empty — see the module docstring. Do NOT add DDL here; a table's
# shape belongs to its owner (``agentos_core`` for everything workflow/run).
PHASE3_DDL: list[str] = []


def apply_phase3(conn: Any) -> None:
    """No-op (the DDL moved to ``agentos_core``). Kept for call-site stability."""
    for ddl in PHASE3_DDL:  # pragma: no cover - empty by design
        with conn.cursor() as cur:
            cur.execute(ddl)


def ensure_phase3(store: Any) -> None:
    """No-op (the DDL moved to ``agentos_core``). Kept for call-site stability."""
    return None


def _seed_tenant_for(wf_id: str, domain: str) -> str:
    """Map a baked template to its owning tenant (a hard isolation boundary).

    The baked catalog is split by chain: Long Châu templates (domain ``longchau``
    or an id prefixed ``longchau.``) belong to the ``long_chau`` tenant; everything
    else (finance / hr / legal / support / operations + the FPTShop cross-domain
    overview) belongs to ``fptshop``. Stamping a concrete tenant — rather than
    leaving NULL — is REQUIRED: the user-facing workflow list and get filter
    strictly by ``tenant_id``, so a NULL-tenant seed row would be invisible to
    EVERY tenant and the template catalog would look empty. Returned as TEXT
    (psycopg does not implicitly cast)."""
    if (domain or "").lower() == "longchau" or (wf_id or "").startswith("longchau."):
        return "long_chau"
    return "fptshop"


def seed_workflow_templates(store: Any) -> None:
    """Seed the static workflow templates from disk into the database (idempotent).

    Runs at API startup. ``INSERT … ON CONFLICT DO UPDATE`` keeps
    ``definition_json`` in sync with the baked templates (they are the
    authoritative source for static workflows) and re-stamps ``tenant_id`` so a row
    seeded before that column was populated is repaired on the next start.
    """
    import json
    from pathlib import Path

    if store.dialect != "postgres":
        return

    tpl_dir = Path(__file__).resolve().parents[1] / "templates"
    if not tpl_dir.exists():
        tpl_dir = Path("/app/templates")
    if not tpl_dir.exists():
        return

    with store._conn() as conn:
        with conn.cursor() as cur:
            for path in sorted(tpl_dir.glob("*.json")):
                if path.name.startswith("_"):
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
                wf_id = data.get("id", path.stem)
                tenant_id = _seed_tenant_for(wf_id, data.get("domain", ""))
                cur.execute(
                    """INSERT INTO workflows (id, name, description, version, domain,
                        owner_role, definition_json, status, created_by, tenant_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'published', 'seed', %s)
                    ON CONFLICT (id) DO UPDATE SET
                        definition_json = EXCLUDED.definition_json,
                        tenant_id = EXCLUDED.tenant_id,
                        updated_at = NOW()
                    """,
                    (wf_id, data.get("name", ""), data.get("description", ""),
                     data.get("version", "1.0.0"), data.get("domain", ""),
                     data.get("owner_role", ""), json.dumps(data), tenant_id),
                )
        conn.commit()
