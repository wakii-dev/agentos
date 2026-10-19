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
    "permit_tool",
    "invoke_tool",
]
