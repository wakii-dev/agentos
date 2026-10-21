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

Also home of the two lookups both doors share: the tenant-scoped recording loader
(the run form's ``enrich_inputs_with_recording_params`` uses the same one) and the
schedule's "now" in its own time zone.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .recording_params import ParamInvalid, RecordingParamError, normalize_schema, validate_params

logger = logging.getLogger("agentos.runtime.run_param_check")

#: Modes whose values reach a run from a person or a schedule (see ``workflow_inputs``).
CHECKED_MODES = ("runtime", "relative")
DEFAULT_SCHEDULE_TZ = "Asia/Ho_Chi_Minh"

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
    rewritten: the replay resolves the values again at send time."""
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


def schedule_now(store, workflow_id: str) -> datetime:
    """The firing time in the workflow's schedule zone (latest schedule row); the
    default zone when the lookup fails or the stored zone is unknown (logged)."""
    tz_name = DEFAULT_SCHEDULE_TZ
    try:
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT timezone FROM workflow_schedules WHERE workflow_id=%s "
                "ORDER BY created_at DESC LIMIT 1", (workflow_id,))
        value = dict(row).get("timezone") if row else None
        if isinstance(value, str) and value.strip():
            tz_name = value.strip()
    except Exception as exc:  # noqa: BLE001 - tz lookup best-effort; default ICT
        logger.warning("schedule tz lookup failed (wf=%s): %s — using %s",
                       workflow_id, exc, tz_name)
    try:
        return datetime.now(ZoneInfo(tz_name))
    except Exception as exc:  # noqa: BLE001 - unknown tz string → default ICT
        logger.warning("bad schedule tz %r (wf=%s): %s — using %s",
                       tz_name, workflow_id, exc, DEFAULT_SCHEDULE_TZ)
        return datetime.now(ZoneInfo(DEFAULT_SCHEDULE_TZ))


__all__ = ["CHECKED_MODES", "check_run_params", "recording_steps_loader", "schedule_now"]
