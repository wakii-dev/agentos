"""Workflow schedule routes — /workflows/{wf_id}/schedule* endpoints.

Split out of ``routes_workflows`` for the 400-LOC route budget (TD-0041). The five
schedule handlers, their request models, cron validation, the schedule error helpers,
and the Temporal mode-reconcile helper live here VERBATIM under the SAME
``APIRouter(prefix="/workflows")`` so the registered route surface is byte-identical.

Shared workflow helpers are resolved lazily from ``routes_workflows`` at call time,
preserving monkeypatch visibility without an import cycle.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ._dataset_read_access import authorize_stored_workflow_schedule
from .auth import Principal, current_principal, require_permission, tenant_of
from .config import get_require_temporal
from .errors import canonical_errors
logger = logging.getLogger("agentos.api.routes_workflows_schedule")
router = APIRouter(prefix="/workflows", tags=["workflows"])


def _get_store():
    """Resolve the app store via ``routes_workflows`` at call time. Lazy import avoids
    an import cycle; call-time attribute lookup keeps ``monkeypatch.setattr(
    routes_workflows, "_get_store", ...)`` observable from the moved schedule handlers."""
    from . import routes_workflows
    return routes_workflows._get_store()


async def _get_temporal_client():
    """Resolve the Temporal client via ``routes_workflows`` at call time (mirrors
    ``_get_store`` — lazy import + call-time lookup so a monkeypatched client is used)."""
    from . import routes_workflows
    return await routes_workflows._get_temporal_client()


def _assert_owned(store, wf_id: str, tenant_id: str) -> None:
    """Delegate to the shared tenant-ownership 404 guard in ``routes_workflows``."""
    from . import routes_workflows
    return routes_workflows._assert_owned(store, wf_id, tenant_id)
# ── Models ─────────────────────────────────────────────────────

class ScheduleCreateBody(BaseModel):
    cron_expression: str
    timezone: str = "Asia/Ho_Chi_Minh"
    default_inputs: dict = {}
    enabled: bool = True


class ScheduleUpdateBody(BaseModel):
    cron_expression: str | None = None
    timezone: str | None = None
    enabled: bool | None = None
    default_inputs: dict | None = None
    # R-3/R-4 (Issue 3+4): edit the run mode + schedule from the completion screen.
    # ``schedule`` is a NATURAL-LANGUAGE string (e.g. "hằng ngày lúc 8h") parsed
    # SERVER-SIDE via parse_schedule — the client must NOT compute the cron. On a
    # mode flip the route reconciles enabled/cron + the Temporal schedule.
    schedule_mode: Literal["auto", "manual"] | None = None
    schedule: str | None = None


class SchedulePreviewBody(BaseModel):
    """relative-date-inputs (RD-5): preview what a schedule's relative-date inputs
    resolve to at the NEXT firing. The cron + timezone drive the next-fire instant so
    the preview matches the actual run (resolving against ``now`` would drift across
    midnight)."""
    default_inputs: dict = {}
    cron_expression: str | None = None
    timezone: str = "Asia/Ho_Chi_Minh"


# ── Helpers ───────────────────────────────────────────────────

def _validate_cron(expr: str) -> bool:
    """Cron expression validation (5 fields: min hour dom month dow) with range checks."""
    parts = expr.strip().split()
    if len(parts) != 5:
        return False
    field_re = re.compile(r'^(\*|[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*)(/[0-9]+)?$')
    ranges = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
    for part, (lo, hi) in zip(parts, ranges):
        if not field_re.match(part):
            return False
        for num in re.findall(r'\d+', part):
            if not (lo <= int(num) <= hi):
                return False
    return True


# ── Schedules ────────────────────────────────────────────────────────────────

def _invalid_schedule_error(wf_id: str):
    from .error_models import ErrorContext, ErrorLocation
    from .errors import AppException

    return AppException(
        "INVALID_CRON_EXPRESSION",
        detail="Biểu thức lịch chạy không đúng định dạng cron.",
        detail_en="The schedule expression is not a valid cron expression.",
        resolution="Kiểm tra và nhập lại lịch theo định dạng gồm 5 phần, ví dụ: 0 8 * * 1-5.",
        resolution_en="Enter a five-part cron expression, for example: 0 8 * * 1-5.",
        location=ErrorLocation(
            scope="workflow_schedule", resource_id=wf_id, field="cron_expression",
            json_pointer="/cron_expression",
        ),
        context=ErrorContext(
            phase_label="Cấu hình lịch chạy", step_name="Thiết lập lịch chạy",
            step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
        ),
        context_en=ErrorContext(
            phase_label="Schedule configuration", step_name="Configure schedule",
            step_task="Set when the workflow starts automatically.",
        ),
    )


def _invalid_natural_language_schedule_error(wf_id: str, *, required: bool = False):
    from .error_models import ErrorContext, ErrorLocation
    from .errors import AppException

    if required:
        detail = "Cần nhập lịch chạy khi chọn chế độ tự động."
        detail_en = "A schedule is required when automatic mode is selected."
    else:
        detail = "Không nhận diện được thời gian chạy từ nội dung đã nhập."
        detail_en = "The run time could not be determined from the entered schedule."

    return AppException(
        "INVALID_SCHEDULE",
        detail=detail,
        detail_en=detail_en,
        resolution="Nhập rõ tần suất và thời gian chạy, ví dụ: mỗi ngày lúc 8 giờ sáng.",
        resolution_en="Enter a clear frequency and time, for example: daily at 8am.",
        location=ErrorLocation(
            scope="workflow_schedule", resource_id=wf_id, field="schedule",
            json_pointer="/schedule",
        ),
        context=ErrorContext(
            phase_label="Cấu hình lịch chạy", step_name="Chỉnh sửa lịch chạy",
            step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
        ),
        context_en=ErrorContext(
            phase_label="Schedule configuration", step_name="Edit schedule",
            step_task="Set when the workflow starts automatically.",
        ),
    )


def _schedule_engine_unavailable_error(wf_id: str):
    from .error_models import ErrorContext, ErrorLocation
    from .errors import AppException

    return AppException(
        "DEPENDENCY_UNAVAILABLE",
        detail="Không thể cập nhật lịch chạy vì dịch vụ lập lịch chưa phản hồi.",
        detail_en="The schedule could not be updated because the scheduling service did not respond.",
        resolution="Thử cập nhật lại sau. Nếu lỗi tiếp diễn, cung cấp mã tra cứu cho bộ phận hỗ trợ.",
        resolution_en="Try updating again later. If the problem continues, provide the reference code to support.",
        location=ErrorLocation(scope="workflow_schedule", resource_id=wf_id, field="schedule"),
        context=ErrorContext(
            phase_label="Cấu hình lịch chạy", step_name="Chỉnh sửa lịch chạy",
            step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
        ),
        context_en=ErrorContext(
            phase_label="Schedule configuration", step_name="Edit schedule",
            step_task="Set when the workflow starts automatically.",
        ),
    )


@router.post("/{wf_id}/schedule")
@canonical_errors("INVALID_CRON_EXPRESSION", "SCHEDULE_CONFLICT", "DEPENDENCY_UNAVAILABLE")
async def create_schedule(wf_id: str, body: ScheduleCreateBody,
                          p: Principal = Depends(require_permission("workflows.manage"))) -> dict:
    store = _get_store()
    if not _validate_cron(body.cron_expression):
        raise _invalid_schedule_error(wf_id)
    _assert_owned(store, wf_id, tenant_of(p))
    if body.enabled:
        authorize_stored_workflow_schedule(store, wf_id, p)
    with store._conn() as c:
        existing = store._fetchone(c, "SELECT id FROM workflow_schedules WHERE workflow_id=%s AND enabled=TRUE", (wf_id,))
    if existing:
        from .errors import workflow_problem
        raise workflow_problem(
            "SCHEDULE_CONFLICT",
            detail="Quy trình này đã có lịch chạy đang hoạt động.",
            detail_en="This workflow already has an active schedule.",
            resolution="Vô hiệu hóa hoặc xóa lịch chạy hiện tại trước khi tạo lịch mới.",
            resolution_en="Disable or delete the current schedule before creating a new one.",
            scope="workflow_schedule", phase="schedule_config",
            phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
            step_name="Tạo lịch chạy", step_name_en="Create schedule",
            step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
            step_task_en="Set when the workflow starts automatically.",
            resource_id=wf_id,
        )

    schedule_id = f"sched_{uuid4().hex[:12]}"
    temporal_schedule_id = None

    client = await _get_temporal_client()
    if client is None and get_require_temporal():
        logger.error(
            "Schedule create refused for workflow %s: durable engine (Temporal) "
            "unavailable and AGENTOS_REQUIRE_TEMPORAL is set", wf_id)
        raise _schedule_engine_unavailable_error(wf_id)
    if client is None:
        logger.warning(
            "Temporal unavailable — schedule %s persisted DB-only and will NOT "
            "fire (dev only; prod must fail loud)", schedule_id)
    if client:
        # FIXED: build the Schedule via the shared helper so body.timezone is forwarded
        # to Temporal (was dropped → cron ran in UTC, firing +7h off).
        from services.runtime.temporal_schedule import build_scheduled_run_schedule
        temporal_schedule_id = f"agentos-{schedule_id}"
        # MR-B (P0-2 + Hazard-1): start the BOOTSTRAP workflow, NOT RunWorkflow
        # directly. The old action started RunWorkflow with a FABRICATED
        # ``scheduled_<hex>`` run_id that was never written via store.create_run, so a
        # fired run had no ``runs`` row (invisible in list_runs, no tenant stamp, no
        # audit). ScheduledRunWorkflow mints a real, tenant-stamped run row on each
        # firing (tenant inherited from workflows.tenant_id) and then starts
        # RunWorkflow with the correct (run_id, workflow_def_id, inputs) arity.
        await client.create_schedule(
            temporal_schedule_id,
            build_scheduled_run_schedule(
                workflow_id=wf_id,
                cron=body.cron_expression,
                time_zone_name=body.timezone,
                action_run_id=f"sched-run-{wf_id}-{uuid4().hex[:8]}",
                default_inputs=body.default_inputs,
                paused=not body.enabled,
            ),
        )

    with store._conn() as c:
        store._exec(c,
            "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, timezone, enabled, default_inputs, temporal_schedule_id, created_by, tenant_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",  # tenant: the owner's, fail-closed (TD-1207)
            (schedule_id, wf_id, body.cron_expression, body.timezone, body.enabled,
             json.dumps(body.default_inputs), temporal_schedule_id, p.username, tenant_of(p)))

    return {"id": schedule_id, "workflow_id": wf_id, "cron_expression": body.cron_expression,
            "timezone": body.timezone, "enabled": body.enabled, "temporal_schedule_id": temporal_schedule_id}


@router.post("/{wf_id}/schedule/preview-dates")
async def preview_schedule_dates(wf_id: str, body: SchedulePreviewBody,
                                 p: Principal = Depends(current_principal)) -> dict:
    """RD-5: resolve a schedule's relative-date descriptors against the NEXT firing.

    Server-authoritative preview so the UI shows exactly what a cron firing will use.
    Resolves against the next-fire instant (from ``cron_expression`` in ``timezone``),
    NOT ``now`` — a preview at 17:53 today for a 07:00-tomorrow schedule must show the
    firing day's D-1, not today's. Falls back to ``now`` when no cron is supplied
    (e.g. previewing before a schedule exists). Returns only the resolved values +
    the next-fire instant; a malformed token surfaces a 422 (never a wrong date)."""
    store = _get_store()
    _assert_owned(store, wf_id, tenant_of(p))
    tz = (body.timezone or "Asia/Ho_Chi_Minh").strip() or "Asia/Ho_Chi_Minh"
    try:
        zone = ZoneInfo(tz)
    except Exception:
        from .errors import workflow_problem
        raise workflow_problem(
            "INVALID_TIMEZONE",
            detail=f"Múi giờ '{tz}' không hợp lệ.",
            detail_en=f"The timezone '{tz}' is not valid.",
            resolution="Nhập tên múi giờ hợp lệ, ví dụ: Asia/Ho_Chi_Minh, UTC.",
            resolution_en="Enter a valid timezone name, for example: Asia/Ho_Chi_Minh, UTC.",
            scope="workflow_schedule", phase="schedule_config",
            phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
            step_name="Xem trước lịch chạy", step_name_en="Preview schedule",
            step_task="Xác minh múi giờ hợp lệ.",
            step_task_en="Verify the timezone is valid.",
            resource_id=wf_id, field="timezone",
        )

    now = datetime.now(zone)
    next_fire = now
    cron = (body.cron_expression or "").strip()
    if cron:
        try:
            from croniter import croniter
            if not croniter.is_valid(cron):
                raise ValueError("invalid cron")
            next_fire = croniter(cron, now).get_next(datetime)
        except Exception:
            from .errors import workflow_problem
            raise workflow_problem(
                "INVALID_SCHEDULE",
                detail="Không nhận diện được thời gian chạy từ biểu thức cron đã nhập.",
                detail_en="The run time could not be determined from the entered cron expression.",
                resolution="Nhập biểu thức cron hợp lệ gồm 5 phần, ví dụ: 0 8 * * 1-5.",
                resolution_en="Enter a valid five-part cron expression, for example: 0 8 * * 1-5.",
                scope="workflow_schedule", phase="schedule_config",
                phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
                step_name="Xem trước lịch chạy", step_name_en="Preview schedule",
                step_task="Xác minh biểu thức cron hợp lệ.",
                step_task_en="Verify the cron expression is valid.",
                resource_id=wf_id, field="cron_expression",
            )

    from services.runtime.relative_date import is_relative_descriptor, resolve_run_inputs
    try:
        resolved_all = resolve_run_inputs(dict(body.default_inputs or {}), next_fire)
    except ValueError as exc:
        from .errors import workflow_problem
        raise workflow_problem(
            "INVALID_DATE_RANGE",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra lại các giá trị ngày tương đối (ví dụ: 'today', 'last_month')",
            resolution_en="Check the relative date values (e.g., 'today', 'last_month')",
            scope="workflow_schedule",
            phase="schedule_config",
            phase_label="Cấu hình lịch chạy",
            phase_label_en="Schedule configuration",
            step_name="Xem trước lịch chạy",
            step_name_en="Preview schedule",
            step_task="Xác minh giá trị ngày hợp lệ",
            step_task_en="Verify date values are valid",
            resource_id=wf_id
        )

    # Surface only the keys that WERE relative descriptors (the date previews) so the
    # UI renders one preview line per relative input; literals are the user's own.
    resolved = {
        k: resolved_all[k]
        for k, v in (body.default_inputs or {}).items()
        if is_relative_descriptor(v)
    }
    return {"resolved": resolved, "next_fire": next_fire.isoformat(), "timezone": tz}


@router.get("/{wf_id}/schedule")
async def get_schedule(wf_id: str, p: Principal = Depends(current_principal)) -> dict:
    store = _get_store()
    _assert_owned(store, wf_id, tenant_of(p))
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM workflow_schedules WHERE workflow_id=%s ORDER BY created_at DESC LIMIT 1", (wf_id,))
    if not row:
        return {"schedule": None}
    return {"schedule": store._row(row, json_cols=["default_inputs"])}


async def _reconcile_temporal_mode_change(client, wf_id: str, sched: dict, *,
                                          want_enabled: bool, new_cron: str) -> str | None:
    """Reconcile a mode flip with Temporal before committing the database state.

    Enabling is fail-loud: the API must not report an automatic schedule as active
    when Temporal could not create or update it. Disabling remains best-effort so a
    transient dependency failure does not block the user's request to stop runs.

    auto→manual: pause the live schedule so it stops firing (Q-T1 decision: pause,
    not delete — keeps it for a later re-activate).
    manual→auto: unpause + push the freshly-parsed cron so it fires again. When the
    workflow was activated MANUAL it has NO Temporal schedule (temporal_schedule_id
    is NULL) — flipping to auto must CREATE one, otherwise the DB row would say
    enabled/auto (is_scheduled=True) while nothing ever fires (the silent
    "dead DB-only schedule" durability failure the activate path fails-loud on).

    Returns the (possibly newly-created) ``temporal_schedule_id`` so the caller can
    persist it; returns the existing one (or None) when nothing was created.
    """
    if not client:
        return sched.get("temporal_schedule_id")
    tsid = sched.get("temporal_schedule_id")
    try:
        if want_enabled and not tsid:
            # manual→auto on a workflow with no live schedule → create one (mirrors
            # create_schedule). Without this the auto flip is a no-op at the engine.
            if not new_cron:
                return None
            # FIXED: build via the shared helper so the schedule's persisted timezone is
            # forwarded to Temporal (was dropped → cron ran in UTC, firing +7h off).
            from services.runtime.temporal_schedule import build_scheduled_run_schedule
            new_tsid = f"agentos-{sched.get('id') or wf_id}-{uuid4().hex[:8]}"
            default_inputs = sched.get("default_inputs") or {}
            # MR-B (P0-2 + Hazard-1): a manual→auto flip on a workflow with no live
            # schedule must create one that starts the BOOTSTRAP workflow (NOT
            # RunWorkflow with a fabricated run_id) so each firing mints a real,
            # tenant-stamped, visible run + dispatches RunWorkflow with the correct
            # (run_id, workflow_def_id, inputs) arity.
            await client.create_schedule(
                new_tsid,
                build_scheduled_run_schedule(
                    workflow_id=wf_id,
                    cron=new_cron,
                    time_zone_name=sched.get("timezone"),
                    action_run_id=f"sched-run-{wf_id}-{uuid4().hex[:8]}",
                    default_inputs=default_inputs,
                    paused=False,
                ),
            )
            return new_tsid
        if not tsid:
            return None
        handle = client.get_schedule_handle(tsid)
        if want_enabled:
            await handle.unpause()
            _tz = sched.get("timezone")
            if new_cron or _tz:
                from temporalio.client import ScheduleUpdate
                from services.runtime.temporal_schedule import apply_run_schedule_spec_update

                async def updater(inp):
                    return ScheduleUpdate(schedule=apply_run_schedule_spec_update(
                        inp.description.schedule, cron=new_cron, time_zone_name=_tz))

                await handle.update(updater)
        else:
            await handle.pause()
        return tsid
    except Exception as exc:  # noqa: BLE001 — mode flip must not fail on Temporal
        logger.warning("Temporal reconcile for schedule %s failed (mode change): %s",
                       sched.get("id"), exc)
        if want_enabled:
            raise _schedule_engine_unavailable_error(wf_id) from exc
        return tsid


@router.put("/{wf_id}/schedule")
@canonical_errors("INVALID_CRON_EXPRESSION", "INVALID_SCHEDULE", "DEPENDENCY_UNAVAILABLE")
async def update_schedule(wf_id: str, body: ScheduleUpdateBody,
                          p: Principal = Depends(require_permission("workflows.manage"))) -> dict:
    store = _get_store()
    if body.cron_expression and not _validate_cron(body.cron_expression):
        raise _invalid_schedule_error(wf_id)
    _assert_owned(store, wf_id, tenant_of(p))
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM workflow_schedules WHERE workflow_id=%s ORDER BY created_at DESC LIMIT 1", (wf_id,))
    if not row:
        from .errors import workflow_problem
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy lịch chạy cho quy trình {wf_id}",
            detail_en=f"No schedule found for workflow {wf_id}",
            resolution="Tạo lịch chạy mới cho quy trình này",
            resolution_en="Create a new schedule for this workflow",
            scope="workflow.schedule", resource_id=wf_id,
        )
    sched = store._row(row, json_cols=["default_inputs"])
    will_enable = body.schedule_mode == "auto" or (
        body.schedule_mode is None and (body.enabled if body.enabled is not None else bool(sched.get("enabled"))))
    if will_enable:
        authorize_stored_workflow_schedule(store, wf_id, p)

    # Track the LIVE Temporal schedule id (a mode change may recreate it) so a
    # default_inputs edit below can push new action args into the right schedule.
    effective_tsid = sched.get("temporal_schedule_id")

    sets, params = [], []

    # ── R-3/R-4 (Issue 3+4): run-mode change from the completion screen ──────────
    # When the client sends schedule_mode (and optionally a natural-language
    # `schedule`), the BACKEND derives cron/enabled and reconciles the Temporal
    # schedule. The cron is parsed SERVER-SIDE — the client never computes it.
    if body.schedule_mode is not None:
        client = await _get_temporal_client()
        if body.schedule_mode == "manual":
            # auto→manual: stop firing. enabled=FALSE, cron='' (NOT NULL sentinel).
            sets += ["schedule_mode=%s", "enabled=%s", "cron_expression=%s"]
            params += ["manual", False, ""]
            await _reconcile_temporal_mode_change(
                client, wf_id, sched, want_enabled=False, new_cron="")
        else:  # "auto"
            # manual→auto: parse the supplied natural-language schedule → cron. A
            # bare auto switch with no schedule keeps the existing cron (re-enable).
            new_cron = sched.get("cron_expression") or ""
            if body.schedule is not None and body.schedule.strip():
                from services.runtime.ai.schedule_parser import parse_schedule
                parsed = parse_schedule(body.schedule)
                if not parsed["ok"]:
                    raise _invalid_natural_language_schedule_error(wf_id)
                new_cron = parsed["cron"]
            if not new_cron:
                # No existing cron and none supplied → cannot enable an auto schedule.
                raise _invalid_natural_language_schedule_error(wf_id, required=True)
            sets += ["schedule_mode=%s", "enabled=%s", "cron_expression=%s"]
            params += ["auto", True, new_cron]
            # Capture the (possibly newly-created) Temporal schedule id so a
            # manual→auto flip that had no live schedule persists the new one —
            # without this the DB would say auto/enabled while nothing fires.
            new_tsid = await _reconcile_temporal_mode_change(
                client, wf_id, sched, want_enabled=True, new_cron=new_cron)
            if new_tsid != sched.get("temporal_schedule_id"):
                sets.append("temporal_schedule_id=%s")
                params.append(new_tsid)
            effective_tsid = new_tsid

    # ── Legacy field updates (backward compatible) ───────────────────────────────
    # Only reconcile Temporal here for the legacy enabled/cron path when NOT already
    # handled by a mode change above (a mode change owns those columns).
    else:
        client = await _get_temporal_client()
        # Gating MR2 item B step 4: in prod a missing client means the enable/disable
        # /cron change never reaches the live Temporal Schedule — a silent no-op that
        # leaves the DB and the running schedule diverged. Fail loud in prod.
        if client is None and sched.get("temporal_schedule_id") and get_require_temporal():
            logger.error(
                "Schedule update refused for workflow %s: durable engine (Temporal) "
                "unavailable and AGENTOS_REQUIRE_TEMPORAL is set", wf_id)
            raise _schedule_engine_unavailable_error(wf_id)
        if client and sched.get("temporal_schedule_id"):
            handle = client.get_schedule_handle(sched["temporal_schedule_id"])
            if body.enabled is not None:
                if body.enabled:
                    await handle.unpause()
                else:
                    await handle.pause()
            # FIXED (update-path leak): forward BOTH cron and timezone to the live
            # Temporal schedule so an in-place edit never drops the zone → UTC drift. Run
            # when cron OR timezone changed; resolve the zone from the new body value else
            # the schedule's persisted zone.
            _new_cron = body.cron_expression
            _new_tz = body.timezone if body.timezone is not None else sched.get("timezone")
            if _new_cron or body.timezone is not None:
                from temporalio.client import ScheduleUpdate
                from services.runtime.temporal_schedule import apply_run_schedule_spec_update

                async def updater(input):
                    return ScheduleUpdate(schedule=apply_run_schedule_spec_update(
                        input.description.schedule, cron=_new_cron, time_zone_name=_new_tz))

                await handle.update(updater)

        if body.cron_expression is not None:
            sets.append("cron_expression=%s")
            params.append(body.cron_expression)
        if body.enabled is not None:
            sets.append("enabled=%s")
            params.append(body.enabled)

    # Timezone + default_inputs apply regardless of mode (additive metadata).
    if body.timezone is not None:
        sets.append("timezone=%s")
        params.append(body.timezone)
    if body.default_inputs is not None:
        sets.append("default_inputs=%s")
        params.append(json.dumps(body.default_inputs))
        # F7 (relative-date-inputs): the Temporal Schedule fires
        # ScheduledRunWorkflow with args=[wf_id, default_inputs] captured at CREATE
        # time; create_scheduled_run receives default_inputs from THOSE args, not the
        # DB row. So a default_inputs edit MUST be pushed into the live schedule
        # action, or the next firing replays the OLD inputs (e.g. a stale relative-date
        # token the user just changed). Rewrite the action args in place. Fail-loud
        # (no swallow, mirroring the cron updater) BEFORE the DB write below so a
        # failure leaves DB and schedule consistent (both unchanged).
        if client and effective_tsid:
            from temporalio.client import ScheduleUpdate
            _wfid, _new_inputs = wf_id, body.default_inputs

            async def _args_updater(inp):
                schedule = inp.description.schedule
                schedule.action.args = [_wfid, _new_inputs]
                return ScheduleUpdate(schedule=schedule)

            await client.get_schedule_handle(effective_tsid).update(_args_updater)

    if sets:
        params.append(sched["id"])
        with store._conn() as c:
            store._exec(c, f"UPDATE workflow_schedules SET {', '.join(sets)} WHERE id=%s", tuple(params))

    # Return the updated summary including the (possibly changed) run mode so the FE
    # can re-render the completion screen without a second GET.
    with store._conn() as c:
        updated = store._fetchone(
            c, "SELECT * FROM workflow_schedules WHERE id=%s", (sched["id"],))
    summary = store._row(updated, json_cols=["default_inputs"]) if updated else sched
    mode = summary.get("schedule_mode", "auto")
    enabled = bool(summary.get("enabled"))
    cron = str(summary.get("cron_expression") or "")
    timezone = str(summary.get("timezone") or "Asia/Ho_Chi_Minh")
    next_run: str | None = None
    if mode == "auto" and enabled and cron:
        from services.runtime.ai.activate_flow import compute_next_run
        next_run = compute_next_run(cron, timezone)

    # Keep the durable teams/new activation projection aligned with the schedule
    # row. DraftState rehydrates from this snapshot, so updating only the schedule
    # would restore a stale next_run after refresh. Fail loud if persistence fails:
    # a successful response must never claim that both projections are coherent
    # when the session snapshot was not updated.
    with store._conn() as c:
        wf_row = store._fetchone(
            c, "SELECT activated_by_session FROM workflows WHERE id=%s", (wf_id,))
    session_id = (store._row(wf_row) or {}).get("activated_by_session") if wf_row else None
    if session_id:
        from .teams_session_store import get_teams_session_store
        team_store = get_teams_session_store()
        team_session = team_store.get(session_id)
        if team_session:
            activation = dict(team_session.get("activation") or {})
            activation.update({
                "workflow_id": wf_id,
                "next_run": next_run,
                "schedule_mode": mode,
                "cron": cron,
            })
            team_store.update(session_id, activation=activation)

    return {
        "id": sched["id"],
        "status": "updated",
        "schedule_mode": mode,
        "cron_expression": cron,
        "enabled": enabled,
        "timezone": timezone,
        "next_run": next_run,
    }


@router.delete("/{wf_id}/schedule")
async def delete_schedule(wf_id: str,
                          p: Principal = Depends(require_permission("workflows.manage"))) -> dict:
    store = _get_store()
    _assert_owned(store, wf_id, tenant_of(p))
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM workflow_schedules WHERE workflow_id=%s ORDER BY created_at DESC LIMIT 1", (wf_id,))
    if not row:
        from .errors import workflow_problem
        raise workflow_problem(
            "WORKFLOW_NOT_FOUND",
            detail=f"Không tìm thấy lịch chạy cho quy trình {wf_id}",
            detail_en=f"No schedule found for workflow {wf_id}",
            resolution="Tạo lịch chạy mới cho quy trình này",
            resolution_en="Create a new schedule for this workflow",
            scope="workflow.schedule", resource_id=wf_id,
        )
    sched = store._row(row)

    client = await _get_temporal_client()
    # Gating MR2 item B step 4: in prod, deleting the DB row while the live
    # Temporal Schedule survives means an orphaned schedule keeps firing runs
    # nobody can see — fail loud rather than silently orphan it.
    if client is None and sched.get("temporal_schedule_id") and get_require_temporal():
        logger.error(
            "Schedule delete refused for workflow %s: durable engine (Temporal) "
            "unavailable and AGENTOS_REQUIRE_TEMPORAL is set", wf_id)
        raise _schedule_engine_unavailable_error(wf_id)
    if client and sched.get("temporal_schedule_id"):
        try:
            handle = client.get_schedule_handle(sched["temporal_schedule_id"])
            await handle.delete()
        except Exception as exc:
            logger.warning("Failed to delete Temporal schedule %s: %s", sched["temporal_schedule_id"], exc)

    with store._conn() as c:
        store._exec(c, "DELETE FROM workflow_schedules WHERE id=%s", (sched["id"],))

    return {"deleted": True, "id": sched["id"]}
