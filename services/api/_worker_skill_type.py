"""Worker skill type — DERIVED, never a column.

v3 dropped the v2 ``agents.archetype`` column (OQ-22 / ADR-0058 §6 / SDD 2.3; the  naming-ignore: names the dropped v2 column this module replaces
``Worker`` schema in ``contracts/openapi/agentos-core.yaml`` has no such field):
"a worker's skill types come from ``job_roles.default_skill_types``". ``job_roles`` is
seeded by T-1 and the real ``/workers`` surface is T-2, so until then the carried v2
CRUD resolves a worker's skill type from the data that IS persisted — its capability
list — through the ONE canonical derivation
(``services.runtime.workers.registry.skill_type_for_worker``, written for exactly this
case: "legacy bootstrap workers carry capabilities but no skill_type"). No column is
written and no second derivation is introduced.

Lives in its own module (not inline in ``routes_workers.py``) because that router is
at its 400-LOC budget and this is shared read-shaping, not routing.
"""
from __future__ import annotations

from typing import Any


def skill_types_by_worker(store: Any, worker_ids: list[str] | None = None) -> dict[str, str]:
    """``{worker_id: derived skill_type}`` in ONE query (no N+1)."""
    from services.runtime.workers.registry import skill_type_for_worker

    sql = ("SELECT worker_id, capability FROM worker_capabilities "
           "ORDER BY worker_id, priority")
    params: tuple = ()
    if worker_ids:
        placeholders = ",".join(["%s"] * len(worker_ids))
        sql = ("SELECT worker_id, capability FROM worker_capabilities "
               f"WHERE worker_id IN ({placeholders}) ORDER BY worker_id, priority")
        params = tuple(worker_ids)
    caps: dict[str, list[str]] = {}
    with store._conn() as c:  # noqa: SLF001 - read-only catalog query
        for row in store._fetchall(c, sql, params):  # noqa: SLF001
            r = dict(row)
            caps.setdefault(str(r["worker_id"]), []).append(str(r["capability"]))
    return {wid: skill_type_for_worker(cl) for wid, cl in caps.items()}


def with_derived_skill_type(store: Any, rows: list[dict]) -> list[dict]:
    """Stamp the derived ``skill_type`` onto worker dicts (response shape unchanged)."""
    ids = [str(r.get("worker_id")) for r in rows if r.get("worker_id")]
    derived = skill_types_by_worker(store, ids)
    for r in rows:
        r["skill_type"] = derived.get(str(r.get("worker_id")), "")
    return rows
