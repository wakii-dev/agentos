"""Which MCP tools a tenant may be OFFERED, and the check that a chosen one is among
them (spec mcp-enablement R-4, R-7).

Harness mapping (rules §0):

* **Context** — Dạy việc and the chat gateway ground a proposal on the tool's NAME,
  DESCRIPTION and INPUT SCHEMA, read from the ONE catalog (``binding.tool_catalog()``,
  where ``mcp_catalog_sync`` projects every tool as ``mcp:<server>.<tool>``). There is
  no second list: this module only FILTERS that catalog.
* **Validation** — :func:`check_tool_choice` is deterministic and fail-closed. A model
  may name any string; only a name that is in the tenant's allowed set AND sits on the
  right side (a read source reads, a write step writes) becomes a step.

The tenant's allowed set is the catalog intersected with ``mcp_policy.resolve_tool_policy``
— the SAME read door ``mcp_call`` enforces at run time (``mcp_server_tools`` enabled ∩
``mcp_servers.allow_tools``). So what Dạy việc proposes and what the run may call cannot
disagree: an admin narrowing ``allow_tools`` removes the tool from both at once. The
``effects`` / level shown come from that resolution (the tenant's EFFECTIVE label, admin
overrides included), never from the platform-wide registry merge.

Argument binding (:func:`bind_arguments`) is deterministic too: a value the analysis
supplied is kept only for a property the schema declares and only as a literal; every
other required property becomes a run input (``{{runtime.<arg>}}``, which ``mcp_step``
turns into ``${<arg>}`` and the run form asks for). A property whose schema carries
``"x-agentos-bind": "initiator"`` is the person the run acts for and binds to
``${initiator}`` — declared by the tool (data), never inferred from a property name.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

logger = logging.getLogger("agentos.runtime.ai.mcp_tool_choice")

#: Catalog namespace of MCP tools (``mcp_catalog_sync.CATALOG_PREFIX``).
CATALOG_PREFIX = "mcp:"
#: JSON-schema vendor keyword: "fill this argument with ``${initiator}``".
BIND_KEYWORD = "x-agentos-bind"
BIND_INITIATOR = "initiator"
INITIATOR_REF = "${initiator}"

#: Stable refusal codes (message prefixes).
ERR_TOOL_NOT_ALLOWED = "ERR_MCP_TOOL_NOT_ALLOWED"
ERR_TOOL_SIDE = "ERR_MCP_TOOL_SIDE"
#: The tool's server is limited to roles the principal does not hold (R-11).
ERR_TOOL_ROLE = "ERR_MCP_TOOL_ROLE"

_NAME_RE = re.compile(r"^mcp:([a-z][a-z0-9-]{0,62})\.([A-Za-z0-9][A-Za-z0-9_.-]{0,127})$")
#: Template markers the engine substitutes. A model-supplied argument value carrying
#: one is NOT a literal — it could read any run variable — so it is never kept.
_TEMPLATE_MARKERS = ("${", "{{")

#: ``(server, tool)`` → the tenant's resolved policy, or raise ``McpPolicyDenied``.
PolicyResolver = Callable[[str, str], Any]


class ToolChoiceError(ValueError):
    """A proposed tool that may not become a step. ``code`` ∈ the ``ERR_MCP_TOOL_*`` set."""

    def __init__(self, code: str, message: str, *, roles: Iterable[str] = ()) -> None:
        self.code = code
        #: ``ERR_MCP_TOOL_ROLE``: the roles the server is limited to (the refusal names them).
        self.roles = tuple(roles)
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class McpToolView:
    """One tool the tenant may use, as Dạy việc and chat see it."""

    name: str
    server: str
    tool: str
    description: str
    effects: str
    delegation_level: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    #: The tenant's resolved ``destructiveHint`` (absent ⇒ ``True``, strict).
    destructive: bool = True
    #: The catalog's output schema — its ``title``s label the chat reply.
    output_schema: dict[str, Any] = field(default_factory=dict)
    #: The server's ``mcp_servers.allowed_roles`` (``None`` = open), judged by
    #: ``tools/mcp_access.tool_allowed`` (kb-chat-intent-access R-11).
    allowed_roles: tuple[str, ...] | None = None

    @property
    def needs_approval(self) -> bool:
        """THE rule of ``tools/mcp_gate`` (ADR-0096): a human approval step only at an
        effective L3+ (``mcp_policy.effective_level`` → ``requires_approval``)."""
        from ..tools.mcp_policy import effective_level, requires_approval

        return requires_approval(effective_level(
            self.delegation_level, effects=self.effects, destructive=self.destructive))

    def gate_entry(self) -> dict[str, Any]:
        """This view as a ``mcp_gate.ToolLookup`` entry (same keys ``db_tool_lookup``)."""
        return {"effects": self.effects, "delegation_level": self.delegation_level,
                "destructive": self.destructive}

    @property
    def properties(self) -> dict[str, Any]:
        props = self.input_schema.get("properties")
        return dict(props) if isinstance(props, dict) else {}

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(str(k) for k in (self.input_schema.get("required") or ())
                     if str(k) in self.properties)

    @property
    def principal_bound(self) -> tuple[str, ...]:
        return principal_bound(self.input_schema)

    def usage(self) -> str:
        """Side + arguments a person can supply (required starred) — the grounding facts."""
        side = "đọc" if self.effects == "read" else (
            "ghi, cần duyệt" if self.needs_approval else "ghi, người gửi xác nhận")
        args = ", ".join(f"{k}*" if k in self.required else k for k in self.properties
                         if k not in self.principal_bound) or "không có"
        return f"{side}; tham số: {args}"

    def prompt_line(self) -> str:
        """One grounding line: name, description, usage."""
        return f"- {self.name} — {self.description or self.tool} ({self.usage()})"


def principal_bound(input_schema: Mapping[str, Any] | None) -> tuple[str, ...]:
    """Properties the tool declares as "the person the run acts for"."""
    props = (input_schema or {}).get("properties") if isinstance(input_schema, Mapping) else None
    if not isinstance(props, Mapping):
        return ()
    return tuple(str(k) for k, v in props.items()
                 if isinstance(v, Mapping) and v.get(BIND_KEYWORD) == BIND_INITIATOR)


def split_catalog_name(name: Any) -> tuple[str, str] | None:
    """``mcp:<server>.<tool>`` → ``(server, tool)``; anything else → ``None``."""
    match = _NAME_RE.match(str(name or "").strip())
    return (match.group(1), match.group(2)) if match else None


def _policy_resolver(conn: Any, tenant_id: str) -> PolicyResolver:
    from ..tools.mcp_policy import resolve_tool_policy

    def resolve(server: str, tool: str) -> Any:
        return resolve_tool_policy(conn, tenant_id=tenant_id, server_key=server, tool_name=tool)

    return resolve


def tenant_mcp_tools(
    conn: Any, tenant_id: str, *, catalog: Iterable[Mapping[str, Any]] | None = None,
    resolve: PolicyResolver | None = None,
) -> dict[str, McpToolView]:
    """The MCP tools of the ONE catalog this tenant may use, keyed by catalog name.

    ``catalog`` defaults to ``binding.tool_catalog()``; ``resolve`` to the tenant's
    ``mcp_policy`` door on ``conn``. A tool the policy refuses is simply absent (that IS
    the allow-list), and so is one only the platform may call (``mcp_targets.ACTIVITY_ONLY_KEY``).
    No tenant ⇒ nothing is allowed (fail-closed)."""
    from ..tools.mcp_policy import McpPolicyDenied
    from ..tools.mcp_targets import is_activity_only

    if not tenant_id:
        return {}
    if catalog is None:
        from ..tools.binding import tool_catalog

        catalog = tool_catalog()
    resolve = resolve or _policy_resolver(conn, tenant_id)
    from ..tools.mcp_access import server_roles

    roles = server_roles(conn, tenant_id)   # None conn (pure callers) ⇒ {} ⇒ open
    allowed: dict[str, McpToolView] = {}
    for entry in catalog:
        name = str(entry.get("name") or "")
        split = split_catalog_name(name)
        if split is None or is_activity_only(entry.get("output_schema")):
            continue
        if conn is not None and split[0] not in roles:
            continue   # no server row for this tenant ⇒ mcp_policy refuses it anyway (no query)
        try:
            policy = resolve(*split)
        except McpPolicyDenied:
            continue
        schema, out_schema = entry.get("input_schema"), entry.get("output_schema")
        allowed[name] = McpToolView(
            name=name, server=split[0], tool=split[1],
            description=str(entry.get("description") or "")[:300],
            effects="read" if getattr(policy, "effects", "write") == "read" else "write",
            delegation_level=str(getattr(policy, "delegation_level", "L3")),
            input_schema=dict(schema) if isinstance(schema, Mapping) else {},
            destructive=getattr(policy, "destructive", True) is not False,
            output_schema=dict(out_schema) if isinstance(out_schema, Mapping) else {},
            allowed_roles=roles.get(split[0]))
    return allowed


def views_tool_lookup(views: Mapping[str, McpToolView]) -> Callable[[str, str], Any]:
    """A ``mcp_gate.ToolLookup`` over already-resolved views (no second catalog read).
    A tool not among ``views`` ⇒ ``None`` (the gate's strict resolution)."""
    by_ref = {(v.server, v.tool): v for v in views.values()}

    def lookup(server: str, tool: str) -> dict[str, Any] | None:
        view = by_ref.get((server, tool))
        return view.gate_entry() if view is not None else None

    return lookup


def load_tenant_mcp_tools(tenant_id: str) -> dict[str, McpToolView]:
    """:func:`tenant_mcp_tools` on a pooled connection. Raises when the database cannot
    be read — the caller decides (a proposal refuses; a grounding prompt degrades)."""
    from services.api.config import get_db_url

    from ..db_pool import pooled_connection

    if not tenant_id:
        return {}
    with pooled_connection(get_db_url()) as conn:
        return tenant_mcp_tools(conn, tenant_id)


def check_tool_choice(
    name: Any, allowed: Mapping[str, McpToolView], *, side: str | None = None,
    principal: Any = None,
) -> McpToolView:
    """The deterministic gate on a proposed tool. ``side`` is ``read`` (a data source),
    ``write`` (a step that changes a company system) or ``None`` (either).

    ``principal`` (the person the tool would run for) is judged against the server's
    ``allowed_roles`` by THE rule ``mcp_access.principal_may_use`` (R-11). ``None`` =
    a tenant-level check with no person yet (Dạy việc composing a team)."""
    from ..tools.mcp_access import principal_may_use

    view = allowed.get(str(name or "").strip())
    if view is None:
        raise ToolChoiceError(
            ERR_TOOL_NOT_ALLOWED,
            f"công cụ {str(name or '')!r} không có trong danh mục được phép của đơn vị")
    if principal is not None and not principal_may_use(principal, view.allowed_roles):
        raise ToolChoiceError(
            ERR_TOOL_ROLE,
            f"{view.name} chỉ dành cho người giữ một trong các vai trò "
            f"{', '.join(view.allowed_roles or ())}", roles=view.allowed_roles or ())
    if side == "read" and view.effects != "read":
        raise ToolChoiceError(
            ERR_TOOL_SIDE, f"{view.name} là công cụ GHI — không dùng làm nguồn đọc dữ liệu")
    if side == "write" and view.effects == "read":
        raise ToolChoiceError(
            ERR_TOOL_SIDE, f"{view.name} là công cụ ĐỌC — không dùng làm bước ghi vào hệ thống")
    return view


def _is_literal(value: Any) -> bool:
    if isinstance(value, (bool, int, float)):
        return True
    return isinstance(value, str) and value.strip() != "" and not any(
        m in value for m in _TEMPLATE_MARKERS)


def bind_arguments(view: McpToolView, supplied: Mapping[str, Any] | None = None, *,
                   runtime_keys: Iterable[str] = ()) -> dict[str, Any]:
    """The ``arguments`` of a proposed tool step (see the module docstring).

    ``runtime_keys`` are properties that must come from the run input of the same name
    even when ``supplied`` has no value for them (the chat door: the plan's params)."""
    bound = set(view.principal_bound)
    out: dict[str, Any] = {key: INITIATOR_REF for key in view.principal_bound}
    for key, value in dict(supplied or {}).items():
        if key in view.properties and key not in bound and _is_literal(value):
            out[key] = value
    for key in list(view.required) + [k for k in runtime_keys if k in view.properties]:
        out.setdefault(key, "{{runtime." + key + "}}")
    return out


def catalog_prompt_lines(tools: Mapping[str, McpToolView]) -> list[str]:
    """Grounding lines for a prompt, stable order."""
    return [tools[name].prompt_line() for name in sorted(tools)]


def tool_catalog_for_tenant(tenant_id: str) -> list[dict[str, Any]]:
    """The ONE catalog as one tenant sees it: built-in tools unchanged, MCP tools only
    when this tenant may use them — with the tenant's side, level and arguments."""
    from ..tools.binding import tool_catalog

    catalog = tool_catalog()
    builtins = [t for t in catalog if not str(t.get("name") or "").startswith(CATALOG_PREFIX)]
    if not any(str(t.get("name") or "").startswith(CATALOG_PREFIX) for t in catalog):
        return builtins
    allowed = load_tenant_mcp_tools(tenant_id)
    return builtins + [{
        # display_name carries the side + arguments so the prompt line grounds on them.
        "name": v.name, "display_name": f"{v.server} · {v.tool} ({v.usage()})",
        "description": v.description,
        "effects": v.effects, "delegation_level": v.delegation_level,
        "risk_level": "low" if v.effects == "read" else "high", "category": "mcp",
        "arguments": [k for k in v.properties if k not in v.principal_bound],
        "required_arguments": [k for k in v.required if k not in v.principal_bound],
    } for v in (allowed[n] for n in sorted(allowed))]


__all__ = [
    "BIND_INITIATOR", "BIND_KEYWORD", "CATALOG_PREFIX", "ERR_TOOL_NOT_ALLOWED",
    "ERR_TOOL_ROLE", "ERR_TOOL_SIDE", "INITIATOR_REF", "McpToolView", "ToolChoiceError", "bind_arguments",
    "catalog_prompt_lines", "check_tool_choice", "load_tenant_mcp_tools", "principal_bound",
    "split_catalog_name", "tenant_mcp_tools", "tool_catalog_for_tenant", "views_tool_lookup",
]
