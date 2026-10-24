"""Tool-binding gate — deny-by-default enforcement for worker tool use.

The :class:`~services.runtime.tools.registry.ToolRegistry` *describes* tools
(MCP-like descriptors) but does NOT itself gate who may call them. This module
is the single chokepoint (authoring-loop R-A3):

  - a worker spec declares ``allowed_tools`` (explicit) **or** inherits its
    skill_type's ``default_tools``;
  - :func:`permit_tool` denies any tool not on the resolved allow-list;
  - :func:`check_tool_delegation` rejects a binding whose tool requires a higher
    CASAN delegation level than the skill_type carries.

All three are fail-closed: an unknown tool, an over-delegated tool, or an empty
allow-list yields denial — never silent permit.
"""
from __future__ import annotations

from typing import Any

from ..skill_types import DelegationLevel, get_delegation_level, get_default_tools
from .builtin_tools import register_builtin_tools
from .registry import ToolRegistry


class ToolNotPermitted(Exception):
    """Raised when a worker attempts a tool outside its resolved allow-list."""


# SkillType+tool pairs allowed to bypass the strict delegation-level gate.
# ``fetch`` is an L0 skill_type, but its entire purpose is to drive ``http_fetch``
# (an L1 tool). Rather than weaken the global gate, we whitelist this single
# pairing — every other skill_type must still carry delegation >= the tool's.
DELEGATION_OVERRIDES: frozenset[tuple[str, str]] = frozenset({
    ("fetch", "http_fetch"),
})


def _registry() -> ToolRegistry:
    """Return the singleton registry, lazily seeding the built-in tools so a
    fresh process (e.g. a unit test or a validate-only call) sees a populated
    catalog without depending on API startup order."""
    reg = ToolRegistry.get_instance()
    if not reg.list_tools():
        register_builtin_tools(reg)
    return reg


def tool_catalog() -> list[dict]:
    """Full list of registered tool descriptors (latest version each), with the
    built-in tools lazily seeded. The single read accessor for the catalog."""
    return _registry().list_tools()


def known_tool_names() -> set[str]:
    """Set of all registered tool names (latest version each)."""
    return {t["name"] for t in tool_catalog()}


def resolve_allowed_tools(spec: dict) -> list[str]:
    """Resolve the effective tool allow-list for a worker spec.

    Explicit ``allowed_tools`` wins (even an explicit empty list = deny-all);
    otherwise inherit the skill_type's ``default_tools``. Returns ``[]`` when
    neither is set or the skill_type is unknown (deny-all)."""
    explicit = spec.get("allowed_tools")
    if explicit is not None:
        return list(explicit)
    skill_type = spec.get("skill_type")
    try:
        return get_default_tools(skill_type)
    except KeyError:
        return []


def check_tool_delegation(skill_type: str, tool_name: str) -> str | None:
    """Return an error message if ``tool_name``'s delegation level exceeds
    ``skill_type``'s, else ``None``.

    Skips the gate for override pairs (:data:`DELEGATION_OVERRIDES`), for
    skill_types unknown to the registry (e.g. legacy ``orchestrate`` — cannot be
    gated, governed elsewhere), and for unregistered tools (existence is checked
    separately by the caller)."""
    if (skill_type, tool_name) in DELEGATION_OVERRIDES:
        return None
    try:
        worker_level = get_delegation_level(skill_type)
    except KeyError:
        return None  # unknown skill_type — cannot gate here
    desc = _registry().lookup(tool_name)
    if desc is None:
        return None  # existence handled by caller
    try:
        tool_level = DelegationLevel[desc.delegation_level]
    except KeyError:
        return None
    if tool_level > worker_level:
        return (
            f"tool {tool_name!r} requires delegation {desc.delegation_level} "
            f"but skill_type {skill_type!r} is only {worker_level.name}"
        )
    return None


#: OQ-6 (B 2026-10-21): an MCP READ binds at L0 — the level of the ``fetch`` skill
#: that owns it. Who may actually read what is held by the gateway and the tenant's
#: ``allowed_tools`` / ``mcp_servers.allow_tools``, not by a delegation level, so a
#: read tool declared L1 in the catalog still binds to an L0 ``fetch`` skill.
MCP_READ_BIND_LEVEL = DelegationLevel.L0


def check_mcp_tool_delegation(skill_type: str, *, effects: str, tool_level: str,
                              destructive: bool = True) -> str | None:
    """Return an error message if an MCP tool may not be bound to ``skill_type``, else
    ``None`` (spec mcp-enablement R-1, ADR-0073).

    * ``effects='read'`` binds at :data:`MCP_READ_BIND_LEVEL` (OQ-6), and ONLY to a
      skill_type whose op-family holds ``fetch`` — a read is a fetch.
    * anything else is a write: it binds at the EFFECTIVE level ``max(tool, L3)``
      (``mcp_policy.effective_level`` — THE level function) and ONLY to a skill_type whose op-family holds
      ``tool_call``. A write whose effective level exceeds that skill_type's level is
      refused — there is no higher write-owning skill_type to move it to.

    Fail-closed: an unknown skill_type is a refusal (unlike
    :func:`check_tool_delegation`, which cannot gate legacy skill_types), because an MCP
    tool reaches a company system and has no "governed elsewhere" fallback.
    """
    from ..skill_types import op_family
    from .mcp_policy import effective_level

    try:
        worker_level = get_delegation_level(skill_type)
    except KeyError:
        return f"skill_type {skill_type!r} is not registered — cannot bind an MCP tool"
    if effects == "read":
        if "fetch" not in op_family(skill_type):
            return f"an MCP read tool binds to a fetch skill, not {skill_type!r}"
        need = MCP_READ_BIND_LEVEL
    else:
        if "tool_call" not in op_family(skill_type):
            return (f"an MCP write tool binds to an action skill (op tool_call), "
                    f"not {skill_type!r}")
        need = DelegationLevel[effective_level(tool_level, effects="write",
                                               destructive=destructive)]
    if need > worker_level:
        return (f"MCP {effects} tool at {need.name} exceeds skill_type {skill_type!r} "
                f"({worker_level.name})")
    return None


def permit_tool(allowed: list[str], name: str) -> None:
    """Deny-by-default runtime gate: raise :class:`ToolNotPermitted` unless
    ``name`` is on the ``allowed`` list."""
    if name not in set(allowed):
        raise ToolNotPermitted(
            f"tool {name!r} is not in the worker's allowed_tools "
            f"{sorted(set(allowed))}"
        )


def invoke_tool(spec: dict, tool_name: str, **kwargs: Any) -> Any:
    """The single gated door for RUNTIME tool execution (spec persona-inherits R-7 /
    OQ-2 "wire permit_tool at runtime").

    Resolves the worker's allow-list, applies the fail-closed :func:`permit_tool` gate,
    then dispatches to the tool descriptor's handler. Any code that ever executes an
    MCP tool MUST go through here, so I-tool is enforced at run time, not only at
    authoring.

    Today this has no caller: the built-in descriptors carry ``handler=None`` (they are
    catalog metadata; execution lives in the operations layer), so no tool is executable
    yet — :func:`permit_tool` would deny everything anyway. This establishes the
    enforced chokepoint NOW so the FIRST executable tool (e.g. a future MCP tool, or the
    T-7 agentic decomposition routing portal lookups through ``http_fetch``) is gated by
    construction rather than bolted on later.
    """
    allowed = resolve_allowed_tools(spec)
    permit_tool(allowed, tool_name)  # fail-closed: raises ToolNotPermitted if denied
    desc = _registry().lookup(tool_name)
    if desc is None:
        raise ToolNotPermitted(f"tool {tool_name!r} is not a registered tool")
    if desc.handler is None:
        raise NotImplementedError(
            f"tool {tool_name!r} is a catalog descriptor with no executable handler "
            f"(execution lives in the operations layer)"
        )
    return desc.handler(**kwargs)


__all__ = [
    "ToolNotPermitted",
    "DELEGATION_OVERRIDES",
    "tool_catalog",
    "known_tool_names",
    "resolve_allowed_tools",
    "check_tool_delegation",
    "check_mcp_tool_delegation",
    "MCP_READ_BIND_LEVEL",
    "permit_tool",
    "invoke_tool",
]
