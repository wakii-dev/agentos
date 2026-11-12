"""Capability Registry — a READ projection over the source tables (spec R-1, R-5, T-4).

Harness component: **Tool** (what the platform can do, through one registry) with the
**Governance** filter applied first. There is NO second, hand-edited capability
table: every item is derived on read from the rows the factory / Portal already write

* ``workflow`` — ``workflows`` (published, not ephemeral) + its running
  ``workflow_versions`` row (``current_version_id``, else the row of ``workflows.version``);
* ``worker``   — ``workers`` that own at least one listed workflow;
* ``skill``    — ``skills`` (published) + the current ``skill_versions.spec_json``;
* ``tool``     — ``mcp_server_tools`` (+ its ``mcp_servers`` row) that a listed skill
  definition actually calls.

**Deny-by-default, one permission rule.** The visible set starts from
``intent.context.allowed_labels`` — the SAME function the router uses — so a workflow
the caller may not be routed to is not listed either: a ``workflow:<id>`` item exists
only if that label is allowed. Skills are listed per ROW with the same
visibility predicate ``allowed_labels`` applies (its label is per skill TYPE, which
alone would expose another owner's personal skill of the same type). Workers and tools
are never listed on their own: only through a visible workflow / skill. Everything is
tenant-scoped (``tenant_id = %s``); a shared (``ho_shared``) definition shows as one
``definition_ref`` with its ``instances`` — within the caller's tenant only.
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from ..intent import context as intent_context

KINDS: tuple[str, ...] = ("workflow", "worker", "skill", "tool")

_WORKFLOW_SQL = """
    SELECT w.id, w.tenant_id, w.name, w.description, w.status, w.version,
           w.owner_sub, w.created_by, w.worker_id, w.visibility, w.definition_json,
           wv.id AS version_id, wv.version AS version_label, wv.definition_hash
    FROM workflows w
    LEFT JOIN LATERAL (
        SELECT v.id, v.version, v.definition_hash FROM workflow_versions v
        WHERE v.workflow_id = w.id
          AND (v.id = w.current_version_id OR v.version = w.version)
        ORDER BY (v.id IS NOT DISTINCT FROM w.current_version_id) DESC,
                 v.published_at DESC
        LIMIT 1) wv ON TRUE
    WHERE w.tenant_id = %(tenant)s AND w.status = 'published' AND NOT w.ephemeral
      AND w.id = ANY(%(ids)s::text[])
    ORDER BY w.id
"""

_WORKER_SQL = """
    SELECT worker_id, tenant_id, display_name, description, owner_sub, status,
           visibility, config_json
    FROM workers WHERE tenant_id = %(tenant)s AND worker_id = ANY(%(ids)s::text[])
    ORDER BY worker_id
"""

#: Row-level twin of ``context._SKILL_SQL`` (same constants, same predicate).
_SKILL_SQL = """
    SELECT s.id, s.tenant_id, s.skill_type, s.name, s.description, s.owner_sub,
           s.status, s.visibility, sv.version, sv.spec_json, sv.definition_hash
    FROM skills s
    LEFT JOIN skill_versions sv ON sv.id = s.current_version_id
    WHERE s.tenant_id = %(tenant)s AND s.status = %(status)s
      AND (s.visibility = ANY(%(shared)s::text[]) OR s.owner_sub = %(sub)s)
      AND s.skill_type = ANY(%(types)s::text[])
    ORDER BY s.id
"""

_TOOL_SQL = """
    SELECT t.server_key, t.tool_name, t.description, t.effects, t.delegation_level,
           t.input_schema, t.schema_hash, s.allow_tools
    FROM mcp_server_tools t
    JOIN mcp_servers s ON s.tenant_id = t.tenant_id AND s.server_key = t.server_key
    WHERE t.tenant_id = %(tenant)s AND t.enabled AND s.enabled
      AND (t.server_key || '/' || t.tool_name) = ANY(%(refs)s::text[])
    ORDER BY t.server_key, t.tool_name
"""


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def first_sentence(text: Any) -> str:
    """The one-line purpose (same cut the generated intent examples use)."""
    from ..intent.examples import _first_sentence  # noqa: PLC2701 — one cut, not two

    return _first_sentence(str(text or ""))


def typed_inputs(inputs: Any) -> list[dict[str, Any]]:
    """``definition.inputs`` / ``spec.inputs`` → ``[{name, type, required}]``."""
    out = []
    for item in inputs or []:
        if isinstance(item, dict) and item.get("name"):
            out.append({"name": str(item["name"]), "type": str(item.get("type") or "text"),
                        "required": bool(item.get("required", False))})
    return out


def mcp_tool_refs(spec: Any) -> list[tuple[str, str]]:
    """``(server, tool)`` pairs an op-chain calls (``ai.mcp_step.is_mcp_op``); an op that
    chooses them at run time lists every pair of its ``allowed_targets``."""
    from ..ai.mcp_step import is_mcp_op
    from ..tools.mcp_targets import call_targets

    refs = []
    for op in (spec or {}).get("operations") or []:
        if is_mcp_op(op):
            refs += [(s, t) for s, t in call_targets(op.get("params") or {}) if s and t]
    return sorted(set(refs))


def definition_tool_refs(definition: Any) -> list[tuple[str, str]]:
    """Every MCP tool an embedded skill spec of a workflow definition calls."""
    refs: set[tuple[str, str]] = set()
    for step in (definition or {}).get("steps") or []:
        spec = ((step or {}).get("config") or {}).get("skill_spec") if isinstance(step, dict) \
            else None
        refs.update(mcp_tool_refs(spec))
    return sorted(refs)


def running_version(row: dict) -> dict[str, str]:
    """``{ref, version_hash, source}`` of the version a published workflow runs."""
    if row.get("version_id"):
        return {"ref": f"{row['id']}@{row['version_label']}",
                "version_hash": str(row["definition_hash"] or ""), "source": "version"}
    from ..workflow_versions._common import definition_hash

    return {"ref": f"{row['id']}@{row['version']}",
            "version_hash": definition_hash(row.get("definition_json") or {}),
            "source": "row"}


def published_workflows(conn: Any, *, tenant_id: str,
                        workflow_ids: Sequence[str]) -> list[dict]:
    """The published rows (with their running version) among ``workflow_ids``."""
    if not workflow_ids:
        return []
    return _rows(conn, _WORKFLOW_SQL, {"tenant": tenant_id, "ids": list(workflow_ids)})


def all_published_workflow_ids(conn: Any, *, tenant_id: str) -> list[str]:
    """Every published, non-ephemeral workflow of the tenant (admin / backfill use)."""
    return [str(r["id"]) for r in _rows(
        conn, "SELECT id FROM workflows WHERE tenant_id = %(tenant)s AND status = "
              "'published' AND NOT ephemeral ORDER BY id", {"tenant": tenant_id})]


def _definition_ref(pack_ref: Any, key: str, fallback: str) -> str:
    if isinstance(pack_ref, dict) and pack_ref.get("pack_id") and pack_ref.get(key):
        return f"pack:{pack_ref['pack_id']}/{pack_ref[key]}"
    return fallback


def _workflow_item(row: dict) -> dict[str, Any]:
    definition = row.get("definition_json") or {}
    version = running_version(row)
    return {
        "kind": "workflow", "id": row["id"], "label": f"workflow:{row['id']}",
        "ref": version["ref"], "version_hash": version["version_hash"],
        "tenant_id": row["tenant_id"], "name": row["name"],
        "purpose": first_sentence(row.get("description")),
        "inputs": typed_inputs(definition.get("inputs")),
        "owner_sub": row.get("owner_sub") or row.get("created_by") or "",
        "status": row["status"], "visibility": row["visibility"],
        "worker_id": row.get("worker_id"),
        "tools": [f"{s}/{t}" for s, t in definition_tool_refs(definition)],
        "definition_ref": _definition_ref(definition.get("_pack_ref"), "workflow_id",
                                          row["id"]),
    }


def _skill_item(row: dict) -> dict[str, Any]:
    spec = row.get("spec_json") or {}
    return {
        "kind": "skill", "id": row["id"], "label": f"skill:{row['skill_type']}",
        "ref": f"{row['id']}@{row.get('version') or '-'}",
        "version_hash": str(row.get("definition_hash") or ""),
        "tenant_id": row["tenant_id"], "name": row["name"],
        "purpose": first_sentence(row.get("description") or spec.get("mission")),
        "inputs": typed_inputs(spec.get("inputs")), "owner_sub": row.get("owner_sub") or "",
        "status": row["status"], "visibility": row["visibility"],
        "tools": [f"{s}/{t}" for s, t in mcp_tool_refs(spec)],
        "definition_ref": str(spec.get("skill_id") or row["id"]),
    }


def _worker_item(row: dict, workflows: list[dict]) -> dict[str, Any]:
    labels = sorted(w["label"] for w in workflows if w.get("worker_id") == row["worker_id"])
    pack_ref = (row.get("config_json") or {}).get("pack_ref")
    return {
        "kind": "worker", "id": row["worker_id"], "label": None, "ref": row["worker_id"],
        "version_hash": "", "tenant_id": row["tenant_id"], "name": row["display_name"],
        "purpose": first_sentence(row.get("description")), "inputs": [],
        "owner_sub": row.get("owner_sub") or "", "status": row["status"],
        "visibility": row["visibility"], "workflows": labels,
        "definition_ref": _definition_ref(pack_ref, "worker_id", row["worker_id"]),
    }


def _tool_allowed(row: dict) -> bool:
    allow = row.get("allow_tools")
    return allow is None or row["tool_name"] in allow


def _tool_item(row: dict, tenant_id: str) -> dict[str, Any]:
    ref = f"{row['server_key']}/{row['tool_name']}"
    return {
        "kind": "tool", "id": ref, "label": None, "ref": ref,
        "version_hash": str(row.get("schema_hash") or ""), "tenant_id": tenant_id,
        "name": row["tool_name"], "purpose": first_sentence(row.get("description")),
        "inputs": [{"name": k, "type": str((v or {}).get("type") or "any"),
                    "required": k in ((row.get("input_schema") or {}).get("required") or [])}
                   for k, v in sorted(((row.get("input_schema") or {}).get("properties")
                                       or {}).items())],
        "owner_sub": "", "status": "enabled", "effects": row["effects"],
        "delegation_level": row["delegation_level"], "definition_ref": ref,
    }


def _with_instances(items: list[dict]) -> list[dict]:
    """``instances`` = the visible rows sharing a ``definition_ref`` (R-5)."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in items:
        groups.setdefault((item["kind"], item["definition_ref"]), []).append(item)
    for item in items:
        peers = groups[(item["kind"], item["definition_ref"])]
        item["instances"] = [{"tenant_id": p["tenant_id"], "id": p["id"]} for p in peers]
    return items


def list_capabilities(conn: Any, principal: Any, *, tenant_id: str,
                      kinds: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """The registry items ``principal`` may see in ``tenant_id`` (deny-by-default)."""
    wanted = set(kinds or KINDS)
    unknown = wanted - set(KINDS)
    if unknown:
        raise ValueError(f"unknown capability kinds {sorted(unknown)}")
    allowed = intent_context.allowed_labels(conn, principal, tenant_id=tenant_id,
                                            include_tools=False)
    wf_ids = [label.split(":", 1)[1] for label in allowed.labels
              if label.startswith("workflow:")]
    workflows = [_workflow_item(r) for r in
                 published_workflows(conn, tenant_id=tenant_id, workflow_ids=wf_ids)]
    skill_types = [label.split(":", 1)[1] for label in allowed.labels
                   if label.startswith("skill:")]
    skills: list[dict] = []
    if skill_types and wanted & {"skill", "tool"}:
        skills = [_skill_item(r) for r in _rows(conn, _SKILL_SQL, {
            "tenant": tenant_id, "status": intent_context._RUNNABLE_STATUS,
            "shared": list(intent_context._SHARED_VISIBILITY),
            "sub": str(getattr(principal, "username", "") or ""), "types": skill_types})]
    out: list[dict] = []
    if "workflow" in wanted:
        out += workflows
    if "worker" in wanted:
        owner_ids = sorted({w["worker_id"] for w in workflows if w.get("worker_id")})
        if owner_ids:
            out += [_worker_item(r, workflows) for r in _rows(
                conn, _WORKER_SQL, {"tenant": tenant_id, "ids": owner_ids})]
    if "skill" in wanted:
        out += skills
    if "tool" in wanted:
        refs = sorted({t for item in skills + workflows for t in item["tools"]})
        if refs:
            out += [_tool_item(r, tenant_id) for r in _rows(
                conn, _TOOL_SQL, {"tenant": tenant_id, "refs": refs}) if _tool_allowed(r)]
    return _with_instances(out)


__all__ = [
    "KINDS", "all_published_workflow_ids", "definition_tool_refs", "first_sentence",
    "list_capabilities", "mcp_tool_refs", "published_workflows", "running_version",
    "typed_inputs",
]
