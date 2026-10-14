"""Tool-catalog seed source (sot-closeout A1, §5 — aggressive migrate).

The built-in MCP tools' editable METADATA (description, risk_level,
delegation_level) is the single code source seeded into the ``tool_catalog`` table
AND used as the fail-safe fallback. The tool HANDLERS stay code (the Python
callables in ``builtin_tools`` / the activity modules) — only the metadata is
DB-backed and admin-editable.

This module materialises that metadata by running the real registrations into a
fresh registry and reading the descriptors back, so the seed can NEVER drift from
what ``builtin_tools.register_builtin_tools`` actually registers (single source).
"""
from __future__ import annotations


def tool_seed_rows() -> list[dict]:
    """Return the built-in tools' metadata rows from the live registrations.

    Runs ``register_builtin_tools`` against a FRESH registry (never the process
    singleton) and projects each descriptor to the metadata columns the
    ``tool_catalog`` carries. The handler/schemas are intentionally NOT included —
    they stay code, bound by tool name."""
    from .registry import ToolRegistry
    from .builtin_tools import register_builtin_tools

    seed_registry = ToolRegistry()
    register_builtin_tools(seed_registry)
    rows: list[dict] = []
    for descriptor in seed_registry.list_tools():
        rows.append({
            "name": descriptor["name"],
            "description": descriptor["description"],
            "risk_level": descriptor["risk_level"],
            "delegation_level": descriptor["delegation_level"],
            "enabled": True,
        })
    return sorted(rows, key=lambda r: r["name"])
