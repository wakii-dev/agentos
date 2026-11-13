"""Tool declarations of a pack's MCP servers — from the platform contract, never the pack.

Factory R-4 / mcp-enabler R-2, R-12: a v2 pack names a server by ``server_key`` and the
tools it may use (``allow_tools``). The tool's input/output schema, effects and level come
from the PLATFORM, so a pack can neither weaken a schema nor relabel a write as a read:

1. **Runtime authority — the tenant's catalog** ``mcp_server_tools`` (filled by the gateway
   refresh ``mcp_catalog_sync.refresh_catalog`` from the live server's ``tools/list``, or by
   an earlier seed). When the tenant has the row, it is used as is — with ONE exception:
   a row SEEDED from the contract (``source = 'seed'``) follows the CURRENT contract for
   the fields the contract owns (:func:`reseeded`, GitLab #1800), so a widened contract
   reaches a tenant that installed earlier. Contract-owned: ``output_schema`` always (a
   refresh never writes an absent ``outputSchema`` over it); ``description`` +
   ``input_schema`` only while no live ``tools/list`` has listed the row
   (``last_seen_at IS NULL``) — once listed, the live server owns them, except the value
   constraints the contract declares (bounds, pattern: T-2c, #1899). ``effects`` /
   ``delegation_level`` only ever RISE (a write never becomes a read, a level never drops)
   and never under an admin override. Never touched: ``enabled``, ``annotations``, the
   override columns, ``label_source``. A gateway-sourced row (``source = 'gateway'``) is
   never rewritten. An identical row is not written (the install runs on every deploy);
   a rewritten one is audited ``pack.catalog.reseed`` after commit (:func:`audit_reseeds`).
2. **Contract source — the server's catalog file** ``tools/mcp_mock/fixtures/<server>.json``
   (the mcp-enabler contract fixture; a real type-2 server copies it as its
   ``catalog.json``). Used offline (pack load, ``scripts/pack_lint.py``), when the
   tenant's catalog has no row yet (dev/test, first install; the loader then seeds the
   row from it, exactly as v1 packs seeded their inline declarations), and for the
   contract-owned fields of a seeded row (rule 1).

An allowed tool known to neither source fails loud, naming the server and the tool.
``allow_tools`` absent ⇒ every tool of the contract. v1 packs (no ``schema: 2``) keep
their inline ``tools`` unchanged (backward compatible). Knows no use case (rules §3.2).
"""
from __future__ import annotations

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from .pack_v2 import SCHEMA_V2

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_tools")

#: ``tools/mcp_mock/fixtures`` at the repo root (services/runtime/workforce_seed → repo).
CONTRACT_DIR = Path(__file__).resolve().parents[3] / "tools" / "mcp_mock" / "fixtures"

#: Where a resolved declaration came from (``catalog`` rows are never rewritten;
#: ``catalog_reseed`` = a contract-seeded row the install rewrites, rule 1).
SOURCE_PACK, SOURCE_CATALOG, SOURCE_CONTRACT = "pack", "catalog", "contract"
SOURCE_RESEED = "catalog_reseed"
#: Row bookkeeping :func:`catalog_lookup` reads to decide a reseed — never a declaration key.
_ROW_META = ("row_source", "listed", "schema_hash", "override_effects",
             "override_delegation_level")
#: The audit event of a reseeded row (payload: server, tool, fields, old/new hash).
RESEED_EVENT = "pack.catalog.reseed"

#: (server_key, tool) → declaration, or None when the tenant's catalog has no such row.
CatalogLookup = Callable[[str, str], "dict[str, Any] | None"]


class PackToolsError(ValueError):
    """A server/tool the pack may not install. Names the server and the tool."""


@lru_cache(maxsize=None)
def _contract_file(server_key: str) -> tuple[tuple[str, str], ...]:
    path = CONTRACT_DIR / f"{Path(server_key).name}.json"
    if not path.is_file():
        return ()
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("server_key") != server_key:
        raise PackToolsError(f"contract {path.name}: server_key {doc.get('server_key')!r} "
                             f"does not match {server_key!r}")
    return tuple((str(t["name"]), json.dumps(t, ensure_ascii=False)) for t in doc["tools"])


@lru_cache(maxsize=None)
def contract_zone(server_key: str) -> str | None:
    """The zone the tool contract declares (``"zone"``, default ``internal``), ``None``
    without a contract file (spec mcp-external-gateway R-8: one zone per server)."""
    path = CONTRACT_DIR / f"{Path(server_key).name}.json"
    if not path.is_file():
        return None
    return str(json.loads(path.read_text(encoding="utf-8")).get("zone") or "internal")


@lru_cache(maxsize=None)
def human_only_servers() -> frozenset[str]:
    """Servers whose contract says ``"human_only": true`` (factory R-11): only a person
    runs their tools; the worker prepares data. THE structured flag — the loader and
    ``scripts/pack_lint.py`` both read it (not a phrase of the catalog text)."""
    out = set()
    for path in sorted(CONTRACT_DIR.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("human_only") is True:
            out.add(str(doc.get("server_key")))
    return frozenset(out)


def contract_tools(server_key: str) -> dict[str, dict]:
    """The contract declarations of ``server_key`` (``{}`` when there is no contract file)."""
    return {name: json.loads(decl) for name, decl in _contract_file(server_key)}


def _from_contract(decl: dict) -> dict:
    """A contract tool in the loader's declaration shape (the ``mcp_server_tools`` columns).
    The contract's ``key`` idempotency has no column value; it maps like the gateway refresh
    does (read ⇒ ``none``, write ⇒ ``run_step``)."""
    from ..tools.mcp_schema_ddl import IDEMPOTENCY_CLASSES

    effects = decl.get("effects") or "write"
    idem = decl.get("idempotency")
    if idem not in IDEMPOTENCY_CLASSES:
        idem = "none" if effects == "read" else "run_step"
    return {"name": decl["name"], "description": decl.get("description") or "",
            "effects": effects, "delegation_level": decl.get("delegation_level") or "L3",
            "idempotency": idem, "input_schema": decl.get("input_schema"),
            "output_schema": decl.get("output_schema"),
            # MCP hints, unchanged: ``destructiveHint: false`` is what lets a declared
            # L2 notify write keep its level (mcp_catalog_levels.derived_level).
            "annotations": decl.get("annotations"), "_source": SOURCE_CONTRACT}


def seed_schema_hash(input_schema: Any, output_schema: Any) -> str:
    """``schema_hash`` of a seeded row (the ONE seed formula, ``writers._seed_tool``)."""
    blob = json.dumps([input_schema, output_schema], sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def reseeded(row: dict, contract_decl: dict | None) -> dict | None:
    """The contract-owned fields a SEEDED catalog ``row`` takes from the CURRENT contract
    declaration (rule 1, #1800), plus ``_reseed`` (fields, old/new hash) — or ``None``
    when the row is kept as is: not seeded, no contract tool, or already identical.

    ``row`` is a :func:`catalog_lookup` row. Pure; the write is ``writers._reseed_tool``."""
    from ..tools.mcp_catalog_levels import _LEVEL_ORDER
    from ..tools.mcp_contract_keys import follow_declared_constraints

    if row.get("row_source") != "seed" or contract_decl is None:
        return None
    fresh = _from_contract(contract_decl)
    owned = ("output_schema",) if row.get("listed") else (
        "description", "input_schema", "output_schema")
    # an empty contract schema never blanks a row (the seed refuses one, _seed_tool)
    new = {k: fresh[k] for k in owned if k == "description" or (
        isinstance(fresh[k], dict) and fresh[k])}
    if row.get("listed") and isinstance(row.get("input_schema"), dict):
        followed = follow_declared_constraints(fresh["input_schema"] or {}, row["input_schema"])
        if followed != row["input_schema"]:
            new["input_schema"] = followed
    effects = row.get("effects") or "write"
    if not row.get("override_effects") and fresh["effects"] == "write":
        effects = "write"  # rises only: a write is never relabeled a read
    level = row.get("delegation_level") or "L3"
    # The contract's level, stored as the seed stores it (``_from_contract``), applies only
    # when its label is the row's; it only ever raises the row's level.
    if not row.get("override_delegation_level") and effects == fresh["effects"]:
        level = max(level, fresh["delegation_level"], key=_LEVEL_ORDER.index)
    new.update(effects=effects, delegation_level=level,
               idempotency="run_step" if effects == "write" else row.get("idempotency"))
    changed = sorted(k for k, v in new.items() if row.get(k) != v)
    if not changed:
        return None
    merged = {**row, **new}
    return {**new, "_reseed": {
        "fields": changed, "old_hash": str(row.get("schema_hash") or ""),
        "new_hash": seed_schema_hash(merged.get("input_schema"),
                                     merged.get("output_schema"))}}


def _declaration(key: str, name: str, contract: dict[str, dict],
                 catalog: CatalogLookup | None) -> dict | None:
    """One allowed tool's declaration (rules 1-2), ``None`` when neither source knows it."""
    row = catalog(key, name) if catalog is not None else None
    if row is None:
        return _from_contract(contract[name]) if name in contract else None
    decl = {k: v for k, v in row.items() if k not in _ROW_META}
    fresh = reseeded(row, contract.get(name))
    if fresh is not None:
        return {**decl, **fresh, "name": name, "_source": SOURCE_RESEED}
    return {**decl, "name": name, "_source": SOURCE_CATALOG}


def _v2_server(server: dict, catalog: CatalogLookup | None) -> dict[str, dict]:
    key = str(server.get("server_key"))
    if "tools" in server:
        raise PackToolsError(
            f"server {key!r} declares tools inline — a v2 pack lists allow_tools only; "
            "the schemas come from the server's contract")
    contract = contract_tools(key)
    allowed = server.get("allow_tools")
    names = [str(t) for t in allowed] if allowed is not None else sorted(contract)
    names += _download_tools(names, contract, key, catalog)
    out: dict[str, dict] = {}
    for name in names:
        decl = _declaration(key, name, contract, catalog)
        if decl is None:
            raise PackToolsError(
                f"server {key!r} tool {name!r} is unknown to the platform contract "
                f"(no mcp_server_tools row, no {key}.json contract)")
        out[name] = decl
    return out


def _download_tools(names: list[str], contract: dict[str, dict], key: str,
                    catalog: CatalogLookup | None) -> list[str]:
    """AD-S5-2: an allowed tool whose output declares a file ref brings the download tool
    its contract names (``x-agentos-download-tool``) — the hub fetches the file with it."""
    from ..tools.mcp_file_ingest import declared_download_tools

    extra: list[str] = []
    for name in names:
        schema = (_declaration(key, name, contract, catalog) or {}).get("output_schema")
        extra += [t for t in sorted(declared_download_tools(schema))
                  if t not in names and t not in extra]
    return extra


def tool_index(pack: dict, catalog: CatalogLookup | None = None) -> dict[tuple[str, str], dict]:
    """``(server_key, tool)`` → declaration for every tool the pack may call."""
    index: dict[tuple[str, str], dict] = {}
    for server in pack.get("mcp_servers") or []:
        key = str(server.get("server_key"))
        if key in human_only_servers():
            raise PackToolsError(
                f"server {key!r} is done by a person (contract human_only) — a pack never "
                "installs it; the step is an approval that hands the prepared data over")
        if pack.get("schema") == SCHEMA_V2:
            tools = _v2_server(server, catalog)
        else:
            tools = {str(t.get("name")): {**t, "_source": SOURCE_PACK}
                     for t in server.get("tools") or []}
        index.update({(key, name): decl for name, decl in tools.items()})
    return index


def catalog_lookup(store, conn, tenant_id: str) -> CatalogLookup:
    """The tenant's ``mcp_server_tools`` rows, as declarations, plus the bookkeeping
    (``_ROW_META``: ``row_source``, ``listed``, hash, overrides) :func:`reseeded` decides
    on. A DISABLED row is still returned: it is the admin's decision, and re-seeding it
    from the contract would re-enable the tool (the call-time policy refuses a disabled
    tool)."""
    def lookup(server_key: str, tool: str) -> dict[str, Any] | None:
        row = store._fetchone(
            conn, "SELECT description, input_schema, output_schema, effects, "
                  "delegation_level, idempotency, annotations, source AS row_source, "
                  "(last_seen_at IS NOT NULL) AS listed, schema_hash, override_effects, "
                  "override_delegation_level FROM mcp_server_tools "
                  "WHERE tenant_id = ? AND server_key = ? AND tool_name = ?",
            (tenant_id, server_key, tool))
        return dict(row) if row is not None else None
    return lookup


def audit_reseeds(store, tenant_id: str, tools: dict[tuple[str, str], dict]) -> int:
    """After the install COMMITTED: one ``pack.catalog.reseed`` audit row + log line per
    seeded row the install rewrote (``store.audit`` writes on its own connection, so a
    rolled-back install must never reach here). Returns the count."""
    count = 0
    for (server_key, tool), decl in sorted(tools.items()):
        meta = decl.get("_reseed")
        if decl.get("_source") != SOURCE_RESEED or not meta:
            continue
        logger.info("catalog row %s.%s (tenant %s) follows the current contract: %s",
                    server_key, tool, tenant_id, meta["fields"])
        store.audit(event_type=RESEED_EVENT, actor="seed", tenant_id=tenant_id,
                    payload={"tenant_id": tenant_id, "server_key": server_key,
                             "tool": tool, **meta})
        count += 1
    return count


__all__ = ["CONTRACT_DIR", "contract_zone", "PackToolsError", "RESEED_EVENT",
           "SOURCE_CATALOG", "SOURCE_CONTRACT", "SOURCE_PACK", "SOURCE_RESEED",
           "audit_reseeds", "catalog_lookup", "contract_tools", "human_only_servers",
           "reseeded", "seed_schema_hash", "tool_index"]
