"""Registry writers of a worker pack (FK order): worker → servers → tools → managers.

Split out of ``loader.py`` (§6.2 size budget); the loader owns validation, the
transaction and the workflow writer. Every write is ``ON CONFLICT DO UPDATE``.
"""
from __future__ import annotations

import hashlib
import json
from uuid import uuid4


def _pack_error(message: str) -> Exception:
    from .loader import PackValidationError

    return PackValidationError(message)


def _seed_worker(store, conn, pack: dict, tenant_id: str) -> str:
    worker = pack["worker"]
    worker_id = str(worker["worker_id"])
    store._exec(
        conn,
        "INSERT INTO workers (worker_id, tenant_id, display_name, description, "
        " visibility, workplace, delegation_level, status, owner_role, version, "
        " risk_level, owner_sub, config_json) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT (worker_id) DO UPDATE SET "
        " tenant_id = EXCLUDED.tenant_id, display_name = EXCLUDED.display_name, "
        " description = EXCLUDED.description, visibility = EXCLUDED.visibility, "
        " workplace = EXCLUDED.workplace, "
        " delegation_level = EXCLUDED.delegation_level, status = EXCLUDED.status, "
        " owner_role = EXCLUDED.owner_role, version = EXCLUDED.version, "
        " risk_level = EXCLUDED.risk_level, "
        " owner_sub = COALESCE(EXCLUDED.owner_sub, workers.owner_sub), "
        " config_json = COALESCE(workers.config_json, '{}'::jsonb) || EXCLUDED.config_json, "
        " updated_at = NOW()",
        (worker_id, tenant_id, worker.get("display_name") or "",
         worker.get("description") or "", worker.get("visibility") or "tenant",
         worker.get("workplace") or "cluster",
         int(worker.get("delegation_level") or 1),
         worker.get("status") or "active", worker.get("owner_role") or "",
         worker.get("version") or "1.0.0", worker.get("risk_level") or "normal",
         worker.get("owner_sub") or None,  # R-18: a Keycloak sub, never a username
         # R-14: canonical identity of a shared-pack instance ({} otherwise — a no-op merge)
         store._json({"pack_ref": worker["_pack_ref"]} if worker.get("_pack_ref") else {})),
    )
    return worker_id


def _seed_servers(store, conn, pack: dict, tenant_id: str) -> tuple[int, int]:
    servers = pack.get("mcp_servers") or []
    tool_count = 0
    for server in servers:
        server_key = str(server["server_key"])
        store._exec(
            conn,
            "INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, "
            " base_url, token_strategy, delegation_level, allow_tools, timeout_s, "
            " enabled, updated_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,TRUE,'seed') "
            "ON CONFLICT (tenant_id, server_key) DO UPDATE SET "
            " display_name = EXCLUDED.display_name, base_url = EXCLUDED.base_url, "
            " token_strategy = EXCLUDED.token_strategy, "
            " delegation_level = EXCLUDED.delegation_level, "
            " allow_tools = EXCLUDED.allow_tools, timeout_s = EXCLUDED.timeout_s, "
            " enabled = TRUE, updated_by = 'seed', updated_at = NOW()",
            (f"mcps_{uuid4().hex[:12]}", tenant_id, server_key,
             server.get("display_name") or "", str(server["base_url"]),
             server.get("token_strategy") or "user",
             server.get("delegation_level") or "L3",
             store._json(server.get("allow_tools")) if server.get("allow_tools")
             is not None else None,
             int(server.get("timeout_s") or 30)),
        )
        for tool in server.get("tools") or []:
            _seed_tool(store, conn, tenant_id, server_key, tool)
            tool_count += 1
    return len(servers), tool_count


def _seed_tool(store, conn, tenant_id: str, server_key: str, tool: dict) -> None:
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
    schemas = json.dumps([input_schema, output_schema], sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
    store._exec(
        conn,
        "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
        " description, input_schema, output_schema, effects, delegation_level, "
        " idempotency, enabled, schema_hash, updated_by) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,TRUE,?,'seed') "
        "ON CONFLICT (tenant_id, server_key, tool_name) DO UPDATE SET "
        " description = EXCLUDED.description, "
        " input_schema = EXCLUDED.input_schema, "
        " output_schema = EXCLUDED.output_schema, effects = EXCLUDED.effects, "
        " delegation_level = EXCLUDED.delegation_level, "
        " idempotency = EXCLUDED.idempotency, enabled = TRUE, "
        " schema_hash = EXCLUDED.schema_hash, updated_by = 'seed', "
        " updated_at = NOW()",
        (f"mcpt_{uuid4().hex[:12]}", tenant_id, server_key, str(tool["name"]),
         tool.get("description") or "", store._json(input_schema),
         store._json(output_schema), tool.get("effects") or "read",
         tool.get("delegation_level") or "L3",
         tool.get("idempotency") or "run_step",
         hashlib.sha256(schemas.encode("utf-8")).hexdigest()),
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
