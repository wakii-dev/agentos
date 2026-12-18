"""Pack-sync table gate (spec pack-sync-skip-older R-11, GitLab #3232).

Every pack-sync pass compares, for each worker pack and each tenant of its deployment, the
newest table version in the database with the pack's table. Same version but other rows
(``content_hash`` of columns + rows) means the database serves something the pack does not
ship — a pack-sync install of the same version is a no-op (versions are immutable), so
nothing else would ever notice. The verdict is decided by ONE evidence
(``pack_tables.portal_edited``):

* no Portal edit ever versioned the table ⇒ the rows are a stale seed, **certainly** wrong:
  the pack is ``failed`` with the table, tenant and both hashes in ``detail`` (it never
  blocks a deploy or a run — the pack sync is a background pass);
* a Portal edit did ⇒ the difference may be the edit the three-way merge kept: the pack
  stays ``synced``; a WARNING and a metric name the table.

Never silent, never a block on a doubt. Pure reads; no use case or table is known here.
"""
from __future__ import annotations

import logging

from . import pack_v2
from .pack_tables import _loads, _semver_key, content_hash, pack_tables, portal_edited

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_sync")
#: Hash characters shown in ``detail`` / logs.
_SHOWN = 8


def _newest(rows: list[dict]) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (str(r["tenant_id"]), str(r["name"]))
        cur = out.get(key)
        if cur is None or _semver_key(str(r["version"])) > _semver_key(str(cur["version"])):
            out[key] = r
    return out


def _drifted(store, conn, pack_id: str, tenants: list[str], tables: list[dict]) -> list[dict]:
    """``[{table, tenant_id, version, db_hash, seed_hash}]`` — tables whose newest version is
    the pack's but whose rows are not (the stored hash is re-computed from the rows)."""
    seeds = {str(t["name"]): t for t in tables}
    newest = _newest([dict(r) for r in store._fetchall(
        conn, "SELECT tenant_id, name, version FROM pack_tables WHERE pack_id = %s "
              "AND tenant_id = ANY(%s) AND name = ANY(%s)",
        (pack_id, sorted(tenants), sorted(seeds)))])
    out: list[dict] = []
    for (tenant, name), row in sorted(newest.items()):
        seed = seeds[name]
        if str(row["version"]) != str(seed["version"]):
            continue  # a newer (Portal) or older version: not the pack's version to compare
        held = store._fetchone(
            conn, "SELECT columns_json, rows_json FROM pack_tables WHERE tenant_id = %s "
                  "AND name = %s AND version = %s", (tenant, name, str(seed["version"])))
        db_hash = content_hash({"columns": _loads(held["columns_json"]),
                                "rows": _loads(held["rows_json"])})
        seed_hash = content_hash(seed)
        if db_hash != seed_hash:
            out.append({"table": name, "tenant_id": tenant, "version": str(seed["version"]),
                        "db_hash": db_hash, "seed_hash": seed_hash})
    return out


def _wording(items: list[dict]) -> str:
    return "; ".join(f"bảng {i['table']} ({i['tenant_id']}) {i['version']}: hash DB "
                     f"{i['db_hash'][:_SHOWN]} / seed {i['seed_hash'][:_SHOWN]}" for i in items)


def check(store, pack_id: str, document: dict | None) -> str | None:
    """The gate of one pack (see the module docstring): the ``detail`` of a pack with a
    certainly stale table, else ``None``. Logs + counts every drifted table, either verdict.
    A pack with no tables, or not a worker pack, is clean."""
    from ..factory_metrics import record_pack_sync_table_drift

    if document is None or pack_v2.pack_kind(document) != pack_v2.KIND_WORKER:
        return None
    tables = [t for t in pack_tables(document) if isinstance(t, dict)]
    if not tables:
        return None
    tenants = pack_v2.deployment_tenants(document, None)
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        drifted = _drifted(store, conn, pack_id, tenants, tables)
        edited = {t: portal_edited(store, conn, t, [i["table"] for i in drifted])
                  for t in {i["tenant_id"] for i in drifted}}
    stale = [i for i in drifted if i["table"] not in edited[i["tenant_id"]]]
    doubt = [i for i in drifted if i["table"] in edited[i["tenant_id"]]]
    for verdict, items, why in (
            ("stale", stale, "no Portal edit ever versioned it: a stale seed"),
            ("portal", doubt, "a Portal edit may explain it")):
        for i in items:
            logger.warning("pack sync %s: table %s (tenant %s) at the pack's version %s holds "
                           "other rows than the pack (DB %s / pack %s) — %s", pack_id,
                           i["table"], i["tenant_id"], i["version"], i["db_hash"][:_SHOWN],
                           i["seed_hash"][:_SHOWN], why)
            record_pack_sync_table_drift(pack=pack_id, verdict=verdict)
    return (f"{_wording(stale)} — bump version bảng (cùng version, khác nội dung seed, chưa có "
            "sửa Portal)") if stale else None
