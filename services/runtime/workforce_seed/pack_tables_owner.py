"""Pack tables with an owner tenant (spec pack-table-owner-tenant, GitLab #3213).

A table of an ``ho_shared`` pack may declare ``owner_tenant``: ONE tenant edits it, every
other tenant of the pack holds an exact copy. The runtime is unchanged: each tenant still
binds ``${table.*}`` from its own ``pack_tables`` rows (tenant isolation, AD-2); only the
write paths copy across tenants:

* :func:`copy_to_tenants` — a Portal save at the owner (``pack_tables_admin.save_version``,
  AD-3) and the pack sync (AD-4) write the SAME version + rows into every other tenant;
* :func:`sync_owned_copies` — after the pack installed every tenant, each owned table is
  copied from the owner's newest version. The first time (a copy that predates
  ``owner_tenant``) cells edited only in the copy are brought into the owner through the
  three-way merge (``pack_tables_merge.merge3``: A = the copy's pack rows, B = the owner's
  rows, C = the copy's rows); a cell both edited ⇒ the owner wins, listed as
  ``NOTE_OVERWRITTEN`` (R-5).

Versions are shared (AD-3): when a copy already carries a version ≥ the owner's, the new
version is ``max(all tenants) + 1 patch`` so the primary key ``(tenant_id, name, version)``
never clashes. Rows are locked ``FOR UPDATE`` in ``tenant_id`` order (no deadlock).

AD-7: the app connects as the table owner and isolates by ``WHERE tenant_id`` (``_tenant_rls``),
so writing another tenant's rows is possible; it is the one deliberate cross-tenant write,
only for tables that declare ``owner_tenant``.
"""
from __future__ import annotations

import json
from typing import Any

from . import pack_v2
from .pack_tables import (
    NOTE_NO_BASE, NOTE_OVERWRITTEN, PackTableError, _semver_key, content_hash, merge_note,
    pack_tables, portal_edited, table_problems,
)

SYNC_ACTOR = "pack-sync"
#: ``payload.source`` of the audit rows the owner copy writes — not a Portal edit (``portal_edited``).
OWNER_COPY_SOURCE = "owner_copy"
_COLS = ("tenant_id, name, version, pack_id, description, columns_json, rows_json, "
         "content_hash, edit_roles_json, pack_rows_json, owner_tenant")


def owner_problems(pack: dict) -> list[str]:
    """``owner_tenant`` rule at pack level (AD-6): only on an ``ho_shared`` pack, and the
    tenant must be one of ``deployment.tenants``. A dict without ``pack_id`` (one table
    checked alone, e.g. a Portal save) has no deployment to check against."""
    owned = [t for t in pack_tables(pack) if isinstance(t, dict) and "owner_tenant" in t]
    if not owned:
        return []
    out = [f"table {t.get('name')}: owner_tenant must be a tenant slug"
           for t in owned if not isinstance(t["owner_tenant"], str) or not t["owner_tenant"]]
    if "pack_id" not in pack or out:
        return out
    if not pack_v2.is_shared(pack):
        return [f"table {t.get('name')}: owner_tenant needs deployment.kind ho_shared"
                for t in owned]
    try:
        tenants = pack_v2.deployment_tenants(pack, None)
    except pack_v2.PackShapeError as exc:
        return [str(exc)]
    return [f"table {t.get('name')}: owner_tenant {t['owner_tenant']!r} is not in "
            f"deployment.tenants {tenants}" for t in owned if t["owner_tenant"] not in tenants]


def _loads(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def locked_latest(store, conn, name: str, tenants: list[str]) -> dict[str, dict]:
    """``{tenant: newest active row}`` of ``name`` in ``tenants``, rows locked FOR UPDATE
    in ``tenant_id`` order."""
    rows = store._fetchall(
        conn, f"SELECT {_COLS} FROM pack_tables WHERE name = %s AND tenant_id = ANY(%s) "
              "AND status = 'active' ORDER BY tenant_id, version FOR UPDATE",
        (name, sorted(set(tenants))))
    out: dict[str, dict] = {}
    for r in (dict(x) for x in rows):
        cur = out.get(r["tenant_id"])
        if cur is None or _semver_key(str(r["version"])) > _semver_key(str(cur["version"])):
            out[r["tenant_id"]] = r
    return out


def holders(store, conn, name: str, pack_id: str) -> list[str]:
    """Tenants holding ``name`` of ``pack_id`` (any status)."""
    return [str(r["tenant_id"]) for r in store._fetchall(
        conn, "SELECT DISTINCT tenant_id FROM pack_tables WHERE name = %s AND pack_id = %s "
              "ORDER BY tenant_id", (name, pack_id))]


def next_shared_version(latest: dict[str, dict]) -> str:
    """``max(version of every tenant) + 1 patch`` (AD-3)."""
    major, minor, patch = max(_semver_key(str(r["version"])) for r in latest.values())
    return f"{major}.{minor}.{patch + 1}"


def insert_version(store, conn, tenant_id: str, name: str, version: str, src: dict,
                   rows: list[dict], owner_tenant: str | None) -> dict:
    """Write ``version`` of ``name`` in ``tenant_id`` from ``src`` (columns, description,
    edit roles, pack rows) with ``rows``. Returns the inserted row."""
    other = store._fetchone(
        conn, "SELECT pack_id FROM pack_tables WHERE tenant_id = %s AND name = %s "
              "AND pack_id <> %s LIMIT 1", (tenant_id, name, src["pack_id"]))
    if other is not None:
        raise PackTableError(f"table {name}: already installed in tenant {tenant_id} by pack "
                             f"{other['pack_id']!r} — a name belongs to one pack")
    columns = _loads(src["columns_json"])
    pack_rows = _loads(src.get("pack_rows_json"))
    return dict(store._fetchone(
        conn, "INSERT INTO pack_tables (tenant_id, name, version, pack_id, description, "
              "columns_json, rows_json, content_hash, edit_roles_json, pack_rows_json, "
              "owner_tenant) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
              f"RETURNING {_COLS}, installed_at",
        (tenant_id, name, version, src["pack_id"], src["description"], store._json(columns),
         store._json(rows), content_hash({"columns": columns, "rows": rows}),
         store._json(_loads(src["edit_roles_json"])),
         None if pack_rows is None else store._json(pack_rows), owner_tenant)))


def copy_to_tenants(store, conn, name: str, version: str, src: dict, rows: list[dict],
                    owner_tenant: str, targets: list[str]) -> list[str]:
    """Insert ``version`` (same rows, same pack rows) in every target tenant."""
    for tenant in targets:
        insert_version(store, conn, tenant, name, version, src, rows, owner_tenant)
    return list(targets)


def flag_bound(store, tenant_id: str, name: str, version: str, actor_sub: str) -> list[dict]:
    """Re-publish proposals for workflows of ``tenant_id`` bound to an older version."""
    from ..skills.dependents import propose_upgrades
    from .pack_tables_admin import DEP_KIND, bound_workflows

    with store._conn() as conn:
        bound = bound_workflows(store, conn, tenant_id, name)
    by_pin: dict[str, list[str]] = {}
    for b in bound:
        if b["bound_version"] != version:
            by_pin.setdefault(str(b["bound_version"]), []).append(str(b["workflow_id"]))
    flagged: list[dict] = []
    for pinned, workflows in sorted(by_pin.items()):
        flagged += propose_upgrades(store, tenant_id, dep_kind=DEP_KIND, dep_id=name,
                                    from_version=pinned, to_version=version,
                                    targets=[("workflow", w) for w in sorted(workflows)],
                                    actor_sub=actor_sub)
    return flagged


def _first_merge(store, conn, name: str, table: dict, rows: list[dict], columns: list[dict],
                 tenant: str, cur: dict, notes: list[dict]) -> list[dict]:
    """R-5: bring the cells edited only in a pre-owner copy into the owner's rows. A copy no
    Portal edit ever versioned (``portal_edited``, the one evidence — #3232) has no edit to
    bring: its rows differ from its pack rows only when it holds a stale seed."""
    from .pack_tables_merge import merge3

    if not portal_edited(store, conn, tenant, [name]):
        return rows
    base = _loads(cur.get("pack_rows_json"))
    if base is None:  # no pack rows stored: nothing tells a copy edit from the pack's value
        notes.append({**merge_note(NOTE_NO_BASE, name), "tenant_id": tenant})
        return rows
    result = merge3({"name": name, "columns": columns, "rows": rows,
                     "row_key": table.get("row_key")},
                    base=base, current=_loads(cur["rows_json"]),
                    current_columns=_loads(cur["columns_json"]))
    notes += [{**merge_note(NOTE_OVERWRITTEN, name, o["key"], o["column"]), "tenant_id": tenant}
              for o in result["overwritten"]]
    return result["rows"]


def _sync_one(store, conn, table: dict, targets: list[str], notes: list[dict]) -> list[tuple]:
    name, owner = str(table["name"]), str(table["owner_tenant"])
    latest = locked_latest(store, conn, name, [owner, *targets])
    src = latest.get(owner)
    if src is None:
        raise PackTableError(f"table {name}: owner tenant {owner!r} has no installed version "
                             f"— install the pack for {owner} first")
    columns, rows = _loads(src["columns_json"]), _loads(src["rows_json"])
    for tenant in targets:
        cur = latest.get(tenant)
        if cur is not None and not cur.get("owner_tenant"):
            rows = _first_merge(store, conn, name, table, rows, columns, tenant, cur, notes)
    problems = table_problems({"tables": [{"name": name, "version": str(src["version"]),
                                           "columns": columns, "rows": rows}]})
    if problems:
        raise PackTableError(f"table {name}: the copy merge is invalid — " + "; ".join(problems))
    digest = content_hash({"columns": columns, "rows": rows})
    # a version installed before owner_tenant existed: re-written so the owner is stamped
    owner_write = digest != src["content_hash"] or not src.get("owner_tenant")
    src_key = _semver_key(str(src["version"]))
    pending = [t for t in targets if not (
        t in latest and str(latest[t]["version"]) == str(src["version"])
        and latest[t]["content_hash"] == digest and latest[t].get("owner_tenant") == owner)]
    if not owner_write and not pending:
        return []
    ahead = any(_semver_key(str(latest[t]["version"])) >= src_key
                for t in pending if t in latest)
    version = str(src["version"])
    written: list[tuple] = []
    if owner_write or ahead:
        version = next_shared_version(latest)
        insert_version(store, conn, owner, name, version, src, rows, owner)
        written.append((owner, name, version))
        pending = list(targets)
    copy_to_tenants(store, conn, name, version, src, rows, owner, pending)
    return written + [(t, name, version) for t in pending]


def sync_owned_copies(store, document: dict, tenant_id: str | None = None) -> list[dict]:
    """Copy every owned table of ``document`` from its owner to the other tenants (AD-4).
    ``tenant_id`` (a single-tenant run): only that tenant receives copies; the owner's rows
    are read from the database, a missing owner raises. Returns the merge notes, each with
    the ``tenant_id`` whose copy edit it concerns."""
    owned = [t for t in pack_tables(document) if t.get("owner_tenant")]
    if not owned:
        return []
    tenants = pack_v2.deployment_tenants(document, None)
    notes: list[dict] = []
    written: list[tuple] = []
    with store._conn() as conn:
        for table in owned:
            owner = str(table["owner_tenant"])
            targets = [t for t in tenants if t != owner]
            if tenant_id is not None and tenant_id != owner:
                targets = [tenant_id]
            written += _sync_one(store, conn, table, targets, notes)
        conn.commit()
    for tenant, name, version in written:
        store.audit(event_type="pack_table.version_created", actor=SYNC_ACTOR,
                    tenant_id=tenant, payload={"name": name, "to_version": version,
                                               "pack_id": document.get("pack_id"),
                                               "source": OWNER_COPY_SOURCE})
        flag_bound(store, tenant, name, version, SYNC_ACTOR)
    return notes


__all__ = ["OWNER_COPY_SOURCE", "copy_to_tenants", "flag_bound", "holders", "insert_version",
           "locked_latest", "next_shared_version", "owner_problems", "sync_owned_copies"]
