"""Tool declarations of a pack's MCP servers — from the platform contract, never the pack.

Factory R-4 / mcp-enabler R-2, R-12: a v2 pack names a server by ``server_key`` and the
tools it may use (``allow_tools``). The tool's input/output schema, effects and level come
from the PLATFORM, so a pack can neither weaken a schema nor relabel a write as a read:

1. **Runtime authority — the tenant's catalog** ``mcp_server_tools`` (filled by the gateway
   refresh ``mcp_catalog_sync.refresh_catalog`` from the live server's ``tools/list``, or by
   an earlier seed). When the tenant has the row, it is used as is and never overwritten.
2. **Contract source — the server's catalog file** ``tools/mcp_mock/fixtures/<server>.json``
   (the mcp-enabler contract fixture; a real type-2 server copies it as its
   ``catalog.json``). Used offline (pack load, ``scripts/pack_lint.py``) and when the
   tenant's catalog has no row yet (dev/test, first install); the loader then seeds the
   row from it, exactly as v1 packs seeded their inline declarations.

An allowed tool known to neither source fails loud, naming the server and the tool.
``allow_tools`` absent ⇒ every tool of the contract. v1 packs (no ``schema: 2``) keep
their inline ``tools`` unchanged (backward compatible). Knows no use case (rules §3.2).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from .pack_v2 import SCHEMA_V2

#: ``tools/mcp_mock/fixtures`` at the repo root (services/runtime/workforce_seed → repo).
CONTRACT_DIR = Path(__file__).resolve().parents[3] / "tools" / "mcp_mock" / "fixtures"

#: Where a resolved declaration came from (``catalog`` rows are never rewritten).
SOURCE_PACK, SOURCE_CATALOG, SOURCE_CONTRACT = "pack", "catalog", "contract"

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
        row = catalog(key, name) if catalog is not None else None
        if row is not None:
            out[name] = {**row, "name": name, "_source": SOURCE_CATALOG}
        elif name in contract:
            out[name] = _from_contract(contract[name])
        else:
            raise PackToolsError(
                f"server {key!r} tool {name!r} is unknown to the platform contract "
                f"(no mcp_server_tools row, no {key}.json contract)")
    return out


def _download_tools(names: list[str], contract: dict[str, dict], key: str,
                    catalog: CatalogLookup | None) -> list[str]:
    """AD-S5-2: an allowed tool whose output declares a file ref brings the download tool
    its contract names (``x-agentos-download-tool``) — the hub fetches the file with it."""
    from ..tools.mcp_file_ingest import declared_download_tools

    extra: list[str] = []
    for name in names:
        row = catalog(key, name) if catalog is not None else None
        schema = (row or contract.get(name) or {}).get("output_schema")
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
    """The tenant's ``mcp_server_tools`` rows, as declarations. A DISABLED row is still
    returned: it is the admin's decision, and re-seeding it from the contract would
    re-enable the tool (the call-time policy refuses a disabled tool)."""
    def lookup(server_key: str, tool: str) -> dict[str, Any] | None:
        row = store._fetchone(
            conn, "SELECT description, input_schema, output_schema, effects, "
                  "delegation_level, idempotency, annotations FROM mcp_server_tools "
                  "WHERE tenant_id = ? AND server_key = ? AND tool_name = ?",
            (tenant_id, server_key, tool))
        return dict(row) if row is not None else None
    return lookup


__all__ = ["CONTRACT_DIR", "contract_zone", "PackToolsError", "SOURCE_CATALOG",
           "SOURCE_CONTRACT", "SOURCE_PACK", "catalog_lookup", "contract_tools",
           "human_only_servers", "tool_index"]
