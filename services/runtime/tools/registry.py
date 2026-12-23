"""Tool registry with MCP-like descriptors and versioning.

Register/lookup tools by name+version; emit MCP descriptor JSON.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable

import jsonschema

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).parent / "mcp_schema.json"
_MCP_SCHEMA: dict | None = None


def _get_mcp_schema() -> dict:
    global _MCP_SCHEMA
    if _MCP_SCHEMA is None:
        _MCP_SCHEMA = json.loads(_SCHEMA_PATH.read_text())
    return _MCP_SCHEMA


class ToolDescriptor:
    """MCP-like tool descriptor."""

    def __init__(
        self,
        name: str,
        description: str,
        version: str,
        input_schema: dict,
        output_schema: dict,
        risk_level: str,
        delegation_level: str,
        handler: Callable[..., Any] | None = None,
        display_name: str | None = None,
        category: str | None = None,
    ):
        self.name = name
        self.description = description
        self.version = version
        self.input_schema = input_schema
        self.output_schema = output_schema
        self.risk_level = risk_level
        self.delegation_level = delegation_level
        self.handler = handler
        # Optional FE-facing metadata (teams-new-ux R-5): a human-friendly
        # display label (Vietnamese) + a grouping category. Backward compatible:
        # both default to None and are omitted from ``to_dict()`` when unset.
        self.display_name = display_name
        self.category = category

    def to_dict(self) -> dict:
        d = {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "risk_level": self.risk_level,
            "delegation_level": self.delegation_level,
        }
        # Include the optional FE metadata only when set, so existing consumers
        # and the MCP descriptor stay byte-for-byte unchanged for legacy tools.
        if self.display_name is not None:
            d["display_name"] = self.display_name
        if self.category is not None:
            d["category"] = self.category
        return d

    def validate(self) -> None:
        """Validate descriptor against MCP schema."""
        jsonschema.validate(self.to_dict(), _get_mcp_schema())


class ToolRegistry:
    """Registry for MCP-described tools with versioning."""

    _instance: ToolRegistry | None = None

    def __init__(self) -> None:
        # key: (name, version)
        self._tools: dict[tuple[str, str], ToolDescriptor] = {}
        # latest version per name
        self._latest: dict[str, str] = {}
        # Only the process singleton projects DYNAMIC sources (the MCP catalog,
        # spec mcp-enablement R-2). A throwaway registry — e.g. the one
        # ``tool_catalog_seed`` builds to materialise built-in metadata — must stay
        # exactly what code registered into it.
        self._dynamic = False

    @classmethod
    def get_instance(cls) -> ToolRegistry:
        if cls._instance is None:
            cls._instance = cls()
            cls._instance._dynamic = True
        return cls._instance

    @classmethod
    def reset(cls) -> None:
        cls._instance = None

    def register(self, descriptor: ToolDescriptor) -> None:
        """Register a tool. Validates against MCP schema."""
        descriptor.validate()
        key = (descriptor.name, descriptor.version)
        self._tools[key] = descriptor
        # Track latest version
        current = self._latest.get(descriptor.name)
        if current is None or _version_gt(descriptor.version, current):
            self._latest[descriptor.name] = descriptor.version
        logger.info("Registered tool %s@%s (risk=%s)", descriptor.name, descriptor.version, descriptor.risk_level)

    def replace_namespace(self, prefix: str, descriptors: list[ToolDescriptor]) -> None:
        """Make ``descriptors`` the complete set of tools whose name starts with
        ``prefix``: register/refresh each, drop the ones no longer present.

        Used by dynamic sources (the MCP catalog). A descriptor that fails the MCP
        descriptor schema is SKIPPED and logged, never registered half-valid."""
        keep: set[str] = set()
        for descriptor in descriptors:
            if not descriptor.name.startswith(prefix):
                continue
            try:
                descriptor.validate()
            except jsonschema.ValidationError as exc:
                logger.warning("dynamic tool %s skipped: %s", descriptor.name, exc.message)
                continue
            for key in [k for k in self._tools if k[0] == descriptor.name]:
                del self._tools[key]
            self._tools[(descriptor.name, descriptor.version)] = descriptor
            self._latest[descriptor.name] = descriptor.version
            keep.add(descriptor.name)
        for name in [n for n in self._latest if n.startswith(prefix) and n not in keep]:
            del self._latest[name]
            for key in [k for k in self._tools if k[0] == name]:
                del self._tools[key]

    def _sync_dynamic(self) -> None:
        # A dynamic source projects only ONTO a registry that already holds its
        # static (code-registered) tools: callers detect an unseeded registry by
        # "list_tools() is empty" (``binding._registry``), and MCP rows must not make
        # an unseeded registry look seeded — that would hide every built-in tool.
        if not self._dynamic or not any(
                not name.startswith("mcp:") for name in self._latest):
            return
        from .mcp_catalog_sync import sync_registry

        sync_registry(self)

    def lookup(self, name: str, version: str | None = None) -> ToolDescriptor | None:
        """Lookup tool by name and optional version. Returns latest if version not specified."""
        if name.startswith("mcp:"):
            self._sync_dynamic()
        if version:
            return self._tools.get((name, version))
        latest_ver = self._latest.get(name)
        if latest_ver:
            return self._tools.get((name, latest_ver))
        return None

    def list_tools(self) -> list[dict]:
        """List all registered tools as MCP descriptors."""
        self._sync_dynamic()
        seen = set()
        result = []
        for name, version in self._latest.items():
            tool = self._tools.get((name, version))
            if tool and name not in seen:
                result.append(tool.to_dict())
                seen.add(name)
        return result

    def emit_descriptors_json(self) -> str:
        """Emit all tool descriptors as JSON for LLM consumption."""
        return json.dumps(self.list_tools(), indent=2)


def _version_gt(a: str, b: str) -> bool:
    """Compare semver strings."""
    def _parts(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in v.split("."))
    return _parts(a) > _parts(b)
