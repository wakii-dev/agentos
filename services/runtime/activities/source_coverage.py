"""Trusted source-receipt helpers for dataset daily coverage."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from services.runtime.date_range_validation import find_date_range_pairs, parse_date

COVERAGE_MODE_RUN_INPUT = "run_input_range"
COVERAGE_MODE_PREVIOUS_DAY = "previous_day"
_MODES = frozenset({COVERAGE_MODE_RUN_INPUT, COVERAGE_MODE_PREVIOUS_DAY})


def _date_like(key: str) -> bool:
    folded = key.casefold()
    return "date" in folded or "ngay" in folded


def normalize_coverage_config(config: dict) -> tuple[str, str]:
    mode = str(config.get("coverage_mode") or "").strip()
    if mode not in _MODES:
        raise ValueError(
            "SOURCE_COVERAGE_UNDEFINED: choose run_input_range or previous_day"
        )
    timezone_name = str(config.get("timezone") or "Asia/Ho_Chi_Minh").strip()
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(
            f"SOURCE_COVERAGE_UNDEFINED: unknown timezone {timezone_name!r}"
        ) from exc
    return mode, timezone_name


def build_recording_receipt(
    *, recording_id: str, param_keys: list[str], dynamic_params: dict[str, Any],
    reference_at: Any, has_date_control: bool = False,
    requested_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build metadata-only evidence after a recording download completed."""
    if not reference_at:
        raise ValueError("SOURCE_COVERAGE_UNDEFINED: fetch reference time is unavailable")
    if isinstance(reference_at, datetime):
        reference = reference_at
    else:
        try:
            reference = datetime.fromisoformat(str(reference_at).replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "SOURCE_COVERAGE_UNDEFINED: fetch reference time is invalid"
            ) from exc
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    date_keys = [key for key in param_keys if _date_like(key)]
    return {
        "source_kind": "browser_recording",
        "recording_id": recording_id,
        "completed": True,
        "pagination_complete": True,
        "reference_at": reference.isoformat(),
        "date_param_keys": date_keys,
        "has_date_control": bool(has_date_control or date_keys),
        "date_params": {
            key: str(dynamic_params[key]) for key in date_keys if dynamic_params.get(key) is not None
        },
        "requested_date_params": {
            key: str((requested_params or {})[key])
            for key in date_keys if (requested_params or {}).get(key) is not None
        },
    }


def coverage_range(config: dict, receipt: dict) -> tuple[date, date]:
    """Resolve authoritative coverage and reject config/recording mismatches."""
    mode, timezone_name = normalize_coverage_config(config)
    if not isinstance(receipt, dict) or not receipt.get("completed"):
        raise ValueError("SOURCE_COVERAGE_UNDEFINED: completed fetch receipt is required")
    if receipt.get("pagination_complete") is not True:
        raise ValueError("SOURCE_COVERAGE_UNDEFINED: source completion is unverified")
    keys = [str(key) for key in (receipt.get("date_param_keys") or []) if key]
    pairs = find_date_range_pairs(keys)
    if mode == COVERAGE_MODE_RUN_INPUT:
        if len(pairs) != 1:
            raise ValueError(
                "SOURCE_DATE_MODE_MISMATCH: run_input_range requires exactly one "
                "From-To pair in the recording"
            )
        from_key, to_key = pairs[0]
        values = receipt.get("date_params") or {}
        requested = receipt.get("requested_date_params") or {}
        if any(str(requested.get(key)) != str(values.get(key)) for key in (from_key, to_key)):
            raise ValueError(
                "SOURCE_DATE_MODE_MISMATCH: runtime From-To values were not the values "
                "used by the recording"
            )
        start, end = parse_date(values.get(from_key)), parse_date(values.get(to_key))
        if start is None or end is None:
            raise ValueError(
                "SOURCE_COVERAGE_UNDEFINED: the recording's From-To values are missing or invalid"
            )
        if start > end:
            raise ValueError("SOURCE_COVERAGE_UNDEFINED: requested_start is after requested_end")
        return start, end
    if keys or receipt.get("has_date_control"):
        raise ValueError(
            "SOURCE_DATE_MODE_MISMATCH: previous_day cannot be used by a recording "
            "that accepts date parameters"
        )
    try:
        reference = datetime.fromisoformat(
            str(receipt.get("reference_at") or "").replace("Z", "+00:00")
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("SOURCE_COVERAGE_UNDEFINED: fetch reference time is invalid") from exc
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    previous = reference.astimezone(ZoneInfo(timezone_name)).date() - timedelta(days=1)
    return previous, previous


def validate_coverage_mode(
    config: dict, *, param_keys: list[str], has_date_control: bool,
) -> None:
    """Validate the configured writer mode against the currently taught recording."""
    mode, _ = normalize_coverage_config(config)
    date_keys = [key for key in param_keys if _date_like(key)]
    pairs = find_date_range_pairs(date_keys)
    if mode == COVERAGE_MODE_RUN_INPUT and len(pairs) != 1:
        raise ValueError(
            "SOURCE_DATE_MODE_MISMATCH: run_input_range requires exactly one dynamic "
            "From-To pair in the recording"
        )
    if mode == COVERAGE_MODE_PREVIOUS_DAY and (has_date_control or date_keys):
        raise ValueError(
            "SOURCE_DATE_MODE_MISMATCH: previous_day requires a recording with no date input"
        )


def recording_param_keys(raw_steps: Any) -> list[str]:
    from services.runtime.ai.spec_inputs import extract_recording_param_keys

    steps = raw_steps
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except (TypeError, ValueError):
            steps = []
    return extract_recording_param_keys(steps if isinstance(steps, list) else [])


def recording_has_date_control(raw_steps: Any) -> bool:
    steps = raw_steps
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except (TypeError, ValueError):
            steps = []
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict):
            continue
        tags = step.get("tags") or []
        if step.get("date_format") or step.get("field_type") == "date":
            return True
        if isinstance(tags, list) and "date_field" in tags:
            return True
    return any(_date_like(key) for key in recording_param_keys(steps))


__all__ = [
    "COVERAGE_MODE_PREVIOUS_DAY", "COVERAGE_MODE_RUN_INPUT", "build_recording_receipt",
    "coverage_range", "normalize_coverage_config", "recording_has_date_control",
    "recording_param_keys", "validate_coverage_mode",
]
