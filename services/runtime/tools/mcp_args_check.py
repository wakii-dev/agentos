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


def _admits_null(prop: Any) -> bool:
    """The property schema accepts ``null``: no / empty declaration, ``type`` null (alone or
    in a list), ``nullable: true``, or an ``anyOf`` / ``oneOf`` branch that does."""
    if not isinstance(prop, dict) or not prop:
        return True
    if prop.get("nullable") is True:
        return True
    kind = prop.get("type")
    if kind == "null" or (isinstance(kind, list) and "null" in kind):
        return True
    branches = (prop.get("anyOf") or []) + (prop.get("oneOf") or [])
    if branches:
        return any(_admits_null(b) for b in branches)
    return kind is None and "enum" not in prop and "const" not in prop and "$ref" not in prop


def drop_null_optionals(arguments: Any, schema: dict) -> Any:
    """#2597 (AD-22): an OPTIONAL top-level argument whose value is ``None`` is left out of
    the call when its declared schema does not admit ``null`` — a ``${…?}`` binding that
    resolved to nothing is an absent argument, as an absent optional parameter is at install
    (``skill_library.apply_params``). A required ``None`` stays (the schema gate refuses it);
    an undeclared one stays (``additionalProperties`` decides). Returns a NEW dict."""
    if not isinstance(arguments, dict):
        return arguments
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = set(schema.get("required") or [])
    return {k: v for k, v in arguments.items()
            if not (v is None and k in props and k not in required
                    and not _admits_null(props[k]))}


def checked_arguments(arguments: Any, schema: dict, validate: Callable[[Any], None]) -> Any:
    """Drop null optionals, render, blank-check and validate the arguments of one call;
    every rejection is FINAL."""
    from .mcp_arg_format import ArgumentFormatError, render_arguments
    from .mcp_client_hub import McpCallError

    arguments = drop_null_optionals(arguments, schema)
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
