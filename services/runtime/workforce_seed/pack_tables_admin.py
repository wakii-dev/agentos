"""Portal administration of pack tables (factory S1e TD-1976) — view + versioned edit.

A pack table (``pack_tables``, S1c-data) is masterdata a worker pack SEEDS ("PL →
assignee role", "use case → workflow", "conclusion → PL code + labels"). The pack is
only the seed: an administrator edits the rows here, and an edit is never in place —
it is a NEW version (patch bump) of the same table, owned by the same pack, validated
by the ONE table rule (``pack_tables.table_problems``: types, size, no person-like
cell), audited (``pack_table.version_created``).

Published workflow versions are immutable and carry the rows they were installed with
(``config.tables`` provenance), so an edit does not change a running workflow: every
workflow whose CURRENT version binds an older version of the table is FLAGGED for
re-publish through the one "a dependency moved on" path
(``skills.dependents.propose_upgrades``, ``dep_kind='pack_table'``). Re-installing an
unchanged workflow version keeps its bound version (``pack_tables.pinned_versions``);
a new workflow version binds the newest one.

Optimistic concurrency: a save names the version it was edited from (``base_version``);
if a newer one exists the save is refused (:class:`PackTableConflict`), nothing written.
"""
from __future__ import annotations

import json
from typing import Any

from .pack_tables import PackTableError, _semver_key, content_hash, table_problems

AUDIT_EVENT = "pack_table.version_created"
DEP_KIND = "pack_table"

_BOUND_SQL = """
SELECT DISTINCT w.id AS workflow_id, w.name AS workflow_name, w.status AS workflow_status,
       t->>'version' AS bound_version
  FROM workflows w
  JOIN workflow_versions wv ON wv.id = w.current_version_id
  CROSS JOIN LATERAL jsonb_array_elements(
      CASE WHEN jsonb_typeof(wv.definition_json->'steps') = 'array'
           THEN wv.definition_json->'steps' ELSE '[]'::jsonb END) AS s
  CROSS JOIN LATERAL jsonb_array_elements(
      CASE WHEN jsonb_typeof(s->'config'->'tables') = 'array'
           THEN s->'config'->'tables' ELSE '[]'::jsonb END) AS t
 WHERE w.tenant_id = %s AND w.status <> 'archived' AND t->>'name' = %s
 ORDER BY w.id
"""


class PackTableNotFound(LookupError):
    """No active table of that name in the tenant."""


class PackTableAccessDenied(PermissionError):
    """The principal has no edit role on the current table."""


class PackTableConflict(RuntimeError):
    """The edit is based on a version that is no longer the newest (or changes nothing)."""

class PackTableNotOwner(PermissionError):
    """The table is managed by another tenant (#3213 R-3): edit it there."""

    def __init__(self, name: str, owner_tenant: str):
        super().__init__(f"table {name!r} is managed by tenant {owner_tenant!r}")
        self.name, self.owner_tenant = name, owner_tenant

def _owned_elsewhere(table: dict, tenant_id: str) -> bool:
    owner = table.get("owner_tenant")
    return bool(owner) and owner != tenant_id


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _versions(store, conn, tenant_id: str, name: str) -> list[dict]:
    rows = store._fetchall(
        conn, "SELECT name, version, pack_id, description, columns_json, rows_json, "
              "content_hash, installed_at, edit_roles_json, pack_rows_json, owner_tenant "
              "FROM pack_tables WHERE tenant_id = %s "
              "AND name = %s AND status = 'active'", (tenant_id, name))
    return sorted((dict(r) for r in rows), key=lambda r: _semver_key(str(r["version"])))


def _stamp(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def bound_workflows(store, conn, tenant_id: str, name: str) -> list[dict]:
    """Workflows whose CURRENT version binds ``name`` (any version), with that version."""
    return [dict(r) for r in store._fetchall(conn, _BOUND_SQL, (tenant_id, name))]


def _can_edit(table: dict, roles: frozenset[str] | None) -> bool:
    return roles is None or not roles.isdisjoint(_json(table["edit_roles_json"]))


def _latest_table_versions(store, tenant_id: str, *, count_rows: bool) -> dict[str, dict]:
    with store._conn() as conn:
        rows = store._fetchall(
            conn, "SELECT name, version, pack_id, description, edit_roles_json, owner_tenant, "
                  "CASE WHEN %s THEN jsonb_array_length(rows_json) END AS row_count "
                  "FROM pack_tables WHERE tenant_id = %s AND status = 'active'",
            (count_rows, tenant_id))
    newest: dict[str, dict] = {}
    for r in (dict(x) for x in rows):
        cur = newest.get(r["name"])
        if cur is None or _semver_key(str(r["version"])) > _semver_key(str(cur["version"])):
            newest[r["name"]] = r
    return newest


def has_editable_tables(store, tenant_id: str, roles: frozenset[str]) -> bool:
    return any(_can_edit(table, roles) and not _owned_elsewhere(table, tenant_id)
               for table in _latest_table_versions(store, tenant_id, count_rows=False).values())


def list_tables(store, tenant_id: str, *, roles: frozenset[str] | None = None) -> list[dict]:
    """List the newest active versions visible to the caller (None means platform access)."""
    newest = _latest_table_versions(store, tenant_id, count_rows=True)
    return [{"name": n, "version": str(r["version"]), "pack_id": r["pack_id"],
             "description": r["description"], "row_count": r["row_count"]}
            for n, r in sorted(newest.items())
            if _can_edit(r, roles) and not _owned_elsewhere(r, tenant_id)]


def _check_access(versions: list[dict], roles: frozenset[str] | None, name: str,
                  tenant_id: str) -> None:
    if roles is not None and (not versions or not _can_edit(versions[-1], roles)):
        raise PackTableAccessDenied
    if not versions:
        raise PackTableNotFound(f"no active reference table named {name!r}")
    if _owned_elsewhere(versions[-1], tenant_id):  # #3213 R-3: platform admin included
        raise PackTableNotOwner(name, str(versions[-1]["owner_tenant"]))


def table_view(store, tenant_id: str, name: str, *, roles: frozenset[str] | None = None) -> dict:
    """The newest version (columns + rows), its history and the workflows bound to it."""
    with store._conn() as conn:
        versions = _versions(store, conn, tenant_id, name)
        _check_access(versions, roles, name, tenant_id)
        bound = bound_workflows(store, conn, tenant_id, name)
    return _view(tenant_id, name, versions, bound)


def _view(tenant_id: str, name: str, versions: list[dict], bound: list[dict]) -> dict:
    top = versions[-1]
    return {"tenant_id": tenant_id, "name": name, "version": str(top["version"]),
            "pack_id": top["pack_id"], "description": top["description"],
            "columns": _json(top["columns_json"]), "rows": _json(top["rows_json"]),
            "content_hash": top["content_hash"],
            "versions": [{"version": str(v["version"]), "content_hash": v["content_hash"],
                          "installed_at": _stamp(v["installed_at"])}
                         for v in reversed(versions)],
            "bound_workflows": [{**b, "stale": b["bound_version"] != str(top["version"])}
                                for b in bound]}


def _next_version(version: str) -> str:
    major, minor, patch = _semver_key(version)
    return f"{major}.{minor}.{patch + 1}"


def save_version(store, tenant_id: str, name: str, *, base_version: str, rows: Any,
                 actor_sub: str, roles: frozenset[str] | None = None) -> dict:
    """Create the next version of ``name`` with ``rows`` (same columns). Returns the new
    view + ``flagged`` (the re-publish proposals). Fail loud, nothing written, on: an
    unknown table, a stale ``base_version``, no change, rows the table rule refuses
    (:class:`~.pack_tables.PackTableError`, message names every problem), or a table
    another tenant owns (:class:`PackTableNotOwner`).

    A table with ``owner_tenant`` (#3213 AD-3, saved at its owner): the newest row of every
    tenant holding it is locked ``FOR UPDATE`` (``tenant_id`` order), the new version is
    ``max(all tenants) + 1 patch`` and the same rows are written to every holder in this
    transaction; audit + re-publish proposals per tenant."""
    from . import pack_tables_owner as owned

    with store._conn() as conn:
        versions = _versions(store, conn, tenant_id, name)
        _check_access(versions, roles, name, tenant_id)
        top = versions[-1]
        owner_tenant = top.get("owner_tenant")
        targets: list[str] = []
        new_version = _next_version(str(top["version"]))
        if owner_tenant:
            targets = [t for t in owned.holders(store, conn, name, str(top["pack_id"]))
                       if t != tenant_id]
            latest = owned.locked_latest(store, conn, name, [tenant_id, *targets])
            top = latest[tenant_id]
            new_version = owned.next_shared_version(latest)
        if str(base_version) != str(top["version"]):
            raise PackTableConflict(f"table {name!r} is at {top['version']}, the edit was "
                                    f"made on {base_version} — reload and edit again")
        candidate = {"name": name, "version": new_version,
                     "description": top["description"],
                     "columns": _json(top["columns_json"]), "rows": rows}
        problems = table_problems({"tables": [candidate]})
        if problems:
            raise PackTableError("; ".join(problems))
        digest = content_hash(candidate)
        if digest == top["content_hash"]:
            raise PackTableConflict(f"table {name!r}: the rows are unchanged — nothing saved")
        # #3191 AD-10: the pack rows of the edited version stay A of the next merge
        inserted = owned.insert_version(store, conn, tenant_id, name, new_version, top, rows,
                                        owner_tenant)
        owned.copy_to_tenants(store, conn, name, new_version, top, rows, str(owner_tenant),
                              targets)
        conn.commit()
        bound = bound_workflows(store, conn, tenant_id, name)
        view = _view(tenant_id, name, [*versions, inserted], bound)
    flagged: list[dict] = []
    for tenant in [tenant_id, *targets]:
        store.audit(event_type=AUDIT_EVENT, actor=actor_sub, tenant_id=tenant,
                    payload={"name": name, "pack_id": top["pack_id"],
                             "from_version": str(top["version"]), "to_version": new_version,
                             "content_hash": digest, "row_count": len(rows),
                             **({"owner_tenant": owner_tenant} if owner_tenant else {})})
        flagged += owned.flag_bound(store, tenant, name, new_version, actor_sub)
    return {**view, "flagged": flagged, "copied_to": targets}

__all__ = ["AUDIT_EVENT", "DEP_KIND", "PackTableConflict", "PackTableNotFound",
           "PackTableNotOwner",
           "bound_workflows", "list_tables", "save_version", "table_view"]
