"""Network zone of the catalog refresh (spec mcp-external-gateway T-9, R-8).

Harness: **Tool** (one catalog, a ``zone`` per server) + **Security** (a vendor SaaS tool
is reached only through the external gateway).

``mcp_catalog_sync.apply_refresh`` writes ONE gateway's ``tools/list`` answer. Each
gateway owns one zone (``mcp_schema_ddl.ZONES``): the internal gateway ``internal``, the
external gateway (``agentos-mcp-external-gateway``) ``external``. Rules here:

* a server row the refresh CREATES carries the refreshing gateway's zone and endpoint, so
  a step ``mcp:<server>.<tool>`` of an external server routes to the external gateway;
* a server already registered in the OTHER zone is never moved by a refresh (zone is
  set by deploy, never by the Portal) — its tools are SKIPPED and reported
  (degrade-to-resolvable: an operator sees ``zone_mismatch`` in the refresh report);
* "disable what the gateway no longer lists" only touches servers of the refreshing
  zone — an external refresh must never disable the internal catalog (or vice versa).
* an external row is created as a ``skill_owner_secret`` server whose
  ``credential_headers`` is the vendor profile's token header (spec mcp-external-gateway
  T-8 IR-5): a vendor tool is always called with the owner's bound vendor connection;
* the hidden ``vendor-oauth`` target (adapter admin tools) is never a server row.
"""
from __future__ import annotations

import json

from .mcp_schema_ddl import TABLE_SERVER_TOOLS, TABLE_SERVERS, ZONES

INTERNAL_ZONE, EXTERNAL_ZONE = ZONES

ZONE_MISMATCH = "zone_mismatch"
#: Gateway target of the adapter's hidden OAuth tools (``vendor_oauth.OAUTH_TARGET``).
HIDDEN_TARGET = "vendor-oauth"
HIDDEN_SKIP = "hidden_target"
#: Token header when a vendor profile names none (adapter default, ``vr_auth``).
DEFAULT_TOKEN_HEADER = "X-Vendor-Token"


def check_zone(zone: str) -> str:
    """``zone`` if it is a known zone, else ``ValueError`` (fail loud, no default guess)."""
    if zone not in ZONES:
        raise ValueError(f"unknown MCP zone {zone!r} (one of {ZONES})")
    return zone


def ensure_server(cur, tenant_id: str, server_key: str, endpoint: str, actor: str,
                  zone: str) -> str | None:
    """Create the server row a refreshed tool hangs off (FK), in ``zone``. An existing row —
    seeded or created earlier — is left as the operator wrote it. Returns ``None`` when
    the row is in ``zone``, else a skip reason (the row belongs to the other gateway)."""
    if server_key == HIDDEN_TARGET:
        return f"{HIDDEN_SKIP}: {server_key!r} holds the adapter's admin tools, not a catalog"
    strategy, headers = "user", {}
    if zone == EXTERNAL_ZONE:
        strategy, headers = "skill_owner_secret", external_credential_headers(cur, server_key)
    cur.execute(
        f"INSERT INTO {TABLE_SERVERS} (id, tenant_id, server_key, display_name, base_url, "
        " token_strategy, delegation_level, source, updated_by, zone, credential_headers) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'L3', 'gateway', %s, %s, %s::jsonb) "
        "ON CONFLICT (tenant_id, server_key) DO NOTHING",
        (f"mcps_{tenant_id}_{server_key}", tenant_id, server_key, server_key, endpoint,
         strategy, actor, zone, json.dumps(headers)))
    cur.execute(f"SELECT zone FROM {TABLE_SERVERS} WHERE tenant_id = %s AND server_key = %s",
                (tenant_id, server_key))
    row = cur.fetchone()
    have = (row["zone"] if isinstance(row, dict) else row[0]) if row else None
    if have == zone:
        return None
    return (f"{ZONE_MISMATCH}: server {server_key!r} is registered in zone {have!r}; "
            f"the {zone} gateway may not serve it")


def token_header(cur, server_key: str) -> str:
    """The vendor profile's ``auth.token_header`` (the adapter's default when unset) — the
    ONE reading of it platform-side: the catalog/seed ``credential_headers`` of an external
    row and the hidden OAuth tools' token header (``vendor_oauth_ops``) both use it."""
    from .vendor_profiles_ddl import TABLE_PROFILES

    cur.execute(f"SELECT profile -> 'auth' ->> 'token_header' AS h FROM {TABLE_PROFILES} "
                "WHERE server_key = %s", (server_key,))
    row = cur.fetchone()
    value = (row["h"] if isinstance(row, dict) else row[0]) if row else None
    return str(value or DEFAULT_TOKEN_HEADER)


def external_credential_headers(cur, server_key: str) -> dict[str, str]:
    """``credential_headers`` of an external-zone server row: ``{<token header>: "secret"}``
    (spec mcp-external-gateway T-8 IR-5) — the catalog refresh and the pack seed write the
    same shape (T-13 B5)."""
    from .mcp_credentials_resolve import HEADER_VALUE_SECRET

    return {token_header(cur, server_key): HEADER_VALUE_SECRET}


def disable_missing(cur, tenant_id: str, keep: list[str], actor: str, zone: str,
                    server_key: str | None = None) -> list:
    """Disable the gateway-sourced tools of ``zone``'s servers that ``keep`` (``server\\x1f
    tool``) no longer lists; returns the ``(server_key, tool_name)`` rows disabled.

    ``server_key`` None = a gateway's prefixed list: the sweep skips ``transport='aegis'``
    servers (the gateway does not list them, spec mcp-aegis-inside R-4); set = that aegis
    server's own list, so the sweep is scoped to it."""
    scope = ("server_key = %s" if server_key is not None else
             f"server_key NOT IN (SELECT s.server_key FROM {TABLE_SERVERS} s "
             " WHERE s.tenant_id = %s AND s.transport = 'aegis')")
    cur.execute(
        f"UPDATE {TABLE_SERVER_TOOLS} SET enabled = FALSE, updated_at = NOW(), "
        " updated_by = %s WHERE tenant_id = %s AND source = 'gateway' AND enabled "
        " AND (server_key || chr(31) || tool_name) <> ALL(%s) "
        f" AND {scope} "
        f" AND server_key IN (SELECT server_key FROM {TABLE_SERVERS} "
        "                     WHERE tenant_id = %s AND zone = %s) "
        "RETURNING server_key, tool_name",
        (actor, tenant_id, keep, server_key if server_key is not None else tenant_id,
         tenant_id, zone))
    return cur.fetchall()


__all__ = ["DEFAULT_TOKEN_HEADER", "EXTERNAL_ZONE", "HIDDEN_TARGET", "INTERNAL_ZONE",
           "ZONE_MISMATCH", "check_zone", "disable_missing", "ensure_server",
           "external_credential_headers", "token_header"]
