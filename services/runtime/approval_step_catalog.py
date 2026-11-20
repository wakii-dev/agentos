"""The admin catalog of approval steps — "Tự duyệt" on ``/admin/auto-approval`` (spec
approval-policy-admin R-9, R-11).

Generated, never authored: every approval step of the CURRENT version of every
``published`` (non-ephemeral) workflow, grouped digital worker → flow (``flow_key``, one
flow per pack workflow across tenants) → step, with per tenant: the installed instance,
whose credential each gated write acts with (``usage_strategies`` →
``approval_preview.actor_kind``), whether a mode can use the admin's own PAT, and the live
policy (``approval_step_policy``) with ``stale`` = the step changed since it was saved
(or is gone). A policy on a step that no longer exists is listed as its own step with
``refusal = not_an_approval_step``. Read-only: a GET never writes (AD-3).
"""
from __future__ import annotations

import json
from typing import Any

from . import approval_auto_rules as shared
from . import approval_step_policy as policy

_INSTANCES_SQL = """
SELECT w.id AS workflow_id, w.tenant_id, w.name AS workflow_name, w.worker_id,
       wv.version, wv.definition_json,
       k.display_name AS worker_name, k.config_json -> 'pack_ref' ->> 'worker_id' AS worker_ref
  FROM workflows w
  JOIN workflow_versions wv ON wv.id = w.current_version_id
  LEFT JOIN workers k ON k.worker_id = w.worker_id
 WHERE w.status = 'published' AND w.ephemeral = FALSE
 ORDER BY w.id
"""


def _rows(conn, sql: str, params: tuple = ()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _stamp(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def instances(conn, *, flow_key: str | None = None) -> list[dict]:
    """Every published instance (``flow_key``, ``definition`` resolved), optionally of one
    flow. One row per (tenant, workflow)."""
    out = []
    for row in _rows(conn, _INSTANCES_SQL):
        definition = _json(row.pop("definition_json")) or {}
        key = policy.flow_key_of(str(row["workflow_id"]), definition)
        if flow_key is None or key == flow_key:
            out.append({**row, "tenant_id": str(row.get("tenant_id") or ""),
                        "definition": definition if isinstance(definition, dict) else {},
                        "flow_key": key})
    return out


def _servers(conn, tenant_ids: list[str]) -> dict[tuple[str, str], dict]:
    from .tools.mcp_schema_ddl import TABLE_SERVERS

    if not tenant_ids:
        return {}
    rows = _rows(conn, f"SELECT tenant_id, server_key, display_name, delegation_level "
                       f"FROM {TABLE_SERVERS} WHERE tenant_id = ANY(%s)", (tenant_ids,))
    return {(str(r["tenant_id"]), str(r["server_key"])): r for r in rows}


def _writes(definition: dict, step_id: str, servers: dict, tenant_id: str) -> list[dict]:
    titles = {str(s.get("id")): s.get("title") for s in definition.get("steps") or []
              if isinstance(s, dict)}
    out = []
    for w in policy.gated_writes(definition, step_id):
        base = w["usage_id"].split("[", 1)[0]
        server = servers.get((tenant_id, w["server_key"])) or {}
        out.append({"step_id": base, "title": titles.get(base) or base,
                    "server_key": w["server_key"],
                    "server_name": server.get("display_name") or w["server_key"],
                    "skill_id": w["skill_id"], "level": server.get("delegation_level")})
    return out


def _policy_view(row: dict | None, fingerprint: str | None) -> dict | None:
    if not row:
        return None
    return {"id": row["id"], "mode": row["mode"], "fallback": row.get("fallback"),
            "initiator_may_decide": bool(row.get("initiator_may_decide")),
            "status": row["status"], "status_reason": row.get("status_reason"),
            "set_by": row["set_by"], "set_at": _stamp(row.get("set_at")),
            "stale": fingerprint is None or fingerprint != row["step_fingerprint"]}


def _tenant_view(conn, inst: dict, step_id: str, live: dict) -> dict:
    from .tools.approval_preview import actor_kind
    from .tools.mcp_credentials_resolve import usage_strategies

    definition, tenant = inst["definition"], inst["tenant_id"]
    strategies = usage_strategies(conn, tenant_id=tenant, workflow_id=inst["workflow_id"])
    servers = sorted({w["server_key"] for w in policy.gated_writes(definition, step_id)})
    pat = shared._approver_pat_servers(conn, tenant_id=tenant,
                                       workflow_id=inst["workflow_id"], definition=definition,
                                       step_id=step_id)
    return {"tenant_id": tenant, "workflow_id": inst["workflow_id"],
            "version": inst.get("version"),
            "writes_as": [{"server_key": s, "actor_kind": actor_kind(strategies.get(s))}
                          for s in servers],
            "uses_admin_pat": bool(pat),
            "policy": _policy_view(live.get((tenant, inst["flow_key"], step_id)),
                                   policy.step_fingerprint(definition, step_id))}


def _step_ids(insts: list[dict], live: dict, flow_key: str) -> list[str]:
    """The flow's approval steps (reference instance order) + steps only a policy names."""
    ids: list[str] = []
    for inst in insts:
        for step in shared.approval_steps(inst["definition"]):
            if str(step.get("id")) not in ids:
                ids.append(str(step.get("id")))
    orphans = sorted({k[2] for k in live if k[1] == flow_key and k[2] not in ids})
    return ids + orphans


def _step(conn, insts: list[dict], step_id: str, live: dict, servers: dict) -> dict:
    ref = next((i for i in insts if any(str(s.get("id")) == step_id
                                        for s in shared.approval_steps(i["definition"]))),
               insts[0])
    definition = ref["definition"]
    card = next((s for s in shared.approval_steps(definition)
                 if str(s.get("id")) == step_id), {})
    refusal = shared.step_refusal(definition, step_id)
    return {"step_id": step_id, "title": card.get("title") or step_id,
            "meaning": (card.get("payload") or {}).get("approver_hint") or "",
            "eligible": refusal is None, "refusal": refusal,
            "writes": _writes(definition, step_id, servers, ref["tenant_id"]),
            "tenants": [_tenant_view(conn, i, step_id, live) for i in insts]}


def _live(conn, insts: list[dict]) -> dict[tuple[str, str, str], dict]:
    rows = policy.live_policies(conn, tenant_ids={i["tenant_id"] for i in insts})
    return {(str(r["tenant_id"]), str(r["flow_key"]), str(r["step_id"])): r for r in rows}


def step_view(conn, *, flow_key: str, step_id: str) -> dict | None:
    """One element of ``steps[]`` (the PUT response), else ``None`` (flow not installed)."""
    insts = instances(conn, flow_key=flow_key)
    if not insts:
        return None
    servers = _servers(conn, sorted({i["tenant_id"] for i in insts}))
    return _step(conn, insts, step_id, _live(conn, insts), servers)


def catalog(store: Any) -> dict:
    """``{workers: [{worker_key, name, flows: [{flow_key, name, steps: [...]}]}]}``."""
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        insts = instances(conn)
        live = _live(conn, insts)
        servers = _servers(conn, sorted({i["tenant_id"] for i in insts}))
        flows: dict[str, list[dict]] = {}
        for inst in insts:
            flows.setdefault(inst["flow_key"], []).append(inst)
        workers: dict[str, dict] = {}
        for key, group in sorted(flows.items()):
            group.sort(key=lambda i: i["tenant_id"])
            steps = [_step(conn, group, sid, live, servers)
                     for sid in _step_ids(group, live, key)]
            if not steps:
                continue
            head = group[0]
            wkey = str(head.get("worker_ref") or head.get("worker_id") or "")
            worker = workers.setdefault(wkey, {"worker_key": wkey,
                                               "name": head.get("worker_name") or wkey,
                                               "flows": []})
            worker["flows"].append({"flow_key": key,
                                    "name": head.get("workflow_name") or key,
                                    "steps": steps})
    return {"workers": [workers[k] for k in sorted(workers)]}


__all__ = ["catalog", "instances", "step_view"]
