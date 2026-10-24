"""The AgentOS MCP server contract as code (spec mcp-enablement R-9).

Prose: ``docs/conventions/tool-mcp-protocol.md`` §"MCP server contract". The checker
(``conformance/mcp_conformance.py``) verifies the same rules from the outside; the
constants here are deliberately identical to it, and the template's conformance test
runs the checker in ``--strict`` against a server built with this module.

THE CATALOG FILE. One JSON file per system is the single source of the tool contract,
in the SAME shape as the platform's mock fixtures (``tools/mcp_mock/fixtures/*.json``
in agentos): ``server_key`` + ``tools[]`` with ``name``, ``description``, ``effects``
(read|write), ``idempotency``, ``input_schema``, ``output_schema`` and ``fixtures``
(canned outputs for ``--mock``). The server publishes ``tools/list`` from it, validates
arguments and results against it, and serves mock answers from it — so what is listed,
what is enforced and what is mocked cannot drift.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema

#: Tool name: snake_case verb_noun, ≤64 chars (no "." or "-": the platform key is
#: ``mcp:<server>.<tool>`` and the gateway name ``<server>_<tool>``).
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
#: Server key = agentgateway target name = catalog server segment (no "_").
SERVER_KEY_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")

#: Stable tool-error codes, carried in ``CallToolResult._meta["io.agentos/error"]``.
#: ``retryable`` tells the platform whether the SAME call may be repeated (reads only;
#: the platform never repeats a write on its own).
ERROR_CODES: dict[str, bool] = {
    "invalid_arguments": False,      # arguments violate inputSchema (checked BEFORE any upstream call)
    "not_found": False,              # the upstream record does not exist
    "conflict": False,               # upstream refused: state conflict / duplicate
    "upstream_unauthorized": False,  # upstream rejected the user's token (401)
    "upstream_forbidden": False,     # the user may not do this upstream (403)
    "upstream_rate_limited": True,   # upstream 429
    "upstream_unavailable": True,    # upstream 5xx / connection refused
    "upstream_timeout": True,        # upstream did not answer in time
    "upstream_bad_response": False,  # upstream answered something outputSchema rejects
    "internal": False,               # a bug in this server (details only in its log)
}
ERROR_META_KEY = "io.agentos/error"

EFFECTS = ("read", "write")
#: none = may repeat a side effect · key = the server/upstream honours Idempotency-Key
#: · run_step = only the platform ledger (one call per run/step) protects it.
IDEMPOTENCY = ("none", "key", "run_step")


class CatalogError(ValueError):
    """The catalog file breaks the contract — raised at start-up, never at call time."""


class ToolFailure(Exception):
    """Raise from a tool handler to return a contract-shaped tool error.

    ``message`` is shown to the model/user (Vietnamese, no secrets, no stack trace)."""

    def __init__(self, code: str, message: str) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown tool error code {code!r}")
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    effects: str
    idempotency: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    fixtures: dict[str, Any] = field(default_factory=dict)
    fixture_by_argument: str | None = None
    fixture_overrides: dict[str, Any] = field(default_factory=dict)
    #: Hints the catalog DECLARES (``annotations``), e.g. ``destructiveHint: false`` for a
    #: templated L2 write. ``None`` ⇒ derived from ``effects`` (write ⇒ destructive).
    declared_annotations: dict[str, bool] | None = None

    @property
    def read_only(self) -> bool:
        return self.effects == "read"

    def annotations(self) -> dict[str, bool]:
        """MCP ``ToolAnnotations`` (camelCase wire form). Every hint is explicit."""
        if self.declared_annotations is not None:
            return dict(self.declared_annotations)
        return {
            "readOnlyHint": self.read_only,
            "destructiveHint": not self.read_only,
            "idempotentHint": self.read_only or self.idempotency == "key",
            "openWorldHint": True,
        }

    def mock_output(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """The canned answer for ``--mock`` (same rules as the platform mock)."""
        key = arguments.get(self.fixture_by_argument) if self.fixture_by_argument else None
        if key is not None and str(key) in self.fixture_overrides:
            return dict(self.fixture_overrides[str(key)])
        if "default" not in self.fixtures:
            raise CatalogError(f"tool {self.name!r} has no fixtures.default for --mock")
        return dict(self.fixtures["default"])


@dataclass(frozen=True)
class Catalog:
    server_key: str
    display_name: str
    tools: dict[str, ToolSpec]


def _check_schema(schema: Any, where: str) -> dict[str, Any]:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise CatalogError(f"{where}: must be a JSON Schema with \"type\": \"object\"")
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError as exc:
        raise CatalogError(f"{where}: invalid JSON Schema: {exc.message}") from exc
    return schema


ANNOTATION_KEYS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


def _declared_annotations(t: dict[str, Any], name: str, effects: str) -> dict[str, bool] | None:
    """Optional ``annotations``: all four hints, booleans, consistent with ``effects``."""
    ann = t.get("annotations")
    if ann is None:
        return None
    if not isinstance(ann, dict) or set(ann) != set(ANNOTATION_KEYS) \
            or not all(isinstance(v, bool) for v in ann.values()):
        raise CatalogError(f"{name}: annotations must set exactly {ANNOTATION_KEYS} as booleans")
    if ann["readOnlyHint"] != (effects == "read"):
        raise CatalogError(f"{name}: annotations.readOnlyHint contradicts effects={effects!r}")
    if ann["readOnlyHint"] and ann["destructiveHint"]:
        raise CatalogError(f"{name}: a read tool cannot be destructiveHint=true")
    return dict(ann)


def load_catalog(path: str | Path) -> Catalog:
    """Read and validate a catalog file; any contract break raises :class:`CatalogError`."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    key = raw.get("server_key")
    if not isinstance(key, str) or not SERVER_KEY_RE.match(key):
        raise CatalogError(f"server_key {key!r} must match {SERVER_KEY_RE.pattern}")
    tools: dict[str, ToolSpec] = {}
    for t in raw.get("tools") or []:
        name = t.get("name")
        if not isinstance(name, str) or not TOOL_NAME_RE.match(name):
            raise CatalogError(f"tool name {name!r} must match {TOOL_NAME_RE.pattern}")
        if name in tools:
            raise CatalogError(f"duplicate tool {name!r}")
        desc = str(t.get("description") or "").strip()
        if len(desc) < 10:
            raise CatalogError(f"{name}: description must be ≥10 chars (Teach grounds on it)")
        effects = t.get("effects")
        if effects not in EFFECTS:
            raise CatalogError(f"{name}: effects must be one of {EFFECTS}")
        idem = t.get("idempotency", "none")
        if idem not in IDEMPOTENCY:
            raise CatalogError(f"{name}: idempotency must be one of {IDEMPOTENCY}")
        inp = _check_schema(t.get("input_schema"), f"{name}.input_schema")
        if inp.get("additionalProperties") is not False:
            raise CatalogError(f'{name}.input_schema: set "additionalProperties": false')
        tools[name] = ToolSpec(
            name=name, description=desc, effects=effects, idempotency=idem,
            input_schema=inp,
            output_schema=_check_schema(t.get("output_schema"), f"{name}.output_schema"),
            fixtures=dict(t.get("fixtures") or {}),
            fixture_by_argument=t.get("fixture_by_argument"),
            fixture_overrides=dict(t.get("fixture_overrides") or {}),
            declared_annotations=_declared_annotations(t, name, effects),
        )
    if not tools:
        raise CatalogError("catalog has no tools")
    return Catalog(server_key=key, display_name=str(raw.get("display_name") or key), tools=tools)


def error_meta(code: str) -> dict[str, Any]:
    return {ERROR_META_KEY: {"code": code, "retryable": ERROR_CODES[code]}}


__all__ = [
    "ERROR_CODES", "ERROR_META_KEY", "SERVER_KEY_RE", "TOOL_NAME_RE", "Catalog", "CatalogError",
    "ToolFailure", "ToolSpec", "error_meta", "load_catalog",
]
