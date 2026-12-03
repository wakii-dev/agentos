"""Run-start check of typed recording parameters (spec teach-recorded-workflow-e2e
R-5 / D-5) — ONE check for both run doors.

Harness mapping (rules §0): **Validation** — the parameters a person (``POST /runs``)
or a schedule (``workflow.create_scheduled_run``) supplies are checked by the one
validator (``recording_params.validate_params``) BEFORE a shift exists, against every
recording a workflow's fetch ops are bound to. Only ``runtime`` and ``relative``
parameters are checked here: ``iterate`` values come from the map step's param-set
row and ``fixed`` ones are constant. A pending / unloadable recording or a legacy v1
list config is skipped — the replay still fails closed at send time
(``devices/replay_payload.py``), so nothing is silently accepted.

Also home of what both doors share: the tenant-scoped recording loader (the run
form's ``enrich_inputs_with_recording_params`` uses the same one), the schedule's
"now" in its own time zone, and the run's **parameter clock** (review MAP-1): the
instant + zone a run's ``relative`` parameters resolve against, taken ONCE when the
run is created and frozen into its inputs (``_param_clock``). Every device job of the
run (each map child, each retry) resolves against that clock at send time, so a
firing at 05:00 ICT on the 1st downloads last month in the schedule's zone and the
rows of one run can never straddle a month boundary.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .recording_param_checks import _INT_RE, _as_number
from .recording_params import ParamInvalid, RecordingParamError, normalize_schema, validate_params

#: Modes whose values reach a run from a person or a schedule (see ``workflow_inputs``).
CHECKED_MODES = ("runtime", "relative")
DEFAULT_SCHEDULE_TZ = "Asia/Ho_Chi_Minh"
#: Server-owned run input: ``{"at": <ISO 8601 with offset>, "tz": <IANA zone>}``.
PARAM_CLOCK_KEY = "_param_clock"


class ScheduleZoneError(ValueError):
    """The workflow's stored schedule zone is not an IANA zone — never guessed."""


class ParamClockInvalid(ValueError):
    """A run's ``_param_clock`` is present but malformed (server-owned: a bug)."""

RecordingLoader = Callable[[Any, Any], "dict | list | None"]


def recording_steps_loader(store, tenant_id: str) -> RecordingLoader:
    """Tenant-scoped ``(recording_id, skill_id) -> {recorded_steps, dynamic_param_config}``
    loader (the run form, the schedule preview and the run-start check). None on any
    miss (pending/absent, cross-tenant, malformed): the run form fail-opens, the check
    skips, and the replay still fail-closes on a genuinely missing value at run."""
    def _load(recording_id, skill_id):
        if not recording_id:
            return None
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT recorded_steps, dynamic_param_config FROM skill_recordings "
                "WHERE id=%s AND tenant_id=%s",
                (recording_id, tenant_id),
            )
        if not row:
            return None
        out = dict(row)
        for col in ("recorded_steps", "dynamic_param_config"):
            if isinstance(out.get(col), str):
                try:
                    out[col] = json.loads(out[col])
                except (json.JSONDecodeError, TypeError):
                    return None
        return out if isinstance(out.get("recorded_steps"), list) else None
    return _load


def _checked_schema(config: Any) -> dict | None:
    """The v2 schema restricted to :data:`CHECKED_MODES`; None for a legacy v1 list, an
    absent config or an unreadable one (the params route refuses those on write)."""
    if not isinstance(config, dict):
        return None
    try:
        schema = normalize_schema(config)
    except RecordingParamError:
        return None
    params = [p for p in schema["params"] if p["mode"] in CHECKED_MODES]
    return {**schema, "params": params} if params else None


def check_run_params(definition: dict, inputs: dict | None, load: RecordingLoader, *,
                     now: date | datetime | None = None, tz: str | None = None) -> None:
    """Validate run ``inputs`` against every bound recording's typed schema.

    Raises :class:`ParamInvalid` (``param_invalid`` / ``param_missing``) with
    ``loc = ["body", "inputs", key]`` on the first bad or missing value. Nothing is
    rewritten: the replay resolves the values again at send time against the run's
    frozen clock (pass the same ``now``/``tz`` here)."""
    from .ai.spec_inputs import recording_fetch_ops

    for op in recording_fetch_ops(definition if isinstance(definition, dict) else {}):
        row = load(op.get("recording_id"), op.get("skill_id"))
        schema = _checked_schema(row.get("dynamic_param_config")) if isinstance(row, dict) else None
        if schema is None:
            continue
        try:
            validate_params(schema, inputs or {}, now=now, tz=tz)
        except ParamInvalid as exc:
            raise ParamInvalid(exc.key, exc.reason, str(exc), code=exc.code,
                               loc=["body", "inputs", exc.key]) from exc


#: Declared ``definition.inputs`` types a run door types from text (declared name → the type
#: ``recording_param_checks._as_number`` reads). The form's value comes as text only when a
#: caller or a chat slot did not type it; every other declared type keeps its value.
_DECLARED_NUMBERS = {"integer": "integer", "int": "integer", "number": "number"}
#: What the Portal form takes as a number (``paramRules.ts`` NUM_RE); ``float`` alone also takes
#: ``1_000``.
_NUMBER_TEXT = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def typed_run_inputs(definition: Any, inputs: dict | None) -> dict:
    """``inputs`` with every declared number typed, BEFORE a run exists (#1916) — the one rule
    of the person and schedule doors (``POST /runs`` with the Portal form on it, the chat / MCP
    confirm, a schedule firing).

    A step's tool checks its own schema, so text reaching it fails the run late with that
    tool's words (``partnerId: '11' is not of type 'integer'``). Numeric text → the number
    (same validator as a recording's parameters, same result as the Portal form's value);
    anything else ⇒ :class:`ParamInvalid` naming the input, which each door answers as it does
    a bad recording parameter (422 on the field / asked back / terminal firing). A blank value
    is no value: the declared default typed (nothing else applies one at run start), else
    dropped so a guard reads it as absent, ``param_missing`` when required.
    Undeclared keys and other types are untouched; ``inputs`` itself is not modified."""
    out = dict(inputs or {})
    declared = definition.get("inputs") if isinstance(definition, dict) else None
    for item in declared if isinstance(declared, list) else ():
        ptype = _DECLARED_NUMBERS.get(str(item.get("type") or "").lower()) \
            if isinstance(item, dict) else None
        name = str(item.get("name") or "") if ptype else ""
        if out.get(name) is None:  # no such input, not a number, or nothing supplied
            continue
        label = item.get("label") or name
        loc = ["body", "inputs", name]
        value = out[name]
        if isinstance(value, str) and not value.strip():
            value = item.get("default")
            if value is None:
                if item.get("required"):
                    raise ParamInvalid(name, "required", f"thiếu đầu vào bắt buộc {label!r}",
                                       code="param_missing", loc=loc)
                del out[name]
                continue
        text = value.strip() if isinstance(value, str) else ""
        # whole text is read as whole for type number too: a float would round a long one
        kind = "integer" if _INT_RE.match(text) else ptype
        try:
            if text and kind == "number" and not _NUMBER_TEXT.match(text):
                raise ParamInvalid(name, "type")
            number = _as_number({"key": name, "type": kind}, value)
        except ParamInvalid as exc:
            word = "số nguyên" if ptype == "integer" else "số"
            raise ParamInvalid(name, exc.reason, f"đầu vào {label!r} phải là {word}",
                               loc=loc) from exc
        # the Portal sends 12 for "12.0": a whole number stays whole, also for type number
        whole = bool(text) and isinstance(number, float) and number.is_integer()
        out[name] = int(number) if whole else number
    return out


def schedule_zone(store, workflow_id: str, tenant_id: str) -> str:
    """The IANA zone of the workflow's schedule — the enabled row first (one per
    workflow), else the newest; :data:`DEFAULT_SCHEDULE_TZ` when the workflow has
    none. Tenant-scoped through the workflow row. A DB error propagates (the caller
    retries or fails loud); an unknown zone raises :class:`ScheduleZoneError`."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT s.timezone FROM workflow_schedules s JOIN workflows w "
               "ON w.id = s.workflow_id WHERE s.workflow_id = %s "
               "AND COALESCE(w.tenant_id, '') = %s "
               "ORDER BY s.enabled DESC, s.created_at DESC LIMIT 1",
            (workflow_id, tenant_id or ""))
    value = dict(row).get("timezone") if row else None
    name = value.strip() if isinstance(value, str) and value.strip() else DEFAULT_SCHEDULE_TZ
    try:
        ZoneInfo(name)
    except Exception as exc:  # ZoneInfoNotFoundError / ValueError: a bad stored key
        raise ScheduleZoneError(f"schedule time zone {name!r} of {workflow_id} is "
                                f"not a valid IANA zone") from exc
    return name


def schedule_now(store, workflow_id: str, tenant_id: str = "") -> datetime:
    """Now in the workflow's schedule zone (:func:`schedule_zone`)."""
    return datetime.now(ZoneInfo(schedule_zone(store, workflow_id, tenant_id)))


def param_clock(at: datetime) -> dict:
    """The frozen clock stamped into a run's inputs (``at`` must be tz-aware)."""
    zone = getattr(at.tzinfo, "key", None)
    if at.tzinfo is None or not zone:
        raise ParamClockInvalid("a run's parameter clock needs an IANA-zoned instant")
    return {"at": at.isoformat(), "tz": zone}


def clock_of(run_inputs: Any) -> tuple[datetime | None, str]:
    """``(instant, zone)`` a run's relative parameters resolve against: the frozen
    ``_param_clock`` when the run has one, else ``(None, DEFAULT_SCHEDULE_TZ)`` — now,
    in the default zone (a test replay, a run created before the clock existed). A
    malformed clock raises :class:`ParamClockInvalid` (never silently "now")."""
    stamp = run_inputs.get(PARAM_CLOCK_KEY) if isinstance(run_inputs, dict) else None
    if stamp is None:
        return None, DEFAULT_SCHEDULE_TZ
    try:
        at = datetime.fromisoformat(stamp["at"])
        zone = str(stamp["tz"])
        ZoneInfo(zone)
    except Exception as exc:  # KeyError/TypeError/ValueError/ZoneInfoNotFoundError
        raise ParamClockInvalid(f"malformed {PARAM_CLOCK_KEY}: {exc}") from exc
    if at.tzinfo is None:
        raise ParamClockInvalid(f"{PARAM_CLOCK_KEY}.at has no UTC offset")
    return at, zone


def run_start_clock(store, definition: dict, inputs: dict | None, *, tenant_id: str,
                    workflow_id: str, at: datetime | None = None) -> dict:
    """The run-start step a person's door shares (``POST /runs`` and the chat / MCP
    confirm, ``intent/dispatch.start_run``): now in the workflow's schedule zone, the
    typed check of ``inputs`` against that instant, and the frozen clock to stamp
    (:data:`PARAM_CLOCK_KEY`). Raises :class:`ScheduleZoneError` / ``ParamInvalid``;
    each door maps them to its own refusal.

    ``at`` (spec run-rerun D-3): an already-frozen instant to check against and stamp
    instead of now — a re-run of a shift keeps that shift's clock, so "last month"
    resolves as it first did. It must carry an IANA zone (:func:`param_clock`);
    None (default) = now, unchanged."""
    now = at if at is not None else schedule_now(store, workflow_id, tenant_id)
    if getattr(now.tzinfo, "key", None) is None:
        raise ParamClockInvalid("a frozen run-start instant needs an IANA zone")
    check_run_params(definition, inputs, recording_steps_loader(store, tenant_id),
                     now=now, tz=now.tzinfo.key)
    return param_clock(now)


__all__ = [
    "CHECKED_MODES", "PARAM_CLOCK_KEY", "ParamClockInvalid", "ScheduleZoneError",
    "check_run_params", "clock_of", "param_clock", "recording_steps_loader", "run_start_clock",
    "typed_run_inputs",
    "schedule_now", "schedule_zone",
]
