"""Schema-driven MCP argument rendering — Tool / Validation harness boundary.

Tool contracts own their date format through ``x-agentos-date-format``. Render a
copy before schema validation and transport; malformed dates or unknown formats
fail loudly instead of silently sending ISO to a system expecting another format.
"""
from __future__ import annotations

import re
from datetime import date

from services.runtime.relative_date import is_known_format, render_date

DATE_FORMAT_KEY = "x-agentos-date-format"


class ArgumentFormatError(ValueError):
    """A tool argument or its declared date format cannot be rendered."""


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


def render_arguments(arguments: dict, schema: dict) -> dict:
    """Return a NEW dict, rendering only top-level annotated string arguments.

    Invalid annotations are configuration errors even when the argument is absent.
    Non-string values are left to the existing input-schema validation gate.
    """
    rendered = dict(arguments)
    for name, prop in schema.get("properties", {}).items():
        if not isinstance(prop, dict) or DATE_FORMAT_KEY not in prop:
            continue
        fmt = prop[DATE_FORMAT_KEY]
        if not isinstance(fmt, str) or not is_known_format(fmt):
            raise ArgumentFormatError(f"Property {name}: unknown {DATE_FORMAT_KEY} configuration")
        value = arguments.get(name)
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
