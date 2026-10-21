"""Strict checks + typed coercion behind :mod:`services.runtime.recording_params`
(spec teach-recorded-workflow-e2e D-5 / R-5).

Split out of ``recording_params`` for the size budget (rules §6.2) — it is the SAME
validator: callers import from ``recording_params``, which re-exports everything public
here. Harness component: **Validation** (deterministic, fail-loud, every failure named
with a ``TeachRecordedErrorCode`` + reason, never repaired).
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

from .relative_date import _ALLOWED_FORMATS, render_date, resolve_relative

SCHEMA_VERSION = 2
PARAM_TYPES: tuple[str, ...] = (
    "text", "number", "integer", "date", "datetime", "enum", "boolean")
PARAM_MODES: tuple[str, ...] = ("fixed", "runtime", "relative", "iterate")
VALID_MODES = frozenset({"fixed", "runtime", "relative"})  # legacy v1 vocabulary
#: Q2 (B 2026-10-21): a date range defaults to "last month" — documented constants the
#: composer / Portal propose for ``date_from`` / ``date_to``; the validator never invents
#: a default ("rejected, never repaired").
LAST_MONTH_START = "M-1:SOM"
LAST_MONTH_END = "M-1:EOM"
#: Contract bounds (``recording-param-schema.schema.json``).
#: Upper-case is admitted only so legacy placeholder keys (``from_Date``) round-trip
#: GET -> PUT; new keys are proposed snake_case (S1-I decision, spec D-19).
KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
MAX_PARAMS = 50
MAX_LABEL = 120
MAX_TEXT = 512
MAX_FORMAT = 32
MAX_ENUM_VALUES = 200
MAX_ENUM_VALUE = 200
MAX_COLUMNS = 200
FILE_KINDS = frozenset({"xlsx", "xls", "csv", "pdf", "json"})
BIND_FIELDS = frozenset({"value", "url"})
CHECK_OPS = frozenset({"equals", "contains"})
#: Time part of a ``datetime`` format (``dd/MM/yyyy HH:mm``); the date part is the
#: ``relative_date`` whitelist, so no arbitrary string ever reaches a formatter.
TIME_FORMATS = frozenset({"HH:mm", "HH:mm:ss"})

_RELATIVE_ALIASES = {
    "TODAY": "D0",
    "YESTERDAY": "D-1",
    "MTD": "M0:SOM",
    "WTD": "W0:SOW",
    "YTD": "Y0:SOY",
}
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INT_RE = re.compile(r"^[+-]?\d+$")
_FORMAT_TOKENS = (("yyyy", r"(?P<y>\d{4})"), ("MM", r"(?P<m>\d{2})"), ("dd", r"(?P<d>\d{2})"),
                  ("HH", r"(?P<H>\d{2})"), ("mm", r"(?P<i>\d{2})"), ("ss", r"(?P<s>\d{2})"),
                  ("M", r"(?P<m>\d{1,2})"), ("d", r"(?P<d>\d{1,2})"))


class RecordingParamError(ValueError):
    """Invalid configuration or unresolved required runtime value."""


class ParamInvalid(RecordingParamError):
    """One named parameter failure. ``code`` ∈ {param_invalid, param_missing,
    recording_invalid} (``TeachRecordedErrorCode``); ``reason`` ∈ {type, enum, min, max,
    format, relative, required, duplicate, bind, check} (``CodedFieldError.reason``)."""

    def __init__(self, key: str, reason: str, message: str = "", *,
                 code: str = "param_invalid", loc: list | None = None) -> None:
        self.key, self.reason, self.code = key, reason, code
        self.loc = list(loc) if loc else ["body", "params", key]
        super().__init__(message or f"parameter {key!r}: {reason}")

    def field_error(self) -> dict:
        """One ``CodedFieldError`` item of a 422 ``detail`` list."""
        return {"loc": self.loc, "msg": str(self), "type": self.code,
                "key": self.key or None, "reason": self.reason}


class ParamSchemaError(RecordingParamError):
    """Every failure of one schema, collected (the route answers them all at once)."""

    def __init__(self, errors: list[ParamInvalid]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(str(e) for e in self.errors))

    def field_errors(self) -> list[dict]:
        return [e.field_error() for e in self.errors]


def _canonical_relative(value: str) -> str:
    token = value.strip().upper()
    return _RELATIVE_ALIASES.get(token, token)


def _empty_schema() -> dict:
    return {"schema_version": SCHEMA_VERSION, "params": [], "expectations": None}


def _canonical_param(raw: dict) -> dict:
    return {"key": raw.get("key"), "label": raw.get("label"), "type": raw.get("type"),
            "format": raw.get("format"), "enum_values": raw.get("enum_values"),
            "required": raw.get("required"), "mode": raw.get("mode"),
            "default": raw.get("default"), "min": raw.get("min"), "max": raw.get("max"),
            "bind": raw.get("bind"), "check": raw.get("check")}


# ── v2: strict schema validation (the PUT boundary) ─────────────────────────

def _valid_format(param_type: str, fmt: Any) -> bool:
    if fmt is None:
        return True
    if not isinstance(fmt, str) or len(fmt) > MAX_FORMAT:
        return False
    if param_type == "datetime":
        day, _, clock = fmt.partition(" ")
        return day in _ALLOWED_FORMATS and (not clock or clock in TIME_FORMATS)
    return param_type != "date" or fmt in _ALLOWED_FORMATS


def _relative_token_ok(default: Any) -> bool:
    if not isinstance(default, dict) or set(default) != {"relative"}:
        return False
    token = default.get("relative")
    if not isinstance(token, str):
        return False
    try:
        resolve_relative(_canonical_relative(token), date(2000, 1, 1))
    except ValueError:
        return False
    return True


def _seq_ref_error(ref: Any, *, kind: str, key: str, loc: list,
                   seqs: set[int] | None) -> ParamInvalid | None:
    field, allowed = ("field", BIND_FIELDS) if kind == "bind" else ("op", CHECK_OPS)
    seq = ref.get("step_seq") if isinstance(ref, dict) else None
    if (not isinstance(ref, dict) or set(ref) != {"step_seq", field}
            or isinstance(seq, bool) or not isinstance(seq, int) or seq < 0
            or ref.get(field) not in allowed):
        return ParamInvalid(key, kind, f"parameter {key!r}: malformed {kind}", loc=loc)
    if seqs is not None and seq not in seqs:
        return ParamInvalid(key, kind, f"parameter {key!r}: {kind} points at step {seq}, "
                            "which this recording does not have",
                            code="recording_invalid", loc=loc)
    return None


def _param_errors(p: dict, i: int, seen: set[str], seqs: set[int] | None) -> list[ParamInvalid]:
    loc = ["body", "params", i]
    key = p.get("key") if isinstance(p.get("key"), str) else ""

    def bad(reason: str, field: str, msg: str) -> ParamInvalid:
        return ParamInvalid(key, reason, f"parameter {key or i!r}: {msg}", loc=[*loc, field])

    errs: list[ParamInvalid] = []
    if not KEY_RE.match(key):
        errs.append(bad("format", "key", f"key must be an ASCII identifier {KEY_RE.pattern}"))
    elif key in seen:
        errs.append(bad("duplicate", "key", "duplicate key"))
    seen.add(key)
    label, ptype, mode = p.get("label"), p.get("type"), p.get("mode")
    if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL:
        errs.append(bad("format", "label", f"label must be 1..{MAX_LABEL} characters"))
    if ptype not in PARAM_TYPES:
        return [*errs, bad("type", "type", f"unknown type {ptype!r}")]
    if mode not in PARAM_MODES:
        errs.append(bad("type", "mode", f"unknown mode {mode!r}"))
    if not isinstance(p.get("required"), bool):
        errs.append(bad("type", "required", "required must be true or false"))
    if not _valid_format(ptype, p.get("format")):
        errs.append(bad("format", "format", f"unsupported {ptype} format {p.get('format')!r}"))
    values = p.get("enum_values")
    if ptype == "enum" and not (
            isinstance(values, list) and 0 < len(values) <= MAX_ENUM_VALUES
            and all(isinstance(v, str) and len(v) <= MAX_ENUM_VALUE for v in values)):
        errs.append(bad("enum", "enum_values", "an enum needs a non-empty list of values"))
    for bound in ("min", "max"):
        value = p.get(bound)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            errs.append(bad("type", bound, f"{bound} must be a number"))
    if (isinstance(p.get("min"), (int, float)) and isinstance(p.get("max"), (int, float))
            and p["min"] > p["max"]):
        errs.append(bad("min", "min", "min is greater than max"))
    if errs:
        return errs
    default = p.get("default")
    if mode == "relative":
        if ptype not in ("date", "datetime") or not _relative_token_ok(default):
            errs.append(bad("relative", "default",
                            "relative needs a date/datetime type and a {relative} default"))
    elif mode == "iterate" and default is not None:
        errs.append(bad("type", "default", "an iterate parameter takes no default"))
    elif mode == "fixed" and default is None:
        errs.append(bad("required", "default", "a fixed parameter needs its value"))
    elif default is not None:
        try:
            _coerce(p, default)
        except ParamInvalid as exc:
            errs.append(bad(exc.reason, "default", f"default: {exc}"))
    if p.get("bind") is None and p.get("check") is None:
        errs.append(bad("bind", "bind", "binds no step and checks none — it would do nothing"))
    for kind in ("bind", "check"):
        if p.get(kind) is not None:
            err = _seq_ref_error(p[kind], kind=kind, key=key, loc=[*loc, kind], seqs=seqs)
            if err:
                errs.append(err)
    return errs


def _expectation_errors(exp: Any) -> list[ParamInvalid]:
    if exp is None:
        return []

    def bad(field: str) -> ParamInvalid:
        return ParamInvalid("", "type", f"expectations.{field} is malformed",
                            loc=["body", "expectations", field])

    if not isinstance(exp, dict):
        return [bad("$")]
    errs = [bad(k) for k in exp if k not in ("file_kind", "required_columns", "row_range",
                                             "account_check")]
    if exp.get("file_kind") is not None and exp["file_kind"] not in FILE_KINDS:
        errs.append(bad("file_kind"))
    cols = exp.get("required_columns", [])
    if not (isinstance(cols, list) and len(cols) <= MAX_COLUMNS and all(
            isinstance(c, str) and 0 < len(c) <= MAX_ENUM_VALUE for c in cols)):
        errs.append(bad("required_columns"))
    rr = exp.get("row_range")
    if rr is not None:
        bounds = [rr.get(b) for b in ("min", "max")] if isinstance(rr, dict) else [-1]
        if (not isinstance(rr, dict) or set(rr) - {"min", "max"} or any(
                b is not None and (isinstance(b, bool) or not isinstance(b, int) or b < 0)
                for b in bounds) or (None not in bounds and bounds[0] > bounds[1])):
            errs.append(bad("row_range"))
    if "account_check" in exp and not isinstance(exp["account_check"], bool):
        errs.append(bad("account_check"))
    return errs


def validate_schema(raw: Any, *, steps: list[dict] | None = None) -> dict:
    """Strict check of a v2 schema (``PUT /recordings/{id}/params``); returns its
    canonical form. Collects every failure into :class:`ParamSchemaError` — never
    repairs. With ``steps``, a ``bind``/``check`` to a ``seq`` the recording lacks is
    ``recording_invalid``."""
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise ParamSchemaError([ParamInvalid("", "type", "schema_version must be 2",
                                             loc=["body", "schema_version"])])
    extra = set(raw) - {"schema_version", "params", "expectations"}
    params = raw.get("params")
    if extra or not isinstance(params, list) or len(params) > MAX_PARAMS:
        raise ParamSchemaError([ParamInvalid(
            "", "type", f"params must be an array of at most {MAX_PARAMS} (no extra keys)",
            loc=["body", "params"])])
    seqs = None if steps is None else {
        s["seq"] for s in steps if isinstance(s, dict) and isinstance(s.get("seq"), int)}
    allowed = set(_canonical_param({}))
    errs: list[ParamInvalid] = []
    seen: set[str] = set()
    for i, p in enumerate(params):
        if not isinstance(p, dict) or set(p) - allowed:
            errs.append(ParamInvalid("", "type", f"params[{i}] has unknown fields",
                                     loc=["body", "params", i]))
            continue
        errs.extend(_param_errors(p, i, seen, seqs))
    errs.extend(_expectation_errors(raw.get("expectations")))
    if errs:
        raise ParamSchemaError(errs)
    return {"schema_version": SCHEMA_VERSION, "expectations": raw.get("expectations"),
            "params": [_canonical_param(p) for p in params]}


# ── v2: values ───────────────────────────────────────────────────────────────

def _parse_formatted(text: str, fmt: str) -> datetime | None:
    pattern, rest = "", fmt
    while rest:
        for token, group in _FORMAT_TOKENS:
            if rest.startswith(token) and f"?P<{group[4]}>" not in pattern:
                pattern, rest = pattern + group, rest[len(token):]
                break
        else:
            pattern, rest = pattern + re.escape(rest[0]), rest[1:]
    match = re.fullmatch(pattern, text)
    if not match:
        return None
    g = {k: int(v) for k, v in match.groupdict().items()}
    try:
        return datetime(g["y"], g["m"], g["d"], g.get("H", 0), g.get("i", 0), g.get("s", 0))
    except (KeyError, ValueError):
        return None


def _as_number(param: dict, value: Any) -> int | float:
    key, integer = param["key"], param["type"] == "integer"
    if isinstance(value, bool):
        raise ParamInvalid(key, "type", f"parameter {key!r}: expected a number")
    if isinstance(value, str):
        text = value.strip()
        if integer and not _INT_RE.match(text):
            raise ParamInvalid(key, "type", f"parameter {key!r}: expected an integer")
        try:
            value = int(text) if integer else float(text)
        except ValueError as exc:
            raise ParamInvalid(key, "type", f"parameter {key!r}: expected a number") from exc
    if not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
        raise ParamInvalid(key, "type", f"parameter {key!r}: expected a number")
    if integer:
        if isinstance(value, float) and not value.is_integer():
            raise ParamInvalid(key, "type", f"parameter {key!r}: expected an integer")
        value = int(value)
    for bound, beyond in (("min", lambda b: value < b), ("max", lambda b: value > b)):
        if param.get(bound) is not None and beyond(param[bound]):
            raise ParamInvalid(key, bound, f"parameter {key!r}: {value} is outside {bound} "
                               f"{param[bound]}")
    return value


def _as_moment(param: dict, value: Any) -> str:
    key, is_date = param["key"], param["type"] == "date"
    moment: datetime | date | None = None
    if isinstance(value, datetime):
        moment = value.date() if is_date else value
    elif isinstance(value, date):
        moment = value if is_date else datetime(value.year, value.month, value.day)
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            moment = date.fromisoformat(text) if is_date else datetime.fromisoformat(text)
        except ValueError:
            parsed = _parse_formatted(text, param["format"]) if param.get("format") else None
            moment = (parsed.date() if is_date else parsed) if parsed else None
    if moment is None:
        raise ParamInvalid(key, "format", f"parameter {key!r}: {value!r} is not an ISO 8601 "
                           f"{param['type']} (or {param.get('format') or 'ISO'})")
    return moment.isoformat() if is_date else moment.isoformat(timespec="seconds")


def _coerce(param: dict, value: Any) -> Any:
    """One value → its typed form, or :class:`ParamInvalid` naming the reason."""
    key, ptype = param["key"], param["type"]
    if ptype in ("number", "integer"):
        return _as_number(param, value)
    if ptype in ("date", "datetime"):
        return _as_moment(param, value)
    if ptype == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise ParamInvalid(key, "type", f"parameter {key!r}: expected true or false")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise ParamInvalid(key, "type", f"parameter {key!r}: expected text")
    if ptype == "enum":
        if value not in (param.get("enum_values") or []):
            raise ParamInvalid(key, "enum", f"parameter {key!r}: {value!r} is not an allowed value")
        return value
    if len(value) > MAX_TEXT:
        raise ParamInvalid(key, "max", f"parameter {key!r}: longer than {MAX_TEXT} characters")
    if _CONTROL_RE.search(value):
        raise ParamInvalid(key, "format", f"parameter {key!r}: contains control characters")
    return value


def _render_one(param: dict, value: Any) -> str:
    ptype, fmt = param["type"], param.get("format")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if ptype == "date" and isinstance(value, str) and fmt:
        return render_date(date.fromisoformat(value), fmt)
    if ptype == "datetime" and isinstance(value, str) and fmt:
        moment = datetime.fromisoformat(value)
        day, _, clock = fmt.partition(" ")
        text = render_date(moment.date(), day)
        if clock:
            text += " " + clock.replace("HH", f"{moment.hour:02d}").replace(
                "mm", f"{moment.minute:02d}").replace("ss", f"{moment.second:02d}")
        return text
    return str(value)
