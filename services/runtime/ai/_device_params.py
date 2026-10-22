"""Typed parameter proposals of a device step (spec ``teach-recorded-workflow-e2e`` R-5, Q2)
— split from ``_device_map`` (at its 500-LOC budget; no behaviour change), which re-exports
:func:`param_proposals`.

Harness mapping (rules §0): **Validation** — every proposed parameter goes through the ONE
validator, ``recording_params.validate_schema``; a proposal it refuses is dropped, never
repaired by guessing — + **Context** (a run period the person named sets the relative date
defaults). Pure + deterministic, no I/O. Nothing here is specific to any business process.
"""
from __future__ import annotations

from typing import Any

from services.runtime.recording_params import (
    LAST_MONTH_END,
    LAST_MONTH_START,
    PARAM_TYPES,
    RecordingParamError,
    validate_schema,
)

from ._intake_build_parts import slugify

#: Keys the spec names for the two ends of a period (R-5, Q2) — a ``range`` marker
#: from the analysis wins; these are the documented fallbacks.
_RANGE_KEYS = {"date_from": "start", "from_date": "start", "date_to": "end", "to_date": "end"}
_RANGE_DEFAULTS = {"start": LAST_MONTH_START, "end": LAST_MONTH_END}
#: A proposal is checked with a placeholder bind (the recording's ``seq`` does not exist
#: until the person records it); only the bind is placeholder, never the rest.
_PROBE_BIND = {"step_seq": 0, "field": "value"}


def _text(value: Any, limit: int = 200) -> str:
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) \
        and not isinstance(value, bool) else ""


def _key(raw: Any) -> str:
    key = slugify(_text(raw, 64), fallback="")
    return key if key and key[0].isalpha() else ""


def _checked(param: dict[str, Any]) -> dict[str, Any] | None:
    """``param`` when the ONE validator accepts it (with a placeholder bind)."""
    try:
        validate_schema({"schema_version": 2, "expectations": None,
                         "params": [{**param, "bind": dict(_PROBE_BIND), "check": None}]})
    except RecordingParamError:
        return None
    return param


def _side(raw: dict[str, Any]) -> str:
    """``start`` / ``end`` of a date param: its ``range`` marker, else a documented key."""
    return str(raw.get("range") or "").strip().lower() or _RANGE_KEYS.get(_key(raw.get("key")), "")


def _proposal(raw: Any, period: dict[str, str] | None = None,
              single_date: bool = True, side: str = "") -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    key = _key(raw.get("key"))
    ptype = str(raw.get("type") or "text").strip().lower()
    if not key or ptype not in PARAM_TYPES or ptype == "enum":
        return None  # an enum without its values is not a proposal, it is a question
    param: dict[str, Any] = {
        "key": key, "label": _text(raw.get("label"), 120) or key, "type": ptype,
        "format": _text(raw.get("format"), 32) or None, "enum_values": None,
        "required": True, "mode": "runtime", "default": None, "min": None, "max": None}
    side = side or _side(raw)
    if ptype in ("date", "datetime"):
        # The run period the person named ("tháng trước", "hôm qua", …) wins; a range
        # end without one keeps the Q2 default (last month). The ONLY date of a step with
        # a named period is the period's start (a month / day picker); an unmarked PAIR is
        # a from–to range in its declared order (``param_proposals``); three or more
        # unmarked dates get no default — never "every date = the start" (a silent wrong
        # "Đến ngày").
        bounds = ({"start": period["start"], "end": period["end"]} if period
                  else _RANGE_DEFAULTS)
        token = bounds.get(side) or (period["start"] if period and single_date else None)
        if token:
            param.update(mode="relative", default={"relative": token})
    return _checked(param) or _checked({**param, "format": None})


def _period_range(period: dict[str, str]) -> list[dict[str, Any]]:
    """``date_from`` / ``date_to`` proposals for a step that names no date field but
    runs over a named period (the person binds them to the recorded fields)."""
    out = []
    for key, label, side in (("date_from", "Từ ngày", "start"), ("date_to", "Đến ngày", "end")):
        param = _checked({
            "key": key, "label": label, "type": "date", "format": None, "enum_values": None,
            "required": True, "mode": "relative", "default": {"relative": period[side]},
            "min": None, "max": None})
        if param:
            out.append(param)
    return out


def param_proposals(ds: Any, iterate: dict[str, Any] | None = None,
                    period: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Typed parameter proposals for a device step (R-5): the source's ``params`` (a date
    range ⇒ ``date`` + ``relative`` "last month", Q2) and, for a map, the iterate key as
    an ``enum`` in ``iterate`` mode. ``period`` — the run period the analysis grounded
    (``_analysis_grounding.analysis_period``) — sets the relative defaults of the dates,
    and proposes a from–to pair when the step names no date at all. Each passed the ONE
    validator; ``bind`` is left for the person to set on the recorded step (the step does
    not exist yet)."""
    out: list[dict[str, Any]] = []
    keys: set[str] = set()
    if iterate and iterate["rows"]:
        param = _checked({
            "key": iterate["key"], "label": iterate["label"], "type": "enum", "format": None,
            "enum_values": [r["value"] for r in iterate["rows"]], "required": True,
            "mode": "iterate", "default": None, "min": None, "max": None})
        if param:
            out.append(param)
            keys.add(param["key"])
        for extra in iterate.get("extra_keys") or []:
            values = list(dict.fromkeys(r["extra"][extra] for r in iterate["rows"]
                                        if (r.get("extra") or {}).get(extra)))
            param = _checked({
                "key": extra, "label": extra, "type": "enum", "format": None,
                "enum_values": values, "required": True, "mode": "iterate", "default": None,
                "min": None, "max": None}) if values else None
            if param and extra not in keys:
                out.append(param)
                keys.add(extra)
    raws = [r for r in (ds.get("params") if isinstance(ds, dict) else None) or []
            if isinstance(r, dict)]
    dates = [r for r in raws if str(r.get("type") or "").strip().lower() in ("date", "datetime")]
    single = len(dates) <= 1 or all(_side(r) for r in dates)
    # An unmarked pair of dates is a from–to range in the order the step declares it.
    pair = {id(r): s for r, s in zip(dates, ("start", "end"))} \
        if len(dates) == 2 and not any(_side(r) for r in dates) else {}
    for raw in raws:
        param = _proposal(raw, period, single, pair.get(id(raw), ""))
        if param and param["key"] not in keys:
            out.append(param)
            keys.add(param["key"])
    if period and not any(p["type"] in ("date", "datetime") for p in out):
        out += [p for p in _period_range(period) if p["key"] not in keys]
    return out


__all__ = ["param_proposals"]
