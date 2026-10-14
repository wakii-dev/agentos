"""Generic typed-value validation shared by ER-3 persistence boundaries."""
from __future__ import annotations

import math
from datetime import date
from typing import Any


def value_matches_type(value: Any, field_type: Any) -> bool:
    if str(field_type).lower() == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                and (not isinstance(value, float) or math.isfinite(value)))
    validators = {
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "array": lambda item: isinstance(item, list),
        "object": lambda item: isinstance(item, dict),
        "date": _is_iso_date,
    }
    validator = validators.get(str(field_type).lower())
    return validator(value) if validator is not None else False


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


__all__ = ["value_matches_type"]
