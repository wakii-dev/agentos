"""Validation and resolution for per-recording dynamic parameters.

The module is deliberately storage-agnostic. API and runtime callers load the
JSONB configuration, then use this single deterministic boundary before replay.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from .relative_date import resolve_descriptor

VALID_MODES = frozenset({"fixed", "runtime", "relative"})
_RELATIVE_ALIASES = {
    "TODAY": "D0",
    "YESTERDAY": "D-1",
    "MTD": "M0:SOM",
    "WTD": "W0:SOW",
    "YTD": "Y0:SOY",
}


class RecordingParamError(ValueError):
    """Invalid configuration or unresolved required runtime value."""


def _required_text(value: Any, field: str, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RecordingParamError(f"parameter {key!r} requires non-empty {field}")
    return value.strip()


def validate_param_config(params: Any) -> list[dict[str, str]]:
    """Validate and canonicalize the public ``params[]`` contract."""
    if not isinstance(params, list):
        raise RecordingParamError("params must be an array")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(params):
        if not isinstance(raw, dict):
            raise RecordingParamError(f"params[{index}] must be an object")
        key = _required_text(raw.get("key"), "key", f"params[{index}]")
        if key in seen:
            raise RecordingParamError(f"duplicate parameter key: {key!r}")
        seen.add(key)
        mode = raw.get("mode")
        if mode not in VALID_MODES:
            raise RecordingParamError(
                f"parameter {key!r} mode must be fixed, runtime, or relative"
            )
        item = {"key": key, "mode": mode}
        if mode == "fixed":
            item["value"] = _required_text(raw.get("value"), "value", key)
        elif mode == "relative":
            item["relative"] = _required_text(raw.get("relative"), "relative", key)
        out.append(item)
    return out


def _canonical_relative(value: str) -> str:
    token = value.strip().upper()
    return _RELATIVE_ALIASES.get(token, token)


def resolve_param_config(
    config: Any,
    supplied: dict[str, Any] | None,
    *,
    formats: dict[str, str] | None = None,
    now: date | datetime | None = None,
) -> dict[str, str]:
    """Resolve stored config over caller values, failing loud when incomplete.

    Extra caller values pass through for backwards compatibility and for replay
    placeholders added after the last configuration save.
    """
    validated = validate_param_config(config)
    values: dict[str, str] = {}
    for key, value in (supplied or {}).items():
        if isinstance(key, str) and isinstance(value, (str, int, float)) and not isinstance(value, bool):
            values[key] = str(value)
    at = now or datetime.now(timezone.utc)
    for item in validated:
        key, mode = item["key"], item["mode"]
        if mode == "runtime":
            if key not in values or not values[key].strip():
                raise RecordingParamError(f"missing runtime parameter: {key}")
        elif mode == "fixed":
            values[key] = item["value"]
        else:
            try:
                values[key] = resolve_descriptor(
                    {"relative": _canonical_relative(item["relative"]),
                     "format": (formats or {}).get(key)},
                    at,
                )
            except ValueError as exc:
                raise RecordingParamError(f"invalid relative parameter {key!r}: {exc}") from exc
    return values


__all__ = ["RecordingParamError", "resolve_param_config", "validate_param_config"]
