"""Skill catalog — every published skill the caller can see, by functional category, with
what it reads/writes, whether the CALLER can use it and why not (spec skill-catalog-api).

Harness component: **Tool** (what the platform can do, one read projection) with the
**Governance** facts applied per person. A READ projection only: no table of its own, no
column added; every fact is derived on read from rows that already exist:

* the skill set — ``skills`` (published) under ``skills.rows.visibility_scope``, the SAME
  predicate ``GET /skills`` uses (R-1), + the running ``skill_versions.spec_json``;
* the category — the skill type's ``category`` (``skill_types``), labels from
  ``skill_types.category_labels`` (R-2);
* the tools a skill calls — ``registry.mcp_tool_refs(spec)`` (the registry's own reading);
* the source of a system — the tenant's ``mcp_servers`` row (``transport='aegis'`` ⇒ aegis,
  ``zone='external'`` ⇒ external MCP, else internal MCP); no row ⇒ the endpoint registry's
  zone when it has one, else ``unknown`` (R-3);
* why a skill is not usable by THIS person (R-4): the tenant has no row for the system, the
  system is disabled, its endpoint does not resolve here (``mcp_run_readiness.
  server_connected``), the tool is absent / disabled / outside ``allow_tools``
  (``mcp_policy`` reading), the person's roles miss ``allowed_roles``
  (``mcp_access.principal_may_use``), or a ``runner_pat`` system has no live PAT of the
  person (``mcp_person_pat.person_credential``). Each blocker names who resolves it;
* the systems (R-5) — every system a visible skill calls, plus every system the endpoint
  registry knows for this environment that the tenant has not connected.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..skill_types import CATEGORIES, get_category
from ..skill_types.category_labels import get_category_label
from ..skills.rows import USABLE_STATUSES, visibility_scope
from .registry import mcp_tool_refs

SOURCES: tuple[str, ...] = ("general", "aegis", "internal_mcp", "external_mcp", "mixed",
                            "unknown")
#: blocker code → who resolves it (``owner``) — the vocabulary of R-4
BLOCKERS: dict[str, str] = {
    "system_not_in_tenant": "admin", "system_disabled": "admin",
    "endpoint_not_ready": "mcp_team", "tool_missing": "mcp_team",
    "tool_disabled": "admin", "tool_not_allowed": "admin", "role_denied": "admin",
    "credential_missing": "user", "skill_type_unknown": "agentos",
}
#: the one token strategy that presents the CALLER's own PAT (``mcp_person_pat`` R-11);
#: every other strategy uses an SSO session, a service identity, or someone else's
#: credential at run time — not something the caller can register for this skill.
CALLER_PAT_STRATEGY = "runner_pat"
#: label of the group of skills whose type the code registry does not know (AD-4)
_UNKNOWN_TYPE_LABEL = {"vi": "Loại kỹ năng chưa đăng ký", "en": "Unregistered skill type"}

_SKILL_SQL = """
    SELECT s.id, s.skill_type, s.name, s.description, s.owner_sub, s.visibility,
           sv.version, sv.spec_json
      FROM skills s
      LEFT JOIN skill_versions sv ON sv.id = s.current_version_id
     WHERE {scope} AND s.status = ANY(%s)
     ORDER BY s.id
"""
_SERVER_SQL = """
    SELECT server_key, display_name, enabled, transport, zone, token_strategy, allow_tools,
           allowed_roles, credential_system
      FROM mcp_servers WHERE tenant_id = %s
"""
_TOOL_SQL = """
    SELECT server_key, tool_name, enabled, effects, delegation_level, annotations
      FROM mcp_server_tools WHERE tenant_id = %s
"""


def _rows(conn: Any, sql: str, params: Iterable[Any]) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, list(params))
        return [dict(r) for r in cur.fetchall()]


def _blocker(code: str, message: str, server_key: str | None = None) -> dict[str, Any]:
    return {"code": code, "owner": BLOCKERS[code], "server_key": server_key,
            "message": message}


class _Systems:
    """The tenant's systems and the per-person facts about them, read once per request."""

    def __init__(self, conn: Any, principal: Any, tenant_id: str) -> None:
        self.conn, self.principal, self.tenant_id = conn, principal, tenant_id
        self.servers = {r["server_key"]: r for r in _rows(conn, _SERVER_SQL, [tenant_id])}
        self.tools = {(r["server_key"], r["tool_name"]): r
                      for r in _rows(conn, _TOOL_SQL, [tenant_id])}
        self.environment, self.endpoints = _endpoints(conn)
        self._reach: dict[str, bool] = {}
        self._pat: dict[str, bool] = {}

    def name(self, key: str) -> str:
        return str((self.servers.get(key) or {}).get("display_name") or key)

    def source(self, key: str) -> str:
        row = self.servers.get(key)
        if row is not None:
            if row.get("transport") == "aegis":
                return "aegis"
            return "external_mcp" if row.get("zone") == "external" else "internal_mcp"
        zone = (self.endpoints.get(key) or {}).get("zone")
        return {"external": "external_mcp", "internal": "internal_mcp"}.get(zone, "unknown")

    def reachable(self, key: str) -> bool:
        if key not in self._reach:
            from ..tools.mcp_run_readiness import server_connected

            self._reach[key] = bool(server_connected(self.conn, tenant_id=self.tenant_id,
                                                     server_key=key))
        return self._reach[key]

    def credential(self, key: str) -> str:
        """``ok`` | ``missing`` | ``not_needed`` — the CALLER's own PAT for ``key``."""
        row = self.servers.get(key)
        if row is None or row.get("token_strategy") != CALLER_PAT_STRATEGY:
            return "not_needed"
        if key not in self._pat:
            # the run-time order of ``mcp_person_pat.person_identity``: the person's PAT in
            # this tenant, else their HOME-tenant PAT under a live cross-tenant grant
            from ..tools.mcp_person_pat import person_credential
            from ..tools.mcp_person_pat_home import home_ready

            person = str(getattr(self.principal, "username", "") or "")
            system = str(row.get("credential_system") or key)
            self._pat[key] = bool(person) and (
                person_credential(self.conn, tenant_id=self.tenant_id, person=person,
                                  server_key=key, system=system) is not None
                or home_ready(self.conn, tenant_id=self.tenant_id, person=person,
                              server_key=key, system=system, consent=None))
        return "ok" if self._pat[key] else "missing"

    def blockers(self, key: str, tool: str) -> list[dict[str, Any]]:
        """Why THIS person cannot call ``key/tool``, most fundamental first."""
        from ..tools.mcp_access import principal_may_use

        name, row = self.name(key), self.servers.get(key)
        if row is None:
            return [_blocker("system_not_in_tenant", f"Tenant chưa nối hệ thống {name}.", key)]
        if not row.get("enabled"):
            return [_blocker("system_disabled", f"Hệ thống {name} đang tắt ở tenant.", key)]
        out = []
        if not self.reachable(key):
            out.append(_blocker("endpoint_not_ready",
                                f"{name} chưa có địa chỉ dùng được ở môi trường này.", key))
        trow = self.tools.get((key, tool))
        allow = row.get("allow_tools")
        if trow is None:
            out.append(_blocker("tool_missing", f"{name} chưa có công cụ {tool}.", key))
        elif not trow.get("enabled"):
            out.append(_blocker("tool_disabled", f"Công cụ {tool} của {name} đang tắt.", key))
        elif allow is not None and (not isinstance(allow, list) or tool not in allow):
            # ``mcp_policy._check_allow_tools``: NULL = not narrowed; anything but a JSON
            # array (a malformed policy) denies — never a substring match on a string
            out.append(_blocker("tool_not_allowed",
                                f"Tenant không cho dùng công cụ {tool} của {name}.", key))
        if not principal_may_use(self.principal, row.get("allowed_roles")):
            out.append(_blocker("role_denied", f"Vai trò của bạn chưa được dùng {name}.", key))
        if self.credential(key) == "missing":
            out.append(_blocker("credential_missing",
                                f"Bạn chưa có PAT cho {name}: thêm ở Kết nối của tôi.", key))
        return out


def _endpoints(conn: Any) -> tuple[str | None, dict[str, dict]]:
    """``(environment, server_key → its row for that environment)``; the registry is
    optional (no table, or no environment setting ⇒ nothing known, never a guess)."""
    from services.api.config_integrations import get_platform_environment

    try:
        env = get_platform_environment()
    except ValueError:
        return None, {}
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('mcp_endpoints') AS t")
        if not (cur.fetchone() or {}).get("t"):
            return env, {}
    from ..tools.mcp_endpoints import list_endpoints

    return env, {r["server_key"]: r for r in list_endpoints(conn) if r["environment"] == env}


def _effects(tools: list[dict]) -> str:
    seen = {t["effects"] for t in tools}
    if "write" in seen:
        return "write"
    if None in seen:
        return "unknown"
    return "read" if seen else "none"


def _level(trow: dict) -> str | None:
    """The level the run gate applies (``mcp_policy.effective_level``: a destructive write
    never below L3), not the raw declared column; no tool row ⇒ ``None``."""
    if not trow:
        return None
    from ..tools.mcp_catalog_levels import is_destructive
    from ..tools.mcp_policy import effective_level

    return effective_level(trow.get("delegation_level"), effects=str(trow.get("effects")),
                           destructive=is_destructive(trow.get("annotations")))


def _category(skill_type: str) -> str | None:
    """The type's category; a type the registry does not know ⇒ ``None`` (the skill is
    still listed, with a ``skill_type_unknown`` blocker — visible, never dropped)."""
    try:
        return get_category(skill_type)
    except KeyError:
        return None


def _skill(row: dict, systems: _Systems) -> dict[str, Any]:
    spec = row.get("spec_json") or {}
    tools, blockers, sources = [], [], set()
    for key, tool in mcp_tool_refs(spec):
        trow = systems.tools.get((key, tool)) or {}
        tools.append({"server_key": key, "tool": tool, "effects": trow.get("effects"),
                      "delegation_level": _level(trow)})
        sources.add(systems.source(key))
        blockers += [b for b in systems.blockers(key, tool) if b not in blockers]
    category = _category(str(row["skill_type"]))
    if category is None:
        blockers.append(_blocker("skill_type_unknown",
                                 f"Loại kỹ năng {row['skill_type']} chưa đăng ký."))
    source = ("general" if not sources else
              sources.pop() if len(sources) == 1 else "mixed")
    return {
        "skill_id": row["id"], "library_id": str(spec.get("skill_id") or row["id"]),
        "version": row.get("version"), "name": row["name"],
        "mission": str(spec.get("mission") or row.get("description") or ""),
        "skill_type": row["skill_type"], "category": category, "source": source,
        "effects": _effects(tools), "visibility": row["visibility"],
        "inputs": [{"name": str(i["name"]), "type": str(i.get("type") or "text"),
                    "required": bool(i.get("required", False)),
                    "description": str(i.get("description") or "")}
                   for i in spec.get("inputs") or [] if isinstance(i, dict) and i.get("name")],
        "outputs": [{"name": str(o["name"]), "type": str(o.get("type") or "text")}
                    for o in spec.get("outputs") or [] if isinstance(o, dict) and o.get("name")],
        "tools": tools, "usable": not blockers, "blockers": blockers,
    }


def _matches(item: dict, *, category: str | None, source: str | None, q: str | None,
             usable: bool | None) -> bool:
    if category and item["category"] != category:
        return False
    if source and item["source"] != source:
        return False
    if usable is not None and item["usable"] is not usable:
        return False
    if q:
        hay = " ".join([item["skill_id"], item["library_id"], item["name"], item["mission"],
                        *(f"{t['server_key']} {t['tool']}" for t in item["tools"])])
        return q.casefold() in hay.casefold()
    return True


def _system_rows(systems: _Systems, items: list[dict]) -> list[dict[str, Any]]:
    used: dict[str, int] = {}
    for item in items:
        for key in {t["server_key"] for t in item["tools"]}:
            used[key] = used.get(key, 0) + 1
    keys = set(used) | {k for k in systems.endpoints if k not in systems.servers}
    out = []
    for key in sorted(keys):
        row = systems.servers.get(key)
        status = ("not_in_tenant" if row is None else
                  "connected" if row.get("enabled") else "disabled")
        out.append({
            "server_key": key, "display_name": systems.name(key),
            "source": systems.source(key), "tenant_status": status,
            "reachable": bool(row is not None and systems.reachable(key)),
            "endpoint_status": (systems.endpoints.get(key) or {}).get("status") or "none",
            "your_credential": systems.credential(key), "skills": used.get(key, 0),
        })
    return out


def build_catalog(conn: Any, principal: Any, *, tenant_id: str, locale: str = "vi",
                  category: str | None = None, source: str | None = None,
                  q: str | None = None, usable: bool | None = None) -> dict[str, Any]:
    """The catalog ``principal`` sees in ``tenant_id`` (spec skill-catalog-api R-1…R-5)."""
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}; one of {list(CATEGORIES)}")
    if source is not None and source not in SOURCES:
        raise ValueError(f"unknown source {source!r}; one of {list(SOURCES)}")
    scope, params = visibility_scope(tenant_id, str(getattr(principal, "username", "") or ""),
                                     is_admin=bool(getattr(principal, "is_admin", False)))
    rows = _rows(conn, _SKILL_SQL.format(scope=scope), [*params, list(USABLE_STATUSES)])
    systems = _Systems(conn, principal, tenant_id)
    items = [_skill(r, systems) for r in rows]
    shown = [i for i in items if _matches(i, category=category, source=source, q=q,
                                          usable=usable)]
    order = {c: n for n, c in enumerate(CATEGORIES)}
    groups: dict[Any, list[dict]] = {}
    for item in shown:
        groups.setdefault(item["category"], []).append(item)
    categories = [
        {"category": cat,
         "label": get_category_label(cat, locale) if cat else _UNKNOWN_TYPE_LABEL.get(
             locale, _UNKNOWN_TYPE_LABEL["vi"]),
         "skills": groups[cat]}
        for cat in sorted(groups, key=lambda c: order.get(c, len(order)))
    ]
    return {"tenant_id": tenant_id, "environment": systems.environment,
            "categories": categories, "systems": _system_rows(systems, items)}


__all__ = ["BLOCKERS", "CALLER_PAT_STRATEGY", "SOURCES", "build_catalog"]
