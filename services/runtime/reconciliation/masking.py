"""Fail-safe masking primitives for public reconciliation rows."""

from __future__ import annotations

from typing import Any


def mask_scalar(value: Any, *, visible_suffix: int = 3) -> Any:
    if value is None:
        return value
    text = str(value)
    if not text:
        return ""
    suffix = text[-visible_suffix:] if visible_suffix > 0 else ""
    return f"***{suffix}"


def mask_mapping(values: dict[str, Any]) -> dict[str, Any]:
    return {str(key): mask_scalar(value) for key, value in values.items()}


def sanitized_basename(value: str | None) -> str | None:
    if not value:
        return None
    # Producers and workers may run on different operating systems. Normalize both
    # separator families instead of relying on the host's pathlib flavour.
    return value.replace("\\", "/").rsplit("/", 1)[-1]
