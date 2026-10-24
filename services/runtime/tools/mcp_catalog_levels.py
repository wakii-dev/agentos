"""Read/write label + delegation level of a catalog tool (split from ``mcp_catalog_sync``).

Harness component (rules.md §0): **Governance**. Pure functions; ``mcp_catalog_sync``
re-exports every name, so callers keep importing them from there.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.tools.mcp_catalog_levels")

READ_LEVEL = "L0"    # OQ-6
WRITE_LEVEL = "L3"   # mcp_policy.ACTION_FLOOR_LEVEL
_LEVEL_ORDER = ("L0", "L1", "L2", "L3", "L4", "L5")


def label_from_annotations(annotations: Any) -> tuple[str, str]:
    """``(effects, label_source)`` from MCP ``ToolAnnotations`` (fail-safe WRITE)."""
    if not isinstance(annotations, dict) or "readOnlyHint" not in annotations:
        return "write", "default"
    # readOnlyHint AND destructiveHint is a contradiction (the conformance checker
    # flags it): the destructive side wins — never label a possible delete a read.
    read = annotations.get("readOnlyHint") is True and annotations.get("destructiveHint") is not True
    return ("read" if read else "write"), "annotation"


#: Where a server declares a tool's delegation level on the MCP wire (``Tool._meta``).
DELEGATION_META_KEY = "io.agentos/delegation-level"


def declared_level(tool: Any) -> str | None:
    """The level a ``tools/list`` entry declares, or ``None`` (absent / not L0–L5)."""
    meta = tool.get("_meta") if isinstance(tool, dict) else None
    level = meta.get(DELEGATION_META_KEY) if isinstance(meta, dict) else None
    return level if level in _LEVEL_ORDER else None


def is_destructive(annotations: Any) -> bool:
    """MCP ``destructiveHint`` defaults to TRUE for a non-read tool: only an explicit
    ``false`` makes a write non-destructive (fail-safe)."""
    return not (isinstance(annotations, dict) and annotations.get("destructiveHint") is False)


def derived_level(effects: str, *, declared: str | None = None,
                  destructive: bool = True) -> str:
    """THE delegation level of an MCP tool call — the ONE level function (factory R-10,
    mcp-enabler §Đăng ký). The catalog (``mcp_catalog_sync``), the run-time policy
    (``mcp_policy.effective_level``), the activation gate (``mcp_gate``) and the binding
    check all resolve through it.

    * ``declared`` ``None`` (nothing declared) ⇒ read L0, write :data:`WRITE_LEVEL` (L3).
    * ``declared`` given ⇒ honoured, except a DESTRUCTIVE write never goes below
      :data:`WRITE_LEVEL`. A non-destructive write keeps its declared level (a templated
      notification at L2 runs without an approval — only L3+ needs a human).
    * ``declared`` present but not ``L0``–``L5`` (a corrupt stored value) ⇒ ``L5``: a bad
      value tightens the gate, never opens it.
    * ``effects`` other than ``"read"`` is a write (an unknown effect is the strict case).
    """
    if declared is None:
        return READ_LEVEL if effects == "read" else WRITE_LEVEL
    level = str(declared).strip().upper()
    if level not in _LEVEL_ORDER:
        logger.warning("delegation level %r is not L0–L5 — treating as L5", declared)
        return _LEVEL_ORDER[-1]
    if effects == "read" or not destructive:
        return level
    return max(level, WRITE_LEVEL, key=_LEVEL_ORDER.index)


__all__ = [
    "DELEGATION_META_KEY", "READ_LEVEL", "WRITE_LEVEL", "declared_level", "derived_level",
    "is_destructive", "label_from_annotations",
]
