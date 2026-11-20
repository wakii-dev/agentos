"""Schema-driven MCP argument rendering — Tool / Validation harness boundary.

Tool contracts own the wire shape of an argument through vendor keys on its input schema:

* ``x-agentos-date-format`` — an ISO date is sent in the system's own layout;
* ``x-agentos-list-separator`` (AD-21) — a list is sent as ONE string joined by the
  separator, for a system whose argument is a string only (e.g. ``"a,b,c"``).

Render a copy before schema validation and transport; malformed values or invalid
annotations fail loudly instead of silently sending a shape the system does not expect.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from services.runtime.relative_date import is_known_format, render_date

DATE_FORMAT_KEY = "x-agentos-date-format"
LIST_SEPARATOR_KEY = "x-agentos-list-separator"


class ArgumentFormatError(ValueError):
    """A tool argument or its declared wire format cannot be rendered."""


def _is_formatted(value: str, fmt: str) -> bool:
    tokens = {"yyyy": r"(?P<year>[0-9]{4})", "MM": r"(?P<month>[0-9]{2})",
              "dd": r"(?P<day>[0-9]{2})", "M": r"(?P<month>[0-9]{1,2})",
              "d": r"(?P<day>[0-9]{1,2})"}
    pattern = "".join(tokens.get(part, re.escape(part))
                      for part in re.split(r"(yyyy|MM|dd|M|d)", fmt))
    match = re.fullmatch(pattern, value)
    if not match:
        return False
    parts = {key: int(val) for key, val in match.groupdict().items()}
    try:
        parsed = date(parts["year"], parts.get("month", 1), parts.get("day", 1))
    except ValueError:
        return False
    return render_date(parsed, fmt) == value


def _joined(name: str, prop: dict, value: Any) -> Any:
    """A list value joined by the property's separator; any other value is unchanged.

    Elements are never coerced or dropped: each must be a non-blank ``str`` without the
    separator, and an empty list is refused (the tool needs at least one value). Messages
    name the property, never the values."""
    sep = prop[LIST_SEPARATOR_KEY]
    if not isinstance(sep, str) or not sep or prop.get("type") != "string":
        raise ArgumentFormatError(f"Property {name}: invalid {LIST_SEPARATOR_KEY} configuration "
                                  "(a non-empty string on a string property)")
    if not isinstance(value, list):
        return value
    if not value:
        raise ArgumentFormatError(f"Property {name}: empty list, at least one value is needed")
    for index, element in enumerate(value):
        if not isinstance(element, str) or not element.strip():
            raise ArgumentFormatError(
                f"Property {name}: element {index} must be a non-empty string")
        if sep in element:
            raise ArgumentFormatError(
                f"Property {name}: element {index} contains the list separator")
    return sep.join(value)


def render_arguments(arguments: dict, schema: dict) -> dict:
    """Return a NEW dict, rendering only top-level annotated arguments.

    Invalid annotations are configuration errors even when the argument is absent.
    Values a rule does not render are left to the existing input-schema validation gate.
    """
    rendered = dict(arguments)
    for name, prop in schema.get("properties", {}).items():
        if not isinstance(prop, dict):
            continue
        if LIST_SEPARATOR_KEY in prop:
            joined = _joined(name, prop, arguments.get(name))
            if name in arguments:
                rendered[name] = joined
        if DATE_FORMAT_KEY not in prop:
            continue
        fmt = prop[DATE_FORMAT_KEY]
        if not isinstance(fmt, str) or not is_known_format(fmt):
            raise ArgumentFormatError(f"Property {name}: unknown {DATE_FORMAT_KEY} configuration")
        value = rendered.get(name)
        if not isinstance(value, str):
            continue
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.isoformat() == value:
            rendered[name] = render_date(parsed, fmt)
        elif not _is_formatted(value, fmt):
            raise ArgumentFormatError(f"Property {name}: expected ISO date or date in {fmt}")
    return rendered
