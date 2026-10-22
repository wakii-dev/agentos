"""Migration ``tenant_id_not_blank`` — no row is ever tenant '' or 'ho' (TD-1207 / TD-1208).

TD-1207 (fail-open tenancy). The workforce / lifecycle tables declared
``tenant_id TEXT NOT NULL DEFAULT ''``; writers that omitted the column produced
"untagged" rows and readers treated '' as visible to every tenant. The writers now
stamp a tenant (``services/runtime/tenant_stamp``); this migration converges the
rows that already exist and makes the state unrepresentable:

1. **Backfill** every '' row — a child row from its PARENT's tenant when the parent
   has one, else the head office (``ho_access.HO_TENANT`` = ``frt``):

   * ``workers`` — its org unit's tenant, else head office;
   * ``org_units`` — head office (the platform department catalog);
   * ``worker_capabilities`` — its worker's tenant (workers are backfilled first);
   * ``workflow_versions`` / ``workflow_schedules`` — their workflow's tenant;
   * ``run_steps`` / ``audit_events`` — their run's tenant (system events: head office).

2. **Enforce**: ``ALTER COLUMN tenant_id DROP DEFAULT`` (a writer that forgets the
   tenant now fails loud on NOT NULL instead of minting '') + a named
   ``CHECK (tenant_id <> '')`` added ``NOT VALID`` then ``VALIDATE``d.

TD-1208 (B 2026-10-22: ``frt`` and ``ho`` are ONE head office, canonical ``frt``):
every ``tenant_id = 'ho'`` row in the same tables + ``job_roles`` (seeded alongside
the org tree) is re-homed to ``frt``. Soft, never a DELETE: an ``org_units`` row whose
slug already exists under ``frt`` (``uq_org_units_tenant_slug``) is soft-retired —
``enabled = FALSE`` and slug ``retired-<id>`` — and a colliding ``job_roles`` name
(``uq_job_roles_tenant_name``, no status column) gets a ``[retired <id>]`` suffix.
Both are logged with counts; references (``parent_id`` / ``org_unit_id``) keep
pointing at the retired row, so nothing dangles.

Idempotent: every UPDATE only matches rows still in the bad state, the DROP DEFAULT
is a no-op once dropped, and the CHECK is added only when absent. A missing table
(partial schema) is skipped, not papered over — ``agentos_core`` owns those tables.
"""
from __future__ import annotations

import logging

from ..tenant_stamp import HO_TENANT

logger = logging.getLogger("agentos.runtime.migrations.tenant_id_not_blank")

#: The legacy head-office slug folded into :data:`HO_TENANT` (TD-1208).
LEGACY_HO_TENANT = "ho"

#: Tables whose ``tenant_id`` must never be blank, in backfill order (parents first).
TABLES: tuple[str, ...] = (
    "workers", "org_units", "worker_capabilities", "workflow_versions",
    "workflow_schedules", "run_steps", "audit_events",
)

#: Per-table backfill of '' rows. ``%(ho)s`` = head office. Parent-derived rows skip
#: a parent that is itself blank (``NULLIF``) so the result can never be ''.
_BACKFILL: dict[str, str] = {
    "workers": (
        "UPDATE workers w SET tenant_id = COALESCE("
        "(SELECT NULLIF(o.tenant_id, '') FROM org_units o WHERE o.id = w.org_unit_id), "
        "%(ho)s) WHERE w.tenant_id = ''"
    ),
    "worker_capabilities": (
        "UPDATE worker_capabilities c SET tenant_id = COALESCE("
        "(SELECT NULLIF(w.tenant_id, '') FROM workers w WHERE w.worker_id = c.worker_id), "
        "%(ho)s) WHERE c.tenant_id = ''"
    ),
    "workflow_versions": (
        "UPDATE workflow_versions v SET tenant_id = COALESCE("
        "(SELECT NULLIF(f.tenant_id, '') FROM workflows f WHERE f.id = v.workflow_id), "
        "%(ho)s) WHERE v.tenant_id = ''"
    ),
    "workflow_schedules": (
        "UPDATE workflow_schedules s SET tenant_id = COALESCE("
        "(SELECT NULLIF(f.tenant_id, '') FROM workflows f WHERE f.id = s.workflow_id), "
        "%(ho)s) WHERE s.tenant_id = ''"
    ),
    "run_steps": (
        "UPDATE run_steps s SET tenant_id = COALESCE("
        "(SELECT NULLIF(r.tenant_id, '') FROM runs r WHERE r.run_id = s.run_id), "
        "%(ho)s) WHERE s.tenant_id = ''"
    ),
    "audit_events": (
        "UPDATE audit_events a SET tenant_id = COALESCE("
        "(SELECT NULLIF(r.tenant_id, '') FROM runs r WHERE r.run_id = a.run_id), "
        "%(ho)s) WHERE a.tenant_id = ''"
    ),
}

#: ``org_units`` is (tenant_id, slug)-unique: a row moving into the head office whose
#: slug is already taken there is soft-retired instead of colliding. Shared by the
#: '' backfill and the 'ho' re-home (``%(src)s``).
_ORG_UNITS_REHOME: tuple[str, ...] = (
    "UPDATE org_units o SET tenant_id = %(ho)s, enabled = FALSE, "
    "slug = 'retired-' || replace(o.id, '_', '-'), updated_at = NOW() "
    "WHERE o.tenant_id = %(src)s AND EXISTS (SELECT 1 FROM org_units t "
    "WHERE t.tenant_id = %(ho)s AND t.slug = o.slug)",
    "UPDATE org_units SET tenant_id = %(ho)s, updated_at = NOW() WHERE tenant_id = %(src)s",
)

#: ``job_roles`` is (tenant_id, name)-unique and has no status column.
_JOB_ROLES_REHOME: tuple[str, ...] = (
    "UPDATE job_roles j SET tenant_id = %(ho)s, "
    "name = j.name || ' [retired ' || j.id || ']', updated_at = NOW() "
    "WHERE j.tenant_id = %(src)s AND EXISTS (SELECT 1 FROM job_roles t "
    "WHERE t.tenant_id = %(ho)s AND t.name = j.name)",
    "UPDATE job_roles SET tenant_id = %(ho)s, updated_at = NOW() WHERE tenant_id = %(src)s",
)


def constraint_name(table: str) -> str:
    """The named CHECK this migration owns on ``table``."""
    return f"chk_{table}_tenant_not_blank"


def _exists(cur, table: str) -> bool:
    cur.execute("SELECT to_regclass(%s) IS NOT NULL AS ok", (f"public.{table}",))
    row = cur.fetchone()
    return bool(row["ok"] if isinstance(row, dict) else row[0])


def _run(cur, sql: str, params: dict, label: str) -> int:
    cur.execute(sql, params)
    n = max(0, int(cur.rowcount or 0))
    if n:
        logger.warning("tenant_id_not_blank: %s — %d row(s)", label, n)
    return n


def _rehome(cur, present: set[str], src: str) -> dict[str, int]:
    """Move every ``src``-tenant row of the covered tables to the head office."""
    params = {"ho": HO_TENANT, "src": src}
    moved: dict[str, int] = {}
    if "org_units" in present:
        moved["org_units_retired"] = _run(cur, _ORG_UNITS_REHOME[0], params,
                                          f"org_units {src!r} soft-retired (slug taken)")
        moved["org_units"] = _run(cur, _ORG_UNITS_REHOME[1], params,
                                  f"org_units {src!r} → {HO_TENANT!r}")
    if src and "job_roles" in present:
        moved["job_roles_retired"] = _run(cur, _JOB_ROLES_REHOME[0], params,
                                          f"job_roles {src!r} renamed (name taken)")
        moved["job_roles"] = _run(cur, _JOB_ROLES_REHOME[1], params,
                                  f"job_roles {src!r} → {HO_TENANT!r}")
    if src:  # the '' rows of the other tables are backfilled by ``_BACKFILL``
        for table in TABLES:
            if table != "org_units" and table in present:
                moved[table] = _run(
                    cur, f"UPDATE {table} SET tenant_id = %(ho)s WHERE tenant_id = %(src)s",
                    params, f"{table} {src!r} → {HO_TENANT!r}")
    return moved


def _enforce(cur, table: str) -> None:
    cur.execute(f"ALTER TABLE {table} ALTER COLUMN tenant_id DROP DEFAULT")
    name = constraint_name(table)
    cur.execute("SELECT 1 FROM pg_constraint WHERE conname = %s "
                "AND conrelid = to_regclass(%s)", (name, f"public.{table}"))
    if cur.fetchone() is None:
        cur.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} "
                    "CHECK (tenant_id <> '') NOT VALID")
    cur.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {name}")


def apply_postgres(conn) -> dict[str, int]:
    """Backfill + re-home + enforce. Idempotent; returns per-step row counts."""
    summary: dict[str, int] = {}
    with conn.cursor() as cur:
        present = {t for t in (*TABLES, "job_roles") if _exists(cur, t)}
        # TD-1208 first, so a 'ho' org unit and a '' catalog row land in ONE pass.
        for key, n in _rehome(cur, present, LEGACY_HO_TENANT).items():
            summary[f"ho:{key}"] = n
        for key, n in _rehome(cur, present, "").items():
            summary[f"blank:{key}"] = n
        for table in TABLES:
            if table in _BACKFILL and table in present:
                summary[f"blank:{table}"] = _run(
                    cur, _BACKFILL[table], {"ho": HO_TENANT}, f"{table} '' backfilled")
        for table in TABLES:
            if table in present:
                _enforce(cur, table)
    conn.commit()
    return summary


__all__ = ["LEGACY_HO_TENANT", "TABLES", "apply_postgres", "constraint_name"]
