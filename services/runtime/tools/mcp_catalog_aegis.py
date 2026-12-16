"""Catalog refresh of ``transport='aegis'`` servers (spec mcp-aegis-inside R-4).

Each aegis server is its own MCP endpoint (``base_url`` = ``/mcp/<server>``), so its
``tools/list`` carries UNPREFIXED names that belong to that server key. Rows go through
:func:`mcp_catalog_sync.apply_refresh` (scoped to the server) — the one write path.
Kept out of ``mcp_catalog_sync`` only for its size budget.
"""
import logging
from typing import Any

from .mcp_catalog_sync import RefreshReport, apply_refresh
from .mcp_schema_ddl import TABLE_SERVERS

logger = logging.getLogger("agentos.runtime.tools.mcp_catalog_aegis")


def aegis_servers(conn, *, tenant_id: str) -> list[dict[str, Any]]:
    """The tenant's enabled ``transport='aegis'`` servers (``server_key``, ``base_url``) of
    the INTERNAL zone only: the internal refresh dials each with the internal admin bearer,
    which must never reach an external-zone URL (spec mcp-external-gateway R-8; the schema
    also refuses ``zone='external'`` with a transport — ``chk_mcp_servers_zone_transport``)."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT server_key, base_url FROM {TABLE_SERVERS} WHERE tenant_id = %s "
            "AND enabled AND transport = 'aegis' AND zone = 'internal' "
            "ORDER BY server_key", (tenant_id,))
        return [{"server_key": r["server_key"], "base_url": r["base_url"]}
                for r in cur.fetchall()]


async def refresh_aegis_servers(
    conn, servers: list[dict[str, Any]], *, tenant_id: str, token: str, actor: str,
) -> RefreshReport:
    """Refresh each server in ``servers``. A server whose ``tools/list`` fails is
    reported in ``per_server_errors`` and the others still refresh. Each is dialled where
    the hub dials it at call time (``aegis_endpoint``, R-14): the deployment's aegis base
    wins over the row, which pack sync rewrites only when the pack itself changes."""
    from services.runtime.ai.guard import guard_plane_catalog

    from . import mcp_wire
    from .mcp_aegis_result import aegis_endpoint
    from .mcp_client_hub import MCP_TIMEOUT_DEFAULT_S, McpCallError

    report = RefreshReport(tenant_id=tenant_id)
    for server in servers:
        server_key = server["server_key"]
        base_url = aegis_endpoint(server_key, server["base_url"])
        try:
            tools = await mcp_wire.list_tools(base_url, token=token,
                                              timeout_s=MCP_TIMEOUT_DEFAULT_S)
        except McpCallError as exc:
            # Only the hub's bounded error vocabulary is reported; anything else is a
            # bug and propagates (rules §6.6) instead of being folded into the report.
            logger.warning("mcp aegis refresh failed server=%s reason=%s",
                           server_key, exc.reason)
            report.per_server_errors.append(
                {"server_key": server_key, "reason": exc.reason, "error": str(exc)})
            continue
        report.merge(await guard_plane_catalog.off_loop(lambda: apply_refresh(
            conn, tenant_id=tenant_id, tools=tools, endpoint=base_url, actor=actor,
            server_key=server_key)))
    return report
