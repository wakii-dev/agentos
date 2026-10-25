"""ONE tool catalog for MCP tools (spec mcp-enablement R-2).

Harness: **Tool** (one registry), **Context** (Teach grounds on exactly what runtime
enforces), **Governance** (read/write label, fail-safe WRITE, admin override with a
reason).

THE FLOW
========
``gateway tools/list``  ──refresh_catalog──▶  ``mcp_server_tools`` (SOURCE rows)
                                                  │  sync_registry (throttled, every process)
                                                  ▼
                       ``ToolRegistry`` / ``binding.tool_catalog()``  as ``mcp:<server>.<tool>``

* ``transport='aegis'`` servers list at their OWN ``base_url`` (unprefixed, R-4 aegis).
* ``mcp_server_tools`` is a SOURCE, not a second catalog: nothing lists tools from it
  except :func:`registry_descriptors`, which projects it INTO the registry. The
  enforcement readers that already use it (``mcp_policy``, ``mcp_gate``) read the
  EFFECTIVE ``effects`` / ``delegation_level`` columns this module writes, so an
  admin override reaches every gate without any change on their side.
* Labels: ``readOnlyHint: true`` ⇒ read; any other annotation ⇒ write; NO
  annotation ⇒ WRITE (fail-safe — OpenAPI-generated tools carry none, S0 §1).
  Annotations are untrusted (MCP spec), so an admin can override either way, with a
  reason, and a refresh never clobbers that override.
* Levels: read ⇒ L0 (OQ-6, B 2026-10-21); write ⇒ L3 (the action floor of
  ``mcp_policy``). An admin may override the level (a write never below L3).

FAIL-LOUD / DEGRADE-TO-RESOLVABLE
=================================
A refresh that gets an unusable answer raises (``McpCallError``) and writes nothing.
A gateway name that does not map to ``<server>_<tool>`` or to a valid catalog name is
SKIPPED and reported — never guessed. An empty ``tools/list`` disables nothing (an
admin token the gateway filtered to zero tools must not wipe the catalog).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .mcp_schema_ddl import TABLE_SERVER_TOOLS, TABLE_SERVERS

logger = logging.getLogger("agentos.runtime.tools.mcp_catalog_sync")

#: Catalog namespace for MCP tools in the ONE registry.
CATALOG_PREFIX = "mcp:"
_SERVER_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
_TOOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")

READ_LEVEL = "L0"    # OQ-6
WRITE_LEVEL = "L3"   # mcp_policy.ACTION_FLOOR_LEVEL
_LEVEL_ORDER = ("L0", "L1", "L2", "L3", "L4", "L5")

#: How often each process re-reads the source into its registry. An admin write
#: also busts it locally; other replicas converge within this bound.
REGISTRY_SYNC_INTERVAL_S = 15.0
_MIN_REASON_CHARS = 5


class CatalogError(ValueError):
    """An admin request the catalog refuses (route → 422/404). ``code`` is stable."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def catalog_name(server_key: str, tool_name: str) -> str:
    return f"{CATALOG_PREFIX}{server_key}.{tool_name}"


def label_from_annotations(annotations: Any) -> tuple[str, str]:
    """``(effects, label_source)`` from MCP ``ToolAnnotations`` (fail-safe WRITE: no
    annotation — Higress/aegis, OpenAPI-generated — is ``("write", "default")``)."""
    if not isinstance(annotations, dict) or "readOnlyHint" not in annotations:
        return "write", "default"
    # readOnlyHint AND destructiveHint is a contradiction (the conformance checker
    # flags it): the destructive side wins — never label a possible delete a read.
    read = annotations.get("readOnlyHint") is True and annotations.get("destructiveHint") is not True
    return ("read" if read else "write"), "annotation"


def derived_level(effects: str) -> str:
    return READ_LEVEL if effects == "read" else WRITE_LEVEL


def _schema_hash(input_schema: Any, output_schema: Any) -> str:
    blob = json.dumps([input_schema, output_schema], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass
class RefreshReport:
    tenant_id: str
    seen: int = 0
    upserted: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    #: Write tools the upstream now annotates read: kept WRITE until an admin decides.
    label_drift: list[str] = field(default_factory=list)
    #: Per-server ``tools/list`` failures (``transport='aegis'``): reported, never fatal.
    per_server_errors: list[dict[str, str]] = field(default_factory=list)

    def merge(self, other: RefreshReport) -> None:
        self.seen += other.seen
        for name in ("upserted", "disabled", "skipped", "label_drift", "per_server_errors"):
            getattr(self, name).extend(getattr(other, name))

    def as_dict(self) -> dict[str, Any]:
        return {"tenant_id": self.tenant_id, "seen": self.seen, "upserted": self.upserted,
                "disabled": self.disabled, "skipped": self.skipped,
                "label_drift": self.label_drift, "per_server_errors": self.per_server_errors}


def parse_gateway_tool(tool: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """One gateway ``Tool`` → a source row dict, or ``(None, reason)`` to skip it."""
    from .mcp_wire import split_gateway_name

    split = split_gateway_name(str(tool.get("name") or ""))
    if split is None:
        return None, "name is not <server>_<tool> (gateway prefixMode must be 'always')"
    return _row_from_tool(tool, *split)


def parse_aegis_tool(tool: dict[str, Any], server_key: str
                     ) -> tuple[dict[str, Any] | None, str | None]:
    """One ``Tool`` of a ``transport='aegis'`` server: its name is NOT prefixed (the
    endpoint is the server's own ``base_url``), so the server is the one we asked."""
    return _row_from_tool(tool, server_key, str(tool.get("name") or ""))


def _row_from_tool(tool: dict[str, Any], server: str, tname: str
                   ) -> tuple[dict[str, Any] | None, str | None]:
    if not _SERVER_RE.match(server) or not _TOOL_RE.match(tname):
        return None, "server/tool name outside the catalog alphabet"
    input_schema = tool.get("inputSchema")
    if not isinstance(input_schema, dict) or not input_schema:
        return None, "missing inputSchema"
    output_schema = tool.get("outputSchema") if isinstance(tool.get("outputSchema"), dict) else {}
    annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else None
    effects, label_source = label_from_annotations(annotations)
    return {
        "server_key": server, "tool_name": tname,
        "description": str(tool.get("description") or "")[:2000],
        "input_schema": input_schema, "output_schema": output_schema,
        "annotations": annotations, "effects": effects, "label_source": label_source,
        "delegation_level": derived_level(effects),
        "idempotency": "none" if effects == "read" else "run_step",
        "schema_hash": _schema_hash(input_schema, output_schema),
    }, None


def _ensure_server(cur, tenant_id: str, server_key: str, endpoint: str, actor: str) -> None:
    """Create the server row a refreshed tool hangs off (FK); an existing one is kept."""
    cur.execute(
        f"INSERT INTO {TABLE_SERVERS} (id, tenant_id, server_key, display_name, base_url, "
        " token_strategy, delegation_level, source, updated_by) "
        "VALUES (%s, %s, %s, %s, %s, 'user', 'L3', 'gateway', %s) "
        "ON CONFLICT (tenant_id, server_key) DO NOTHING",
        (f"mcps_{tenant_id}_{server_key}", tenant_id, server_key, server_key, endpoint, actor))


def _upsert_tool(cur, tenant_id: str, row: dict[str, Any], actor: str) -> bool:
    """Upsert one source row. EFFECTIVE label = the admin override, else the derived one
    — but a refresh never relabels a known write as a read (annotations are untrusted,
    review Pass 2): it stays write and returns drift (``True``) for the admin. A seeded
    row keeps ``source='seed'``; a write always carries ``run_step`` idempotency."""
    # An upstream that says NOTHING (no annotation — Higress/aegis) never overrides the
    # label a seed pack declared; nor does an absent outputSchema erase the seeded one.
    seeded = "(t.label_source = 'seed' AND EXCLUDED.label_source = 'default')"
    effective = (f"COALESCE(t.override_effects, CASE WHEN {seeded} THEN t.effects WHEN "
                 "t.effects = 'write' AND EXCLUDED.effects = 'read' THEN 'write' "
                 "ELSE EXCLUDED.effects END)")
    cur.execute(
        f"""
        INSERT INTO {TABLE_SERVER_TOOLS} AS t (id, tenant_id, server_key, tool_name, description,
            input_schema, output_schema, effects, delegation_level, idempotency, enabled,
            schema_hash, source, label_source, annotations, upstream_effects, last_seen_at,
            updated_by)
        VALUES (%(id)s, %(tenant)s, %(server)s, %(tool)s, %(description)s, %(in)s::jsonb,
            %(out)s::jsonb, %(effects)s, %(level)s, %(idem)s, TRUE, %(hash)s, 'gateway',
            %(label)s, %(ann)s::jsonb, %(effects)s, NOW(), %(actor)s)
        ON CONFLICT (tenant_id, server_key, tool_name) DO UPDATE SET
            description = EXCLUDED.description,
            input_schema = EXCLUDED.input_schema,
            output_schema = CASE WHEN EXCLUDED.output_schema = '{{}}'::jsonb
                                 THEN t.output_schema ELSE EXCLUDED.output_schema END,
            annotations = EXCLUDED.annotations,
            upstream_effects = EXCLUDED.upstream_effects,
            schema_hash = EXCLUDED.schema_hash,
            source = CASE WHEN t.source = 'seed' THEN 'seed' ELSE 'gateway' END,
            enabled = TRUE,
            effects = {effective},
            delegation_level = COALESCE(t.override_delegation_level,
                CASE WHEN {seeded} THEN t.delegation_level WHEN {effective} = 'read'
                     THEN %(read_level)s ELSE %(write_level)s END),
            idempotency = CASE WHEN {effective} = 'write' THEN 'run_step'
                               WHEN {seeded} THEN t.idempotency ELSE EXCLUDED.idempotency END,
            label_source = CASE WHEN t.override_effects IS NOT NULL
                                  OR t.override_delegation_level IS NOT NULL
                                THEN 'admin'
                                WHEN {seeded} OR (t.effects = 'write' AND EXCLUDED.effects
                                = 'read') THEN t.label_source ELSE EXCLUDED.label_source END,
            last_seen_at = NOW(), updated_at = NOW(), updated_by = %(actor)s
        RETURNING (effects = 'write' AND upstream_effects = 'read'
                   AND override_effects IS NULL) AS drift
        """,
        {"id": f"mcpt_{tenant_id}_{row['server_key']}_{row['tool_name']}"[:200],
         "tenant": tenant_id, "server": row["server_key"], "tool": row["tool_name"],
         "description": row["description"], "in": json.dumps(row["input_schema"]),
         "out": json.dumps(row["output_schema"]), "effects": row["effects"],
         "level": row["delegation_level"], "idem": row["idempotency"],
         "hash": row["schema_hash"], "label": row["label_source"],
         "ann": json.dumps(row["annotations"]) if row["annotations"] is not None else None,
         "actor": actor, "read_level": READ_LEVEL, "write_level": WRITE_LEVEL})
    drift = cur.fetchone()
    return bool(drift and (drift["drift"] if isinstance(drift, dict) else drift[0]))


def apply_refresh(conn, *, tenant_id: str, tools: list[dict[str, Any]], endpoint: str,
                  actor: str, server_key: str | None = None) -> RefreshReport:
    """Write one ``tools/list`` answer into the source (one transaction). ``server_key``
    None = the gateway's prefixed list (its sweep skips aegis servers, which it does not
    list); set = that aegis server's own unprefixed list (sweep scoped to it)."""
    report = RefreshReport(tenant_id=tenant_id, seen=len(tools))
    rows: list[dict[str, Any]] = []
    for tool in tools:
        row, why = (parse_gateway_tool(tool) if server_key is None
                    else parse_aegis_tool(tool, server_key))
        if row is None:
            report.skipped.append({"name": str(tool.get("name")), "reason": why or ""})
        else:
            rows.append(row)
    with conn.cursor() as cur:
        for row in rows:
            _ensure_server(cur, tenant_id, row["server_key"], endpoint, actor)
            if _upsert_tool(cur, tenant_id, row, actor):
                report.label_drift.append(catalog_name(row["server_key"], row["tool_name"]))
            report.upserted.append(catalog_name(row["server_key"], row["tool_name"]))
        if rows:
            keep = [f"{r['server_key']}\x1f{r['tool_name']}" for r in rows]
            scope = ("server_key = %s" if server_key is not None else
                     f"server_key NOT IN (SELECT s.server_key FROM {TABLE_SERVERS} s "
                     " WHERE s.tenant_id = %s AND s.transport = 'aegis')")
            cur.execute(
                f"UPDATE {TABLE_SERVER_TOOLS} SET enabled = FALSE, updated_at = NOW(), "
                " updated_by = %s WHERE tenant_id = %s AND source = 'gateway' AND enabled "
                f" AND {scope} AND (server_key || chr(31) || tool_name) <> ALL(%s) "
                "RETURNING server_key, tool_name",
                (actor, tenant_id, server_key if server_key is not None else tenant_id, keep))
            report.disabled = [catalog_name(r["server_key"], r["tool_name"])
                               for r in cur.fetchall()]
    conn.commit()
    invalidate_catalog()
    return report


async def refresh_catalog(conn, *, tenant_id: str, token: str, actor: str) -> RefreshReport:
    """Pull the gateway's ``tools/list`` AS ``token`` (one the gateway shows the whole
    catalog to — CEL RBAC filters per caller) and write it into the source; then each
    ``transport='aegis'`` server's own ``tools/list`` (spec mcp-aegis-inside R-4). Either
    source may be absent; both absent is a configuration error."""
    from services.api.config_integrations import get_mcp_gateway_url

    from . import mcp_wire
    from .mcp_catalog_aegis import aegis_servers, refresh_aegis_servers
    from .mcp_client_hub import MCP_TIMEOUT_DEFAULT_S, McpCallError

    endpoint = get_mcp_gateway_url()
    servers = aegis_servers(conn, tenant_id=tenant_id)
    if not endpoint and not servers:
        raise McpCallError("Chưa cấu hình cổng MCP (AGENTOS_MCP_GATEWAY_URL).", reason="policy")
    report = RefreshReport(tenant_id=tenant_id)
    if endpoint:
        tools = await mcp_wire.list_tools(endpoint, token=token, timeout_s=MCP_TIMEOUT_DEFAULT_S)
        report = apply_refresh(conn, tenant_id=tenant_id, tools=tools, endpoint=endpoint,
                               actor=actor)
    report.merge(await refresh_aegis_servers(conn, servers, tenant_id=tenant_id,
                                             token=token, actor=actor))
    return report


def _tool_row(cur, tenant_id: str, server_key: str, tool_name: str) -> dict[str, Any]:
    cur.execute(
        f"SELECT * FROM {TABLE_SERVER_TOOLS} WHERE tenant_id = %s AND server_key = %s "
        "AND tool_name = %s", (tenant_id, server_key, tool_name))
    row = cur.fetchone()
    if row is None:
        raise CatalogError("unknown_tool", f"{catalog_name(server_key, tool_name)} không có "
                           f"trong danh mục của đơn vị {tenant_id!r}.")
    return row


def set_tool_override(conn, *, tenant_id: str, server_key: str, tool_name: str,
                      effects: str | None, delegation_level: str | None, reason: str,
                      actor: str, clear: bool = False) -> dict[str, Any]:
    """Admin override of a tool's read/write label and/or level. A reason is mandatory
    (audited); ``clear=True`` returns to the upstream label. A write may not go below L3
    (``mcp_policy``'s floor would ignore it — the recorded level would not be enforced)."""
    if len((reason or "").strip()) < _MIN_REASON_CHARS:
        raise CatalogError("reason_required", "Cần ghi lý do (≥5 ký tự) khi đổi nhãn công cụ.")
    if not clear and effects is None and delegation_level is None:
        raise CatalogError("nothing_to_change", "Chọn nhãn đọc/ghi hoặc mức uỷ quyền.")
    if effects is not None and effects not in ("read", "write"):
        raise CatalogError("invalid_effects", f"Nhãn {effects!r} không hợp lệ (read|write).")
    if delegation_level is not None and delegation_level not in _LEVEL_ORDER:
        raise CatalogError("invalid_level", f"Mức {delegation_level!r} không hợp lệ (L0–L5).")
    with conn.cursor() as cur:
        row = _tool_row(cur, tenant_id, server_key, tool_name)
        upstream = row.get("upstream_effects") or (
            row["effects"] if row.get("override_effects") is None else "write")
        o_effects = None if clear else (effects or row.get("override_effects"))
        o_level = None if clear else (delegation_level or row.get("override_delegation_level"))
        eff = o_effects or upstream
        level = o_level or derived_level(eff)
        if eff == "write" and _LEVEL_ORDER.index(level) < _LEVEL_ORDER.index(WRITE_LEVEL):
            raise CatalogError("write_below_floor",
                               f"Công cụ ghi không thể đặt dưới {WRITE_LEVEL} (cổng duyệt).")
        label = "admin" if (o_effects or o_level) else (
            "seed" if row.get("source") == "seed" else
            label_from_annotations(row.get("annotations"))[1])
        cur.execute(
            f"UPDATE {TABLE_SERVER_TOOLS} SET effects = %s, delegation_level = %s, "
            " idempotency = CASE WHEN %s = 'write' THEN 'run_step' ELSE idempotency END, "
            " upstream_effects = %s, override_effects = %s, override_delegation_level = %s, "
            " override_reason = %s, override_by = %s, override_at = NOW(), label_source = %s, "
            " updated_at = NOW(), updated_by = %s "
            "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s RETURNING *",
            (eff, level, eff, upstream, o_effects, o_level,
             None if clear else reason.strip(), actor, label, actor,
             tenant_id, server_key, tool_name))
        updated = cur.fetchone()
    conn.commit()
    invalidate_catalog()
    return tool_view(updated)


def set_allow_tools(conn, *, tenant_id: str, server_key: str, tools: list[str] | None,
                    actor: str) -> dict[str, Any]:
    """The tenant layer of the policy (``mcp_servers.allow_tools``): ``None`` = not
    narrowed, a list = only these. Every name must be a known tool of that server."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT 1 FROM {TABLE_SERVERS} WHERE tenant_id = %s AND server_key = %s",
                    (tenant_id, server_key))
        if cur.fetchone() is None:
            raise CatalogError("unknown_server", f"Không có máy chủ {server_key!r}.")
        if tools is not None:
            cur.execute(f"SELECT tool_name FROM {TABLE_SERVER_TOOLS} WHERE tenant_id = %s "
                        "AND server_key = %s", (tenant_id, server_key))
            known = {r["tool_name"] for r in cur.fetchall()}
            unknown = sorted(set(tools) - known)
            if unknown:
                raise CatalogError("unknown_tool", f"Công cụ không có trong danh mục: {unknown}")
        cur.execute(
            f"UPDATE {TABLE_SERVERS} SET allow_tools = %s::jsonb, updated_at = NOW(), "
            " updated_by = %s WHERE tenant_id = %s AND server_key = %s",
            (None if tools is None else json.dumps(sorted(set(tools))), actor,
             tenant_id, server_key))
    conn.commit()
    invalidate_catalog()
    return {"server_key": server_key, "allow_tools": None if tools is None else sorted(set(tools))}


def tool_view(row: dict[str, Any]) -> dict[str, Any]:
    """The admin API shape of one source row (ISO timestamps, catalog name)."""
    def iso(v: Any) -> str | None:
        return v.isoformat() if hasattr(v, "isoformat") else v

    return {
        "name": catalog_name(row["server_key"], row["tool_name"]),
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
        "transport": s.get("transport"),
        "tools": by_server.get(s["server_key"], []),
    } for s in servers]


# ── projection into the ONE registry ─────────────────────────────────────────


def registry_descriptors(conn) -> list[Any]:
    """Every enabled MCP source row as a registry descriptor, ONE per catalog name. The
    registry is platform-wide, rows per tenant: the STRICTER label wins (write, higher
    level). Per-tenant permission stays with ``allow_tools`` + ``mcp_policy``."""
    from .registry import ToolDescriptor

    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, tool_name, description, input_schema, output_schema, "
                    f"effects, delegation_level FROM {TABLE_SERVER_TOOLS} WHERE enabled "
                    "ORDER BY server_key, tool_name")
        rows = cur.fetchall()
    merged: dict[str, dict[str, Any]] = {}
    for r in rows:
        name = catalog_name(r["server_key"], r["tool_name"])
        cur_row = merged.get(name)
        if cur_row is None:
            merged[name] = dict(r)
            continue
        if r["effects"] == "write":
            cur_row["effects"] = "write"
        if _LEVEL_ORDER.index(r["delegation_level"]) > _LEVEL_ORDER.index(
                cur_row["delegation_level"]):
            cur_row["delegation_level"] = r["delegation_level"]
    out = []
    for name, r in merged.items():
        out.append(ToolDescriptor(
            name=name, description=r["description"] or name, version="1.0.0",
            input_schema=dict(r["input_schema"] or {"type": "object"}),
            output_schema=dict(r["output_schema"] or {"type": "object"}),
            risk_level="low" if r["effects"] == "read" else "high",
            delegation_level=r["delegation_level"],
            display_name=f"{r['server_key']} · {r['tool_name']}", category="mcp"))
    return out


_sync_state: dict[str, Any] = {"at": 0.0, "dsn": None, "registry": None}


def invalidate_catalog() -> None:
    """After a source write: force the next registry read to re-project, and bust
    the policy cache so the gates see the new label immediately."""
    _sync_state["at"] = 0.0
    try:
        from .mcp_policy import invalidate_policy_cache

        invalidate_policy_cache()
    except Exception:  # noqa: BLE001 - invalidation is best-effort; TTL backstops it
        logger.debug("mcp_catalog_sync: policy cache invalidate failed", exc_info=True)


def sync_registry(registry: Any, *, force: bool = False) -> None:
    """Re-project the source into ``registry`` at most every
    :data:`REGISTRY_SYNC_INTERVAL_S` (or when the DB changed under us, e.g. tests).
    Degrade-to-resolvable: an unreadable source keeps the last projection (warning);
    a tool the registry does not know is DENIED by every gate."""
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn or not dsn.startswith(("postgresql://", "postgres://")):
        return
    now = time.monotonic()
    if (not force and _sync_state["dsn"] == dsn and _sync_state["registry"] == id(registry)
            and now - _sync_state["at"] < REGISTRY_SYNC_INTERVAL_S):
        return
    try:
        from ..db_pool import pooled_connection

        with pooled_connection(dsn) as conn:
            descriptors = registry_descriptors(conn)
    except Exception as exc:  # noqa: BLE001 - degrade: keep the last projection
        logger.warning("mcp catalog projection skipped (%s)", type(exc).__name__)
        _sync_state.update(at=now, dsn=dsn, registry=id(registry))
        return
    registry.replace_namespace(CATALOG_PREFIX, descriptors)
    _sync_state.update(at=now, dsn=dsn, registry=id(registry))


__all__ = [
    "CATALOG_PREFIX", "CatalogError", "RefreshReport", "apply_refresh", "catalog_name",
    "derived_level", "invalidate_catalog", "label_from_annotations", "list_servers",
    "parse_aegis_tool", "parse_gateway_tool", "refresh_catalog", "registry_descriptors",
    "set_allow_tools", "set_tool_override", "sync_registry", "tool_view",
]
