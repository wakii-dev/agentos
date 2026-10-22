"""Typed dynamic parameters of ONE recording — the single validator (spec
teach-recorded-workflow-e2e D-5 / R-5; contract
``contracts/schemas/recording-param-schema.schema.json``).

Harness mapping (rules §0): **Context** (what a recording needs to run, typed once on
``skill_recordings.dynamic_param_config``) + **Validation** (one deterministic check,
fail-loud, used by the params route, the run form inputs, the schedule, the chat form
card, the map step and ``devices/replay_payload.py`` at send time).

Shapes:

* ``schema_version`` 2 (this module's canonical form) — ``{schema_version, params[],
  expectations}``; every param ``{key, label, type, format, enum_values, required, mode,
  default, min, max, bind, check}``.
* legacy v1 — ``params[] = {key, mode: fixed|runtime|relative, value?, relative?}`` or a
  bare list of names. Still READ (:func:`normalize_schema` upgrades it in memory;
  nothing is written) and still resolved by :func:`resolve_param_config` exactly as
  before, so every pre-existing caller keeps its behaviour.

Values travel typed (ISO 8601 for dates); :func:`render_values` formats them only when
they are substituted into a step (:func:`apply_binds`). Relative dates use the grammar of
``relative_date.py`` (no second resolver) and are resolved in the schedule's time zone.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

from .recording_param_checks import (  # re-exported: ONE import for every caller
    LAST_MONTH_END, LAST_MONTH_START, PARAM_MODES, PARAM_TYPES, SCHEMA_VERSION, VALID_MODES,
    ParamInvalid, ParamSchemaError, RecordingParamError, _canonical_param, _canonical_relative,
    _coerce, _empty_schema, _render_one, validate_schema,
)
from .relative_date import resolve_descriptor, resolve_relative
from .skills.versioning import definition_hash

_PLACEHOLDER = "{{{{runtime.{key}}}}}"
_EXT_PLACEHOLDER = "${{{key}}}"
_PARAM_FIELDS = ("value", "url")

# ── legacy v1 (unchanged contract for existing callers) ─────────────────────

def _required_text(value: Any, field: str, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RecordingParamError(f"parameter {key!r} requires non-empty {field}")
    return value.strip()


def validate_param_config(params: Any) -> list[dict[str, str]]:
    """Validate and canonicalize the legacy v1 ``params[]`` contract."""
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


def _scalar_strings(supplied: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in (supplied or {}).items():
        if isinstance(key, str) and isinstance(value, (str, int, float)) and not isinstance(value, bool):
            out[key] = str(value)
    return out


def resolve_param_config(
    config: Any,
    supplied: dict[str, Any] | None,
    *,
    formats: dict[str, str] | None = None,
    now: date | datetime | None = None,
) -> dict[str, str]:
    """Resolve stored config over caller values, failing loud when incomplete.

    A v2 schema goes through :func:`validate_params` + :func:`render_values` (typed,
    formatted per param); a legacy v1 list keeps its exact former behaviour. Extra
    caller values pass through for backwards compatibility and for replay placeholders
    added after the last configuration save."""
    if isinstance(config, dict):
        schema = normalize_schema(config)
        values = _scalar_strings(supplied)
        values.update(render_values(schema, validate_params(schema, supplied or {}, now=now)))
        return values
    validated = validate_param_config(config)
    values = _scalar_strings(supplied)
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


# ── v2: read / upgrade ───────────────────────────────────────────────────────

def _derived_bind(key: str, steps: list[dict] | None) -> dict | None:
    """Where a legacy placeholder sits: the first step whose value/url names ``key``."""
    needles = (_PLACEHOLDER.format(key=key), _EXT_PLACEHOLDER.format(key=key))
    for step in steps or []:
        if not isinstance(step, dict) or not isinstance(step.get("seq"), int):
            continue
        for field in _PARAM_FIELDS:
            text = step.get(field)
            if isinstance(text, str) and any(n in text for n in needles):
                return {"step_seq": step["seq"], "field": field}
    return None


def _legacy_param(raw: Any, steps: list[dict] | None, formats: dict[str, str]) -> dict:
    from .ai.spec_inputs import humanize_param_name

    item = {"key": raw, "mode": "runtime"} if isinstance(raw, str) else raw
    key = item["key"]
    param = {"key": key, "label": humanize_param_name(key) or key, "type": "text",
             "required": True, "mode": item["mode"], "default": None,
             "bind": _derived_bind(key, steps)}
    if item["mode"] == "fixed":
        param["default"] = item["value"]
    elif item["mode"] == "relative":
        param.update(type="date", format=formats.get(key),
                     default={"relative": item["relative"].strip().upper()})
    return _canonical_param(param)


def normalize_schema(raw: Any, *, steps: list[dict] | None = None) -> dict:
    """Any stored shape → canonical ``schema_version`` 2 (in memory, nothing written).

    ``None``/empty → an empty schema; a v2 dict → its canonical copy; a legacy list
    (bare names or v1 objects) → typed params (``text``, a v1 ``relative`` becomes a
    ``date`` with the step's captured format), each bound to the step whose placeholder
    names it when ``steps`` are given. Raises :class:`RecordingParamError` for a shape
    that is neither."""
    if raw in (None, "", [], {}):
        return _empty_schema()
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise RecordingParamError(f"param config is not JSON: {exc}") from exc
        return normalize_schema(raw, steps=steps)
    if isinstance(raw, dict):
        if raw.get("schema_version") != SCHEMA_VERSION:
            raise RecordingParamError(
                f"unknown param schema_version {raw.get('schema_version')!r}")
        params = raw.get("params")
        if not isinstance(params, list):
            raise RecordingParamError("params must be an array")
        return {"schema_version": SCHEMA_VERSION,
                "params": [_canonical_param(p) for p in params if isinstance(p, dict)],
                "expectations": raw.get("expectations")}
    if not isinstance(raw, list):
        raise RecordingParamError("param config must be an object or an array")
    from .ai.spec_inputs import extract_recording_param_formats

    formats = extract_recording_param_formats(steps)
    v1 = iter(validate_param_config([r for r in raw if not isinstance(r, str)]))
    ordered = [r if isinstance(r, str) else next(v1) for r in raw]  # stored order kept
    return {"schema_version": SCHEMA_VERSION, "expectations": None,
            "params": [_legacy_param(r, steps, formats) for r in ordered]}


def merge_v1_params(stored: Any, items: Any, *, steps: list[dict] | None) -> dict:
    """A legacy v1 write applied ADDITIVELY onto the stored schema (review MAP-4) — the
    only way the v1 door may change a recording, so it can never downgrade a typed
    schema. Per v1 item: ``fixed`` / ``relative`` set that mode + value (a relative
    turns a non-date param into a ``date``); ``runtime`` turns a fixed/relative param
    back into a person-supplied one and leaves anything else as is (v1 cannot express
    ``iterate``, a type or a default — the v1 view shows iterate as runtime, so a
    GET→POST round trip changes nothing). A key the schema lacks is added the way a
    legacy list is read; params the v1 list omits are kept. The result goes through
    :func:`validate_schema` (``ParamSchemaError`` on any failure, never repaired)."""
    from .ai.spec_inputs import extract_recording_param_formats

    schema = normalize_schema(stored, steps=steps)
    by_key = {p["key"]: dict(p) for p in schema["params"]}
    order = list(by_key)
    formats = extract_recording_param_formats(steps)
    for item in validate_param_config(items):
        key, mode, param = item["key"], item["mode"], by_key.get(item["key"])
        if param is None:
            by_key[key] = _legacy_param(item, steps, formats)
            order.append(key)
        elif mode == "fixed":
            param.update(mode="fixed", default=item["value"])
        elif mode == "relative":
            param.update(mode="relative", default={"relative": item["relative"].upper()})
            if param["type"] not in ("date", "datetime"):
                param.update(type="date", format=formats.get(key))
        elif param["mode"] in ("fixed", "relative"):
            param.update(mode="runtime", default=None)
    return validate_schema({"schema_version": SCHEMA_VERSION, "expectations":
                            schema["expectations"], "params": [by_key[k] for k in order]},
                           steps=steps)


def param_schema_hash(schema: Any) -> str:
    """``sha256(canonical_json(normalized schema))`` — what test-replay evidence pins."""
    return definition_hash(normalize_schema(schema))


# ── v2: values ───────────────────────────────────────────────────────────────

def _now_in(now: date | datetime | None, tz: str | tzinfo | None) -> date | datetime:
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    at = now or datetime.now(timezone.utc)
    if zone is not None and isinstance(at, datetime):
        at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(zone)
    return at


def _relative_value(param: dict, descriptor: dict, at: date | datetime) -> str:
    try:
        day = resolve_relative(_canonical_relative(str(descriptor.get("relative"))), at)
    except ValueError as exc:
        raise ParamInvalid(param["key"], "relative", f"parameter {param['key']!r}: {exc}") from exc
    return _coerce(param, day)


def validate_params(schema: Any, values: dict | None, *, now: date | datetime | None = None,
                    tz: str | tzinfo | None = None) -> dict:
    """Resolve + type every declared parameter; the ONE value check.

    ``fixed`` = its default, always · ``runtime`` / ``iterate`` = the supplied value
    (``runtime`` falls back to its default) · ``relative`` = a supplied concrete value or
    descriptor, else the default descriptor, resolved against ``now`` in ``tz`` (the
    schedule's zone). A missing required value raises :class:`ParamInvalid`
    (``param_missing``/``required``); a bad one ``param_invalid`` with its reason. Only
    declared keys are returned, typed (dates ISO 8601)."""
    canonical = normalize_schema(schema)
    supplied = values or {}
    at = _now_in(now, tz)
    out: dict[str, Any] = {}
    for param in canonical["params"]:
        key, mode = param["key"], param["mode"]
        raw = param["default"] if mode == "fixed" else supplied.get(key)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raw = None if mode == "iterate" else param["default"]
        if raw is None:
            if param["required"]:
                raise ParamInvalid(key, "required", f"missing value for parameter {key!r}",
                                   code="param_missing")
            continue
        if isinstance(raw, dict) and "relative" in raw:
            out[key] = _relative_value(param, raw, at)
        else:
            out[key] = _coerce(param, raw)
    return out


def render_values(schema: Any, typed: dict) -> dict[str, str]:
    """Typed values → the strings typed into the page (``format`` applied)."""
    params = {p["key"]: p for p in normalize_schema(schema)["params"]}
    return {k: _render_one(params[k], v) if k in params else str(v) for k, v in typed.items()}


def apply_binds(steps: list[dict], schema: Any, rendered: dict[str, str]) -> list[dict]:
    """Copy of ``steps`` with every bound field substituted: the param's placeholder
    (``{{runtime.k}}`` / ``${k}``) when the field carries one, else the whole field."""
    by_seq: dict[int, list[dict]] = {}
    for param in normalize_schema(schema)["params"]:
        if isinstance(param.get("bind"), dict) and param["key"] in rendered:
            by_seq.setdefault(param["bind"].get("step_seq"), []).append(param)
    out: list[dict] = []
    for step in steps:
        copy = dict(step)
        for param in by_seq.get(step.get("seq"), []) if isinstance(step, dict) else []:
            key, field = param["key"], param["bind"]["field"]
            text, value = copy.get(field), rendered[key]
            needles = (_PLACEHOLDER.format(key=key), _EXT_PLACEHOLDER.format(key=key))
            if isinstance(text, str) and any(n in text for n in needles):
                for needle in needles:
                    text = text.replace(needle, value)
                copy[field] = text
            else:
                copy[field] = value
        out.append(copy)
    return out


# ── v2: one source for the run form, the schedule and the chat form card ─────

def workflow_inputs(schema: Any) -> list[dict]:
    """Declared workflow inputs for the parameters a PERSON supplies (``runtime``) or a
    schedule resolves (``relative``). ``fixed`` / ``iterate`` never reach a form: the
    first is constant, the second comes from the map step's param-set row."""
    out: list[dict] = []
    for p in normalize_schema(schema)["params"]:
        if p["mode"] not in ("runtime", "relative"):
            continue
        item = {"name": p["key"], "type": "string" if p["type"] == "text" else p["type"],
                "label": p["label"], "description": p["label"],
                "required": bool(p["required"]), "source": "user"}
        if p.get("format") and p["type"] in ("date", "datetime"):
            item["format"] = p["format"]
        if p["type"] == "enum":
            item["values"] = list(p.get("enum_values") or [])
        for bound in ("min", "max"):
            if p.get(bound) is not None:
                item[bound] = p[bound]
        if p["mode"] == "relative" and isinstance(p.get("default"), dict):
            item["default"] = {"relative": _canonical_relative(p["default"]["relative"]),
                               "format": p.get("format")}
        elif p.get("default") is not None:
            item["default"] = p["default"]
        out.append(item)
    return out


__all__ = [
    "LAST_MONTH_END", "LAST_MONTH_START", "PARAM_MODES", "PARAM_TYPES", "SCHEMA_VERSION",
    "ParamInvalid", "ParamSchemaError", "RecordingParamError",
    "apply_binds", "merge_v1_params", "normalize_schema", "param_schema_hash", "render_values",
    "resolve_param_config", "validate_param_config", "validate_params", "validate_schema",
    "workflow_inputs",
]

