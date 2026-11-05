"""The hub's schema gate (T-16) — one validator, both directions.

MCP SDK v2 dropped automatic validation, so this is OUR gate on what goes out (tool
arguments) and what comes back (output). ``format`` is an annotation, never checked
(no FormatChecker): a contract may render a date to a system's own layout
(``x-agentos-date-format``, :mod:`.mcp_arg_format`) BEFORE validation, and turning format
checking on would change behaviour for every pack (orchestrator decision, T-2c). A value
shape that must be enforced is declared with ``pattern``.
"""
from __future__ import annotations

from typing import Any

import jsonschema


def _schema_error_text(payload: Any, schema: dict) -> str:
    from .mcp_wire import error_text

    return error_text(payload, schema.get("x-agentos-error-text"))


def validate_schema(payload: Any, schema: dict, *, what: str) -> None:
    """Validate against a stored JSON Schema. The seed loader refuses a tool without
    schemas. Fails loud with ``McpCallError``."""
    from .mcp_client_hub import McpCallError  # the hub owns the error type

    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        # exc.message is the library's own short reason; the path locates the
        # offending field.
        path = "/".join(str(p) for p in exc.absolute_path) or "(gốc)"
        raise McpCallError(
            f"{what} không đạt lược đồ tại {path}: {exc.message}"
            + _schema_error_text(payload, schema), reason="schema",
        ) from exc
    except jsonschema.SchemaError as exc:
        raise McpCallError(
            f"Lược đồ {what} được lưu bị sai: {exc.message}", reason="policy") from exc
