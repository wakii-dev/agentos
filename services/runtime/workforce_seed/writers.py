"""Registry writers of a worker pack (FK order): worker → servers → tools → managers.

Split out of ``loader.py`` (§6.2 size budget); the loader owns validation, the
transaction and the workflow writer. Every write is ``ON CONFLICT DO UPDATE``.
"""
from __future__ import annotations

import re
from uuid import uuid4


def _pack_error(message: str) -> Exception:
    from .loader import PackValidationError

    return PackValidationError(message)


def _org_unit_id(store, conn, pack: dict, tenant_id: str) -> str | None:
    """``org_units.id`` of the unit the pack's worker declares (``worker.org_unit``, a
    slug) in ``tenant_id``; ``None`` when none is declared. A slug the tenant does not
    have fails the pack (the whole instance transaction rolls back) — never a NULL."""
    from .pack_checks import worker_org_unit

    try:
        slug = worker_org_unit(pack["worker"])
    except ValueError as exc:
        raise _pack_error(f"pack {pack.get('pack_id')!r}: {exc}") from exc
    if slug is None:
        return None
    row = store._fetchone(conn, "SELECT id FROM org_units WHERE tenant_id = ? AND slug = ?",
                          (tenant_id, slug))
    if row is None:
        raise _pack_error(
            f"pack {pack.get('pack_id')!r}: worker org_unit {slug!r} does not exist in "
            f"tenant {tenant_id!r} (org_units.slug) — seed the organisation or fix the slug")
    return str(row["id"])


def _seed_worker(store, conn, pack: dict, tenant_id: str) -> str:
    worker = pack["worker"]
    worker_id = str(worker["worker_id"])
    org_unit_id = _org_unit_id(store, conn, pack, tenant_id)
    store._exec(
        conn,
        "INSERT INTO workers (worker_id, tenant_id, display_name, description, "
        " visibility, workplace, delegation_level, status, owner_role, version, "
        " risk_level, owner_sub, config_json, org_unit_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT (worker_id) DO UPDATE SET "
        " tenant_id = EXCLUDED.tenant_id, display_name = EXCLUDED.display_name, "
        " description = EXCLUDED.description, visibility = EXCLUDED.visibility, "
        " workplace = EXCLUDED.workplace, "
        " delegation_level = EXCLUDED.delegation_level, status = EXCLUDED.status, "
        " owner_role = EXCLUDED.owner_role, version = EXCLUDED.version, "
        " risk_level = EXCLUDED.risk_level, "
        # an owner set on the row (Portal re-assign, or the first install) is kept —
        # the same rule as the pack workflows (loader._seed_workflow). Overwriting it on
        # every api boot fired trg_workers_owner_change_bindings and revoked every
        # credential binding of the worker (E2E-3: 64 bindings revoked per restart).
        " owner_sub = COALESCE(NULLIF(workers.owner_sub, ''), EXCLUDED.owner_sub), "
        " config_json = COALESCE(workers.config_json, '{}'::jsonb) || EXCLUDED.config_json, "
        # worker.org_unit: the same rule as owner_sub — a unit set on the row (Portal
        # re-assign, or the first install) is kept; a silent pack keeps the row's. The
        # pack's unit wins only on an unplaced row or when the row moved tenant (the
        # kept unit would sit behind the other tenant's wall). SET reads the OLD row.
        " org_unit_id = CASE WHEN EXCLUDED.org_unit_id IS NOT NULL "
        "                     AND (workers.org_unit_id IS NULL "
        "                          OR workers.tenant_id IS DISTINCT FROM EXCLUDED.tenant_id) "
        "                THEN EXCLUDED.org_unit_id ELSE workers.org_unit_id END, "
        " updated_at = NOW()",
        (worker_id, tenant_id, worker.get("display_name") or "",
         worker.get("description") or "", worker.get("visibility") or "tenant",
         worker.get("workplace") or "cluster",
         int(worker.get("delegation_level") or 1),
         worker.get("status") or "active", worker.get("owner_role") or "",
         worker.get("version") or "1.0.0", worker.get("risk_level") or "normal",
         worker.get("owner_sub") or None,  # R-18: a Keycloak sub, never a username
         # R-14: canonical identity of a shared-pack instance ({} otherwise — a no-op merge)
         store._json({"pack_ref": worker["_pack_ref"]} if worker.get("_pack_ref") else {}),
         org_unit_id),
    )
    return worker_id


def _server_base_url(store, conn, pack: dict, server: dict, tenant_id: str) -> str | None:
    """The ``base_url`` this pack may write for ``server``, or ``None`` to keep the row's.

    R-12 (mcp-enabler): the URL decides where a bound owner PAT / a caller's bearer is
    sent, so it is never taken unchecked from a pack.

    * v2 pack: a server entry declares ``server_key`` only — a ``base_url`` is refused.
      The URL comes from the platform server registry: an existing ``mcp_servers`` row
      of the tenant (operator-written) is kept as is (``None``); a new row gets the ONE
      MCP gateway endpoint (``AGENTOS_MCP_GATEWAY_URL``), as ``mcp_catalog_sync``
      creates rows. Neither ⇒ fail loud (no row pointing nowhere).
    * v2 ``transport: aegis`` server: as a v1 aegis server (below) — the aegis base
      (``AGENTOS_MCP_AEGIS_BASE_URL``) when set, else the pack's mock ``base_url``.
    * v1 pack (legacy ``legacy_http`` seed path): ``base_url`` is required.
    Every URL written passes ``assert_safe_mcp_base_url`` (same guard as the admin door).
    """
    from ..tools.mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url
    from .pack_v2 import SCHEMA_V2

    key = str(server["server_key"])
    if pack.get("schema") == SCHEMA_V2 and server.get("transport") == "aegis":
        # mcp-aegis-jira-confluence R-1: a v2 aegis server is dialled at its OWN URL, never
        # through the gateway — exactly the v1 rule (mcp-aegis-inside R-6): the deployment's
        # AGENTOS_MCP_AEGIS_BASE_URL/mcp/<key> when set, else the pack's kind mock URL.
        url = _aegis_base_url(server) or str(server.get("base_url") or "")
        if not url:
            # No URL from deploy or pack: an operator-registered row is kept, as for any v2
            # server (the hub resolves the aegis base at call time, R-14); none ⇒ fail loud.
            existing = store._fetchone(
                conn, "SELECT base_url FROM mcp_servers WHERE tenant_id = ? AND server_key = ?",
                (tenant_id, key))
            if existing is not None:
                return None
            raise _pack_error(
                f"pack {pack.get('pack_id')!r}: aegis server {key!r} has no base_url and "
                "AGENTOS_MCP_AEGIS_BASE_URL is not set")
    elif pack.get("schema") == SCHEMA_V2:
        if "base_url" in server:
            raise _pack_error(
                f"pack {pack.get('pack_id')!r}: server {key!r} declares base_url — a v2 pack "
                "names the server_key only; the URL is the operator's (admin / overlay)")
        existing = store._fetchone(
            conn, "SELECT base_url FROM mcp_servers WHERE tenant_id = ? AND server_key = ?",
            (tenant_id, key))
        if existing is not None:
            return None
        from services.api.config_integrations import (
            get_mcp_external_gateway_url, get_mcp_gateway_url,
        )

        # mcp-external-gateway (T-9 IR-2): a vendor server (contract zone external) is
        # reached ONLY through the external gateway — never written onto the internal one.
        external = _zone(key) == "external"
        url = get_mcp_external_gateway_url() if external else get_mcp_gateway_url()
        env = "AGENTOS_MCP_EXTERNAL_GATEWAY_URL" if external else "AGENTOS_MCP_GATEWAY_URL"
        if not url:
            raise _pack_error(
                f"pack {pack.get('pack_id')!r}: server {key!r} is not registered for tenant "
                f"{tenant_id!r} and no MCP gateway is configured ({env}) — "
                "register the server first")
    elif "base_url" not in server:
        raise _pack_error(f"pack {pack.get('pack_id')!r}: server {key!r} has no base_url")
    else:
        url = _aegis_base_url(server) or str(server["base_url"])
    try:
        return assert_safe_mcp_base_url(url)
    except UnsafeMcpUrl as exc:
        raise _pack_error(
            f"pack {pack.get('pack_id')!r}: server {key!r} base_url refused "
            f"({exc.code}): {exc}") from exc


def _zone(server_key: str) -> str:
    from .pack_tools import contract_zone

    return contract_zone(server_key) or "internal"


def _check_zone(store, conn, server_key: str, tenant_id: str) -> None:
    """The row's zone is the contract's — a pack never moves a server between gateways."""
    row = store._fetchone(conn, "SELECT zone FROM mcp_servers WHERE tenant_id = ? AND "
                                "server_key = ?", (tenant_id, server_key))
    want = _zone(server_key)
    if row is not None and row["zone"] != want:
        raise _pack_error(f"server {server_key!r} is registered in zone {row['zone']!r} but its "
                          f"tool contract says {want!r} — zones are set by deploy, not packs")


def _check_transport_zone(pack: dict, server: dict) -> None:
    """A transport override (``aegis``) dials ``base_url`` with the INTERNAL admin bearer —
    an external-zone server may not carry one (T-13 B4; the schema refuses it too). An
    ``aegis_server`` is valid only on an aegis server, in the server-key grammar (R-21)."""
    from ..tools.mcp_aegis_result import declared_aegis_server

    key = str(server["server_key"])
    if server.get("transport") is not None and _zone(key) != "internal":
        raise _pack_error(
            f"pack {pack.get('pack_id')!r}: server {key!r} is in zone {_zone(key)!r} and "
            f"declares transport {server.get('transport')!r} — a transport override is for "
            "internal-zone servers only")
    try:
        declared_aegis_server(server)
    except ValueError as exc:
        raise _pack_error(f"pack {pack.get('pack_id')!r}: {exc}") from exc


def _default_headers(conn, server_key: str) -> dict[str, str] | None:
    """The ``credential_headers`` a server row gets when the pack declares none: an
    external-zone server is always called with the owner's vendor connection in the
    profile's token header (the shape the external catalog refresh writes, T-13 B5);
    an internal one has no default."""
    if _zone(server_key) != "external":
        return None
    from ..tools.mcp_catalog_zone import external_credential_headers

    with conn.cursor() as cur:
        return external_credential_headers(cur, server_key)


def _aegis_base_url(server: dict) -> str | None:
    """``<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<aegis key>`` for a ``transport='aegis'``
    server when that base is set (spec mcp-aegis-inside R-6 — kind keeps the pack's mock
    URL, CI/prod point at aegis); else ``None`` (the pack's own value). The aegis key is
    the declared ``aegis_server``, else the ``server_key`` (access-request-chat-self-service
    R-21). The hub dials the SAME formula at call time (``mcp_aegis_result.aegis_endpoint``,
    R-14) and reads a declared key back from this row's URL."""
    from ..tools.mcp_aegis_result import aegis_endpoint, declared_aegis_server

    try:
        aegis_server = declared_aegis_server(server)
    except ValueError as exc:
        raise _pack_error(str(exc)) from exc
    if server.get("transport") != "aegis":
        return None
    return aegis_endpoint(str(server["server_key"]), None, aegis_server) or None


def _check_credential_headers(store, conn, server_key: str, tenant_id: str) -> None:
    """The written ``credential_headers`` pass the ONE allow-list rule the hub applies
    (``mcp_credentials_resolve.credential_headers``) — inside the pack transaction."""
    from ..tools.mcp_credentials_resolve import CredentialUnavailable, credential_headers

    try:
        credential_headers(conn, tenant_id=tenant_id, server_key=server_key)
    except CredentialUnavailable as exc:
        raise _pack_error(f"server {server_key!r}: {exc}") from exc


def _stored_headers(server_key: str, names) -> dict[str, str] | None:
    """The pack's ``credential_headers`` (``WorkerPackV2McpServer``: a non-empty array of
    header names) → the stored ``{name: "secret"}`` form the admin door also writes. ONE
    shape at the pack boundary: anything but an array of names is refused."""
    from ..tools.mcp_credentials_resolve import HEADER_VALUE_SECRET

    if names is None:
        return None
    if (not isinstance(names, list) or not names
            or not all(isinstance(n, str) and n.strip() for n in names)
            or len({n.strip() for n in names}) != len(names)):
        raise _pack_error(f"server {server_key!r}: credential_headers must be a non-empty "
                          'array of distinct header names, e.g. ["X-Jira-Token"]')
    return {n.strip(): HEADER_VALUE_SECRET for n in names}


def _credential_system(pack: dict, server: dict) -> str | None:
    """The pack's ``credential_system`` (spec mcp-aegis-jira-confluence R-12: servers that
    name one system share ONE personal connection) — a slug, or absent."""
    from ..tools.mcp_schema_ddl import CREDENTIAL_SYSTEM_PATTERN

    value = server.get("credential_system")
    if value is not None and not (isinstance(value, str)
                                  and re.match(CREDENTIAL_SYSTEM_PATTERN, value)):
        raise _pack_error(f"pack {pack.get('pack_id')!r}: server {server.get('server_key')!r}"
                          f" credential_system must match {CREDENTIAL_SYSTEM_PATTERN}")
    return value


def _tenant_via_args(server: dict) -> bool | None:
    """The pack's per-server tenant opt-in (mail-worker AD-8), or None if omitted."""
    if "tenant_via_args" not in server:
        return None
    value = server["tenant_via_args"]
    key = server["server_key"]
    if not isinstance(value, bool):
        raise ValueError(f"server {key!r}: tenant_via_args must be a boolean")
    if value and server.get("transport") != "aegis":
        raise ValueError(f"server {key!r}: tenant_via_args=true requires transport 'aegis'")
    return value


def _seed_servers(store, conn, pack: dict, tenant_id: str,
                  tools: dict[tuple[str, str], dict]) -> tuple[int, int]:
    """Server rows, then the tool rows of ``tools`` (``loader._tool_index``) that do not
    come from the tenant's catalog — a catalog row is the runtime authority, kept as is,
    except a contract-seeded one the current contract changed (``pack_tools.reseeded``)."""
    from .pack_tools import SOURCE_CATALOG, SOURCE_RESEED
    from .pack_v2 import SCHEMA_V2

    servers = pack.get("mcp_servers") or []
    tool_count = 0
    for server in servers:
        server_key = str(server["server_key"])
        if server.get("allow_tools") is not None:  # + the declared download tools (AD-S5-2)
            server = {**server, "allow_tools": sorted(
                set(server["allow_tools"]) | {n for (k, n) in tools if k == server_key})}
        _check_transport_zone(pack, server)
        tenant_via_args = _tenant_via_args(server)
        base_url = _server_base_url(store, conn, pack, server, tenant_id)
        # ``credential_headers``: the pack declares header NAMES (schema: an array); the row
        # stores ``{name: "secret"}`` (never a value — the PAT lives in the vault).
        # Undeclared ⇒ the row's value is kept, except an external row still without any:
        # it gets the vendor profile's token header (B5 — never left at ``{}``).
        headers = _stored_headers(server_key, server.get("credential_headers"))
        headers_json = store._json(headers) if headers is not None else None
        written = headers if headers is not None else _default_headers(conn, server_key)
        written_json = store._json(written) if written is not None else None
        store._exec(
            conn,
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, "
            " base_url, token_strategy, delegation_level, allow_tools, timeout_s, "
            " credential_headers, transport, enabled, updated_by, zone, credential_system, "
            " tenant_via_args) "
            "VALUES (?,?,?,?,?,?,?,?,?,COALESCE(?::jsonb, '{}'::jsonb),?,TRUE,'seed',?,?,"
            " COALESCE(?::boolean, FALSE)) "
            "ON CONFLICT (tenant_id, server_key) DO UPDATE SET "
            # A pack silent on display_name keeps the row's (the operator's / the pack
            # that named it) — a "" here renamed the SHARED server to its key in every
            # refusal message (#1567 factory lane: "kết nối jira-confluence").
            " display_name = COALESCE(NULLIF(EXCLUDED.display_name, ''), "
            "                         mcp_servers.display_name), "
            " base_url = CASE WHEN ?::text IS NULL THEN mcp_servers.base_url "
            "                 ELSE EXCLUDED.base_url END, "
            # AD-S5-1 (OQ-E4-1): the server column is only the DEFAULT of a usage with
            # no declaration; the pack's own strategy goes to ITS workflows' usages
            # (``_seed_usage_strategies``). Re-writing it here let the last-installed
            # pack flip every other pack's usages (HR packs vs hr-leave-request).
            " delegation_level = EXCLUDED.delegation_level, "
            # A server row is SHARED by every worker of the tenant that calls it: a pack
            # only ADDS its tools (union) — replacing the list let the last-installed pack
            # silently revoke the tools other workers call (E2E-3: W7 dropped W1's
            # jira_search). NULL on either side keeps the previous rule (pack's value).
            " allow_tools = CASE WHEN EXCLUDED.allow_tools IS NULL "
            "                      OR mcp_servers.allow_tools IS NULL "
            "                 THEN EXCLUDED.allow_tools "
            "                 ELSE (SELECT jsonb_agg(DISTINCT t ORDER BY t) FROM "
            "                       jsonb_array_elements_text(mcp_servers.allow_tools "
            "                       || EXCLUDED.allow_tools) AS t) END, "
            " timeout_s = EXCLUDED.timeout_s, "
            " credential_headers = CASE WHEN ?::jsonb IS NOT NULL "
            "                 THEN EXCLUDED.credential_headers "
            "                 WHEN mcp_servers.credential_headers = '{}'::jsonb "
            "                 THEN EXCLUDED.credential_headers "
            "                 ELSE mcp_servers.credential_headers END, "
            # Per-server transport (mcp-aegis-inside R-1): the pack's value when it states
            # one (a v1 pack always does — absent = NULL = the global switch); a v2 pack
            # that is silent keeps the operator's.
            " transport = CASE WHEN ?::boolean THEN EXCLUDED.transport "
            "                 ELSE mcp_servers.transport END, "
            # R-12: the pack's system when it states one; a silent pack keeps the row's.
            " credential_system = COALESCE(EXCLUDED.credential_system, "
            "                              mcp_servers.credential_system), "
            " tenant_via_args = COALESCE(?::boolean, mcp_servers.tenant_via_args), "
            # An admin's disable is a decision, not drift: a re-seed (every api boot with
            # demo packs) never re-enables a server or a tool (senior review 2026-10-25).
            " updated_by = 'seed', updated_at = NOW()",
            (f"mcps_{uuid4().hex[:12]}", tenant_id, server_key,
             server.get("display_name") or "", base_url or "",
             server.get("token_strategy") or "user",
             server.get("delegation_level") or "L3",
             store._json(server.get("allow_tools")) if server.get("allow_tools")
             is not None else None,
             int(server.get("timeout_s") or 30), written_json, server.get("transport"),
             _zone(server_key), _credential_system(pack, server), tenant_via_args,
             base_url, headers_json, "transport" in server or pack.get("schema") != SCHEMA_V2,
             tenant_via_args),
        )
        _check_zone(store, conn, server_key, tenant_id)
        if written:
            _check_credential_headers(store, conn, server_key, tenant_id)
        for (key, _name), tool in tools.items():
            if key != server_key:
                continue
            tool_count += 1  # the server's tools, wherever declared (a rerun is equal)
            if tool.get("_source") == SOURCE_RESEED:
                _reseed_tool(store, conn, tenant_id, server_key, tool)
            elif tool.get("_source") != SOURCE_CATALOG:
                _seed_tool(store, conn, tenant_id, server_key, tool)
    return len(servers), tool_count


def _seed_usage_strategies(store, conn, pack: dict, tenant_id: str, workflow_id: str,
                           definition: dict) -> int:
    """AD-S5-1: the token strategy THIS pack declares for each server its workflow calls
    (``mcp_servers[].token_strategy``, default ``user`` — the same default the server
    row takes) is written for the workflow's usages, so two packs that disagree on one
    server of one tenant coexist. A workflow MAY override the pack default for one server
    via ``definition.mcp_server_strategies`` (``{server_key: strategy}``) — e.g. W1-03
    writes comments with ``item_actor_pat`` while the other W1 workflows keep the pack
    default (spec ams-w1-03-monitor-pat-auto) — so the override touches only ITS workflow.
    Returns the rows written."""
    from ..tools.mcp_credentials_ddl import TABLE_USAGE_STRATEGIES
    from ..tools.mcp_credentials_resolve import definition_usages

    declared = {str(s["server_key"]): str(s.get("token_strategy") or "user")
                for s in pack.get("mcp_servers") or []}
    overrides = definition.get("mcp_server_strategies") or {}
    if isinstance(overrides, dict):
        declared.update({str(k): str(v) for k, v in overrides.items() if v})
    used = {u["server_key"] for u in definition_usages(definition)} & set(declared)
    for server_key in sorted(used):
        store._exec(
            conn,
            f"INSERT INTO {TABLE_USAGE_STRATEGIES} (tenant_id, workflow_id, server_key, "
            " token_strategy, source, updated_by) VALUES (?,?,?,?,?,'seed') "
            "ON CONFLICT (tenant_id, workflow_id, server_key) DO UPDATE SET "
            " token_strategy = EXCLUDED.token_strategy, source = EXCLUDED.source, "
            " updated_by = 'seed', updated_at = NOW()",
            (tenant_id, workflow_id, server_key, declared[server_key],
             f"pack:{pack.get('pack_id') or ''}"))
    return len(used)


def _reseed_tool(store, conn, tenant_id: str, server_key: str, tool: dict) -> None:
    """GitLab #1800: a contract-SEEDED row takes the contract-owned fields ``tool`` carries
    (``pack_tools.reseeded``); enabled, annotations, overrides and label are untouched.
    ``source = 'seed'`` guards the WHERE (a row the gateway owns is never rewritten)."""
    from .pack_tools import seed_schema_hash

    store._exec(
        conn,
        "UPDATE mcp_server_tools SET description = ?, input_schema = ?, output_schema = ?, "
        " effects = ?, delegation_level = ?, idempotency = ?, schema_hash = ?, "
        " updated_by = 'seed', updated_at = NOW() "
        "WHERE tenant_id = ? AND server_key = ? AND tool_name = ? AND source = 'seed'",
        (tool.get("description") or "", store._json(tool["input_schema"]),
         store._json(tool["output_schema"]), tool["effects"], tool["delegation_level"],
         tool["idempotency"], seed_schema_hash(tool["input_schema"], tool["output_schema"]),
         tenant_id, server_key, str(tool["name"])))


def _seed_tool(store, conn, tenant_id: str, server_key: str, tool: dict) -> None:
    from .pack_tools import seed_schema_hash

    input_schema = tool.get("input_schema")
    output_schema = tool.get("output_schema")
    if not isinstance(input_schema, dict) or not input_schema:
        # An empty input_schema would make the hub's validation vacuous, so a
        # tool without one is never installed.
        raise _pack_error(
            f"tool {server_key}.{tool.get('name')} has no input_schema")
    if not isinstance(output_schema, dict) or not output_schema:
        raise _pack_error(
            f"tool {server_key}.{tool.get('name')} has no output_schema")
    store._exec(
        conn,
        "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
        " description, input_schema, output_schema, effects, delegation_level, "
        " idempotency, annotations, enabled, schema_hash, updated_by) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,TRUE,?,'seed') "
        "ON CONFLICT (tenant_id, server_key, tool_name) DO UPDATE SET "
        " description = EXCLUDED.description, "
        " input_schema = EXCLUDED.input_schema, "
        " output_schema = EXCLUDED.output_schema, effects = EXCLUDED.effects, "
        " delegation_level = EXCLUDED.delegation_level, "
        " idempotency = EXCLUDED.idempotency, annotations = EXCLUDED.annotations, "
        " schema_hash = EXCLUDED.schema_hash, updated_by = 'seed', "
        " updated_at = NOW()",
        (f"mcpt_{uuid4().hex[:12]}", tenant_id, server_key, str(tool["name"]),
         tool.get("description") or "", store._json(input_schema),
         store._json(output_schema), tool.get("effects") or "write",  # gate default
         tool.get("delegation_level") or "L3",
         tool.get("idempotency") or "run_step",
         store._json(tool["annotations"]) if isinstance(tool.get("annotations"), dict)
         else None,
         seed_schema_hash(input_schema, output_schema)),
    )


def _seed_manager_overrides(store, conn, pack: dict, tenant_id: str) -> int:
    rows = pack.get("manager_overrides") or []
    for row in rows:
        store._exec(
            conn,
            "INSERT INTO user_manager_override (id, tenant_id, user_username, "
            " manager_username, manager_email, manager_display_name, enabled, "
            " updated_by) "
            "VALUES (?,?,?,?,?,?,TRUE,'seed') "
            "ON CONFLICT (tenant_id, user_username) DO UPDATE SET "
            " manager_username = EXCLUDED.manager_username, "
            " manager_email = EXCLUDED.manager_email, "
            " manager_display_name = EXCLUDED.manager_display_name, "
            " enabled = TRUE, updated_by = 'seed', updated_at = NOW()",
            (f"umo_{uuid4().hex[:12]}", tenant_id, str(row["user_username"]),
             str(row["manager_username"]), row.get("manager_email"),
             row.get("manager_display_name")),
        )
    return len(rows)
