"""Repair ``workers.display_name`` values the persona naming rule refuses (v3 CI 2026-10-22).

Why this exists
---------------
Until ``roster_store`` adopted the shared rule (``workers.persona_name``), ``POST`` /
``PATCH /workers`` stored any non-empty name, and the registry reader then SKIPPED those
rows at every boot ("worker registry: SKIPPING invalid DB row … does not match the
persona naming rule") — the worker existed in pickers and on workflows but never in the
runtime registry. This pass maps every such stored name onto the rule with the SAME
deterministic normaliser the v2→v3 ETL uses (``normalise_persona_name``), so the reader
and the repaired rows agree by construction.

* Never deletes. Rows with ``display_name = ''`` (sentinels, exempt from the unique
  index and allowed by the reader) and rows that already pass are not touched.
* Soft history: the original name is kept in the row,
  ``config_json -> 'persona_name_repair' = {"from", "to", "at"}``.
* Persona names are unique per tenant (``uq_workers_tenant_display_name_ci``): a
  normalised name that another worker of the SAME tenant already holds gets the worker
  id glued onto its last word (still valid, still unique).
* A name that cannot be normalised (e.g. it maps onto a banned name) falls back to the
  worker id's words ("An Wk850e9f…"); if even that fails the migration raises — never a
  silently skipped row.
* Idempotent: a repaired row passes the rule, so a second pass selects nothing.
"""
from __future__ import annotations

import logging

from services.runtime.workers.persona_name import (
    PersonaNameError,
    disambiguate_persona_name,
    is_valid_persona_name,
    normalise_persona_name,
)

logger = logging.getLogger("agentos.runtime.migrations.worker_persona_name_repair")

_SELECT = ("SELECT worker_id, display_name FROM workers WHERE display_name <> '' "
           "ORDER BY worker_id")
#: Same scope as ``uq_workers_tenant_display_name_ci``: the repaired worker's tenant.
_TAKEN = ("SELECT 1 FROM workers o JOIN workers w ON w.worker_id = %(wid)s "
          "AND o.tenant_id = w.tenant_id "
          "WHERE LOWER(o.display_name) = LOWER(%(name)s) AND o.worker_id <> w.worker_id")
_UPDATE = (
    "UPDATE workers SET display_name = %(to)s::text, updated_at = NOW(), config_json = "
    "CASE WHEN jsonb_typeof(config_json) = 'object' THEN config_json ELSE '{}'::jsonb END"
    " || jsonb_build_object('persona_name_repair', jsonb_build_object("
    "'from', %(from)s::text, 'to', %(to)s::text, 'at', NOW())) "
    "WHERE worker_id = %(wid)s AND display_name = %(from)s::text"
)


def repaired_name(name: str, worker_id: str) -> str:
    """The persona name a stored ``name`` maps to (before uniqueness is resolved)."""
    try:
        return normalise_persona_name(name, fallback=worker_id)
    except PersonaNameError:
        return normalise_persona_name("", fallback=worker_id)


def apply_postgres(conn) -> int:
    """Repair every invalid stored name; returns how many rows changed."""
    changed = 0
    with conn.cursor() as cur:
        cur.execute(_SELECT)
        rows = [(r["worker_id"], r["display_name"]) if isinstance(r, dict) else (r[0], r[1])
                for r in cur.fetchall()]
        for worker_id, name in rows:
            if is_valid_persona_name(name):
                continue
            target = repaired_name(name, worker_id)
            cur.execute(_TAKEN, {"name": target, "wid": worker_id})
            if cur.fetchone():
                target = disambiguate_persona_name(target, "W" + worker_id)
                cur.execute(_TAKEN, {"name": target, "wid": worker_id})
                if cur.fetchone():
                    raise RuntimeError(
                        f"worker {worker_id!r}: repaired persona name {target!r} is taken; "
                        "rename it by hand (the registry would skip this row)")
            cur.execute(_UPDATE, {"to": target, "from": name, "wid": worker_id})
            changed += cur.rowcount
            logger.warning("worker %s: display_name %r → %r (persona naming rule)",
                           worker_id, name, target)
    return changed


__all__ = ["apply_postgres", "repaired_name"]
