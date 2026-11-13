"""Admin API shapes of the MCP tool catalog (split from ``mcp_catalog_sync`` for size).

Harness component: **Tool** (read side of the ONE catalog). ``mcp_catalog_sync``
re-exports both names, so callers keep importing them from there.
"""
from __future__ import annotations

from typing import Any

from .mcp_schema_ddl import TABLE_SERVER_TOOLS, TABLE_SERVERS


def tool_view(row: dict[str, Any]) -> dict[str, Any]:
    """The admin API shape of one source row (ISO timestamps, catalog name)."""
    def iso(v: Any) -> str | None:
        return v.isoformat() if hasattr(v, "isoformat") else v

    return {
        "name": _sync.catalog_name(row["server_key"], row["tool_name"]),
        "server_key": row["server_key"], "tool_name": row["tool_name"],
        "description": row.get("description") or "", "effects": row["effects"],
        "delegation_level": row["delegation_level"], "enabled": bool(row["enabled"]),
        "source": row.get("source") or "seed", "label_source": row.get("label_source") or "seed",
        "upstream_effects": row.get("upstream_effects"),
        "annotations": row.get("annotations"),
        "override": None if not (row.get("override_effects") or row.get(
            "override_delegation_level")) else {
            "effects": row.get("override_effects"),
            "delegation_level": row.get("override_delegation_level"),
            "reason": row.get("override_reason"), "by": row.get("override_by"),
            "at": iso(row.get("override_at"))},
        "last_seen_at": iso(row.get("last_seen_at")),
    }


def list_servers(conn, *, tenant_id: str) -> list[dict[str, Any]]:
    """Servers of a tenant with their tools (admin list view)."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {TABLE_SERVERS} WHERE tenant_id = %s ORDER BY server_key",
                    (tenant_id,))
        servers = cur.fetchall()
        cur.execute(f"SELECT * FROM {TABLE_SERVER_TOOLS} WHERE tenant_id = %s "
                    "ORDER BY server_key, tool_name", (tenant_id,))
        tools = cur.fetchall()
    by_server: dict[str, list[dict[str, Any]]] = {}
    for t in tools:
        by_server.setdefault(t["server_key"], []).append(tool_view(t))
    return [{
        "server_key": s["server_key"], "display_name": s.get("display_name") or s["server_key"],
        "enabled": bool(s["enabled"]), "source": s.get("source") or "seed",
        "base_url": s["base_url"], "timeout_s": int(s["timeout_s"]),
        "token_strategy": s["token_strategy"], "allow_tools": s.get("allow_tools"),
        "credential_headers": sorted((s.get("credential_headers") or {}).keys()),
        "transport": s.get("transport"),
        "tools": by_server.get(s["server_key"], []),
    } for s in servers]


# ``mcp_catalog_sync`` imports this module back (re-export); module access keeps it safe.
from . import mcp_catalog_sync as _sync  # noqa: E402 - after the defs (import cycle)

__all__ = ["list_servers", "tool_view"]
