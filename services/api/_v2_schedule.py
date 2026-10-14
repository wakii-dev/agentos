"""Adapt v2's monthly schedule input before invoking unchanged shared handlers."""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel

from services.runtime.ai.schedule_parser import parse_schedule

BodyT = TypeVar("BodyT", bound=BaseModel)


def with_v2_monthly_schedule(body: BodyT) -> BodyT:
    schedule = getattr(body, "schedule", None)
    if not isinstance(schedule, str) or not any(
        word in schedule.lower() for word in ("monthly", "hàng tháng", "mỗi tháng")
    ):
        return body
    parsed = parse_schedule(schedule, allow_monthly=True)
    return body.model_copy(update={"schedule": parsed["cron"]}) if parsed["ok"] else body
