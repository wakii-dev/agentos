"""Schedule date preview — the ONE computation behind both preview routes.

relative-date-inputs RD-5 + teach-recorded-workflow-e2e B-2: given a schedule's
``default_inputs`` (some of them relative-date descriptors), its cron and zone,
return what the next ``count`` firings will actually use. Each firing is resolved
by the SAME resolver the scheduled run uses (``relative_date.resolve_run_inputs``)
against that firing's instant — never ``now`` — so the preview and the run agree.

Callers:
* ``POST /workflows/{wf_id}/schedule/preview-dates`` (owned workflow, ``routes_workflows_schedule``)
* ``POST /v2/setup/schedule/preview-dates`` (workflow-less, the teach activation panel,
  ``routes_v2_setup``)

A malformed zone / cron / relative token is a 422 problem (never a wrong date).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

_DEFAULT_TZ = "Asia/Ho_Chi_Minh"
_STEP = dict(
    scope="workflow_schedule", phase="schedule_config",
    phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
    step_name="Xem trước lịch chạy", step_name_en="Preview schedule",
)


class SchedulePreviewBody(BaseModel):
    """relative-date-inputs (RD-5): preview what a schedule's relative-date inputs
    resolve to at the next firings. The cron + timezone drive the fire instants so
    the preview matches the actual run (resolving against ``now`` would drift across
    midnight). ``count`` (1..5) = how many upcoming firings to list."""
    default_inputs: dict = {}
    cron_expression: str | None = None
    timezone: str = _DEFAULT_TZ
    count: int = Field(1, ge=1, le=5)


def _problem(code: str, resource_id: str | None, **text):
    from .errors import workflow_problem
    return workflow_problem(code, resource_id=resource_id, **_STEP, **text)


def _fire_instants(cron: str, now: datetime, count: int, resource_id: str | None) -> list[datetime]:
    """The next ``count`` firings of ``cron`` after ``now`` (no cron ⇒ ``[now]``)."""
    if not cron:
        return [now]
    try:
        from croniter import croniter
        if not croniter.is_valid(cron):
            raise ValueError("invalid cron")
        it = croniter(cron, now)
        return [it.get_next(datetime) for _ in range(count)]
    except Exception:  # croniter raises several classes for a bad expression → one 422
        raise _problem(
            "INVALID_SCHEDULE", resource_id,
            detail="Không nhận diện được thời gian chạy từ biểu thức cron đã nhập.",
            detail_en="The run time could not be determined from the entered cron expression.",
            resolution="Nhập biểu thức cron hợp lệ gồm 5 phần, ví dụ: 0 8 * * 1-5.",
            resolution_en="Enter a valid five-part cron expression, for example: 0 8 * * 1-5.",
            step_task="Xác minh biểu thức cron hợp lệ.",
            step_task_en="Verify the cron expression is valid.", field="cron_expression",
        ) from None


def preview_schedule(body: SchedulePreviewBody, *, resource_id: str | None = None) -> dict:
    """``{resolved, next_fire, timezone, firings: [{at, resolved}]}`` — ``resolved`` /
    ``next_fire`` are the FIRST firing (back-compat); ``firings`` lists ``body.count``."""
    tz = (body.timezone or _DEFAULT_TZ).strip() or _DEFAULT_TZ
    try:
        zone = ZoneInfo(tz)
    except Exception:  # ZoneInfoNotFoundError / ValueError for a malformed key → one 422
        raise _problem(
            "INVALID_TIMEZONE", resource_id,
            detail=f"Múi giờ '{tz}' không hợp lệ.",
            detail_en=f"The timezone '{tz}' is not valid.",
            resolution="Nhập tên múi giờ hợp lệ, ví dụ: Asia/Ho_Chi_Minh, UTC.",
            resolution_en="Enter a valid timezone name, for example: Asia/Ho_Chi_Minh, UTC.",
            step_task="Xác minh múi giờ hợp lệ.", step_task_en="Verify the timezone is valid.",
            field="timezone",
        ) from None

    from services.runtime.relative_date import is_relative_descriptor, resolve_run_inputs
    inputs = dict(body.default_inputs or {})
    # Surface only the keys that WERE relative descriptors (the date previews) so the
    # UI renders one preview line per relative input; literals are the user's own.
    relative_keys = [k for k, v in inputs.items() if is_relative_descriptor(v)]
    firings = []
    for at in _fire_instants((body.cron_expression or "").strip(), datetime.now(zone),
                             body.count, resource_id):
        try:
            resolved_all = resolve_run_inputs(dict(inputs), at)
        except ValueError as exc:
            raise _problem(
                "INVALID_DATE_RANGE", resource_id, detail=str(exc), detail_en=str(exc),
                resolution="Kiểm tra lại các giá trị ngày tương đối (ví dụ: 'today', 'last_month')",
                resolution_en="Check the relative date values (e.g., 'today', 'last_month')",
                step_task="Xác minh giá trị ngày hợp lệ", step_task_en="Verify date values are valid",
            ) from exc
        firings.append({"at": at.isoformat(), "resolved": {k: resolved_all[k] for k in relative_keys}})
    return {"resolved": firings[0]["resolved"], "next_fire": firings[0]["at"],
            "timezone": tz, "firings": firings}
