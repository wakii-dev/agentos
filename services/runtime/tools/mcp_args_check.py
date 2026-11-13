"""Argument rejections that are FINAL for an MCP call (spec ams-w1-auto-access-monitor R-7).

Re-sending the same arguments cannot pass, so the activity must not retry them. Split out
of ``mcp_client_hub`` / ``activities.mcp_call`` to keep both within their size budget.
"""
from __future__ import annotations

from typing import Any, Callable


def _input_rejected(exc: Exception) -> Exception:
    """Mark an argument rejection FINAL: the activity must not retry it."""
    exc.final = True  # type: ignore[attr-defined]
    return exc


def _reject_blank_required(arguments: Any, schema: dict, error: type | None = None) -> None:
    """A REQUIRED string argument given as ``""`` / whitespace is missing — even when the
    stored schema carries no ``minLength``/``pattern`` (the server's own may). Generic:
    reads only ``required`` + ``properties[*].type`` of the stored input schema."""
    if not isinstance(arguments, dict):
        return
    if error is None:
        from .mcp_client_hub import McpCallError as error
    props = schema.get("properties") or {}
    for name in schema.get("required") or []:
        value = arguments.get(name)
        kind = (props.get(name) or {}).get("type") if isinstance(props, dict) else None
        if isinstance(value, str) and not value.strip() and kind in (None, "string"):
            raise _input_rejected(error(
                f"Tham số đầu vào {name!r} bắt buộc nhưng đang để trống.", reason="schema"))


def checked_arguments(arguments: Any, schema: dict, validate: Callable[[Any], None]) -> Any:
    """Render, blank-check and validate the arguments of one call; every rejection is FINAL."""
    from .mcp_arg_format import ArgumentFormatError, render_arguments
    from .mcp_client_hub import McpCallError

    try:
        arguments = render_arguments(arguments, schema)
    except ArgumentFormatError as exc:
        raise _input_rejected(McpCallError(f"Tham số đầu vào: {exc}", reason="schema")) from exc
    _reject_blank_required(arguments, schema, McpCallError)
    try:
        validate(arguments)
    except McpCallError as exc:
        raise (_input_rejected(exc) if exc.reason == "schema" else exc)
    return arguments


def call_is_final(exc: Exception) -> bool:
    """Re-running the SAME call cannot succeed: a password sign-in, a refused personal
    PAT (R-11 b), or arguments rejected by our input schema / the server's own
    ``invalid_arguments`` — no ×3 retry, the reason stays visible."""
    return (getattr(exc, "reason", "") == "sso_required"
            or bool(getattr(exc, "final", False))
            or getattr(exc, "code", "") == "invalid_arguments")
