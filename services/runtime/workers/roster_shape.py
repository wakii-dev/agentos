"""Roster → ``Worker`` contract projection + its facet queries (T-2).

Split out of ``roster_store`` purely to keep both files inside the 500-LOC
code-health budget (§6.2), mirroring how ``migrations/_core_ddl_*`` splits one
owner across files: ``roster_store`` remains the ONE owner of roster SQL writes
and the visibility predicate; this module owns the read-side SHAPE — the facets a
``Worker`` carries (owned workflows, rolling usage, open issues, org-unit path)
and the exact field list of the OpenAPI schema.

``Worker.additionalProperties`` is ``false`` in
``contracts/openapi/agentos-core.yaml``, so :func:`to_contract` is an explicit
field list: the carried v2 columns (``owner_role`` / ``version`` /
``risk_level`` / ``config_json`` / ``description`` / ``retry_policy``) are never
emitted, and neither is ``tenant_id`` (an internal isolation key, not a client
field).

Every facet is ONE query for the whole page (no N+1).
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

#: Rolling usage window — ``UsageStats`` is documented as "rolling 30-day usage".
USAGE_WINDOW_DAYS = 30

#: Issue statuses that count as "still open" for ``Worker.open_issues``
#: (``issues.status`` vocab: open/triaged/fixing/fixed/rejected/closed).
_OPEN_ISSUE_STATUSES = ("open", "triaged", "fixing")


def _iso(val: Any) -> Any:
    """Timestamps leave this layer as ISO-8601 strings (``format: date-time``)."""
    return val.isoformat() if hasattr(val, "isoformat") else val


def workflows_of(store: Any, worker_ids: Sequence[str]) -> dict[str, list[dict]]:
    """``{worker_id: [WorkflowRef, …]}`` — the workflows each worker owns."""
    if not worker_ids:
        return {}
    placeholders = ",".join(["%s"] * len(worker_ids))
    with store._conn() as c:  # noqa: SLF001 — canonical store connection helper
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT worker_id, id, name, version, status FROM workflows "
            f"WHERE worker_id IN ({placeholders}) AND status <> 'archived' "
            "ORDER BY worker_id, name",
            tuple(worker_ids))
    out: dict[str, list[dict]] = {}
    for row in rows:
        r = dict(row)
        out.setdefault(str(r["worker_id"]), []).append({
            "id": r["id"], "name": r["name"],
            "version": r.get("version"), "status": r.get("status"),
        })
    return out


def usage_of(store: Any, worker_ids: Sequence[str]) -> dict[str, dict]:
    """``{worker_id: UsageStats}`` — rolling-window runs, ok-rate, last run.

    ``ok_rate`` is ``None`` when the window holds no runs (the contract's "null
    when there were no shifts"), so the FE can tell "never ran" apart from "ran
    and failed everything".
    """
    if not worker_ids:
        return {}
    placeholders = ",".join(["%s"] * len(worker_ids))
    with store._conn() as c:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT worker_id, COUNT(*) AS runs, "
            "       COUNT(*) FILTER (WHERE status = 'succeeded') AS ok, "
            "       MAX(started_at) AS last_run_at "
            f"FROM runs WHERE worker_id IN ({placeholders}) "
            "  AND started_at >= NOW() - MAKE_INTERVAL(days => %s) "
            "GROUP BY worker_id",
            tuple([*worker_ids, USAGE_WINDOW_DAYS]))
    out: dict[str, dict] = {}
    for row in rows:
        r = dict(row)
        runs = int(r["runs"] or 0)
        out[str(r["worker_id"])] = {
            "runs_30d": runs,
            "ok_rate": (int(r["ok"] or 0) / runs) if runs else None,
            "last_run_at": _iso(r.get("last_run_at")),
        }
    return out


def open_issues_of(store: Any, worker_ids: Sequence[str]) -> dict[str, int]:
    """``{worker_id: open-issue count}``.

    ``issues`` has no ``worker_id``; an issue points at a workflow, and a workflow
    points at the worker that owns it (``workflows.worker_id``).
    """
    if not worker_ids:
        return {}
    placeholders = ",".join(["%s"] * len(worker_ids))
    statuses = ",".join(["%s"] * len(_OPEN_ISSUE_STATUSES))
    with store._conn() as c:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT wf.worker_id AS worker_id, COUNT(*) AS n "
            "FROM issues i JOIN workflows wf ON wf.id = i.workflow_id "
            f"WHERE wf.worker_id IN ({placeholders}) AND i.status IN ({statuses}) "
            "GROUP BY wf.worker_id",
            tuple([*worker_ids, *_OPEN_ISSUE_STATUSES]))
    return {str(dict(r)["worker_id"]): int(dict(r)["n"]) for r in rows}


def org_unit_path(store: Any, tenant_id: str, slug: str | None) -> list[str]:
    """Ancestor slugs from the top of the tree down to (and including) ``slug``.

    One recursive CTE → ``OrgUnitRef.path``, the breadcrumb the FE renders.
    Empty when the worker has no unit.
    """
    if not slug:
        return []
    with store._conn() as c:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            c,
            "WITH RECURSIVE up AS ("
            "  SELECT id, parent_id, slug, 0 AS depth FROM org_units "
            "   WHERE tenant_id = %s AND slug = %s "
            "  UNION ALL "
            "  SELECT o.id, o.parent_id, o.slug, up.depth + 1 FROM org_units o "
            "    JOIN up ON up.parent_id = o.id) "
            "SELECT slug FROM up ORDER BY depth DESC",
            (tenant_id, slug))
    return [dict(r)["slug"] for r in rows]


def to_contract(row: dict[str, Any], *, workflows: list[dict] | None = None,
                usage: dict | None = None, open_issues: int = 0,
                path: list[str] | None = None) -> dict[str, Any]:
    """Project one roster row into the ``Worker`` schema — EXACT field list."""
    job_role = ({"id": row["job_role_id"], "name": row.get("job_role_name") or ""}
                if row.get("job_role_id") else None)
    org_unit = None
    if row.get("org_unit_id"):
        org_unit = {
            "id": row["org_unit_id"],
            "slug": row.get("org_unit_slug") or "",
            "name": row.get("org_unit_name") or "",
            "path": list(path or []),
        }
    return {
        "worker_id": row["worker_id"],
        "display_name": row.get("display_name") or "",
        "job_role": job_role,
        "org_unit": org_unit,
        "owner_sub": row.get("owner_sub"),
        "manager_sub": row.get("manager_sub"),
        "visibility": row.get("visibility") or "personal",
        "workplace": row.get("workplace") or "cluster",
        "delegation_level": int(row.get("delegation_level") or 0),
        "status": row.get("status") or "active",
        "workflows": list(workflows or []),
        "usage": usage,
        "open_issues": int(open_issues or 0),
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }


def hydrate(store: Any, rows: Iterable[dict[str, Any]], *,
            with_path: bool = False) -> list[dict[str, Any]]:
    """Project a page of rows + their facets (3 queries for the whole page)."""
    rows = list(rows)
    ids = [str(r["worker_id"]) for r in rows]
    flows = workflows_of(store, ids)
    usage = usage_of(store, ids)
    issues = open_issues_of(store, ids)
    out: list[dict[str, Any]] = []
    for r in rows:
        wid = str(r["worker_id"])
        path = (org_unit_path(store, str(r.get("tenant_id") or ""),
                              r.get("org_unit_slug")) if with_path else None)
        out.append(to_contract(r, workflows=flows.get(wid, []), usage=usage.get(wid),
                               open_issues=issues.get(wid, 0), path=path))
    return out


__all__ = [
    "USAGE_WINDOW_DAYS", "hydrate", "open_issues_of", "org_unit_path",
    "to_contract", "usage_of", "workflows_of",
]
