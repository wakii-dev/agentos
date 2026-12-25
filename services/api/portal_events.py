"""PORTAL-EVENTS — webhook portal → Wakii cho sự kiện điều phối (item #68).

Fire-and-forget: POST ngắn timeout, fail im lặng — webhook chết = mất thông
báo, KHÔNG lỗi luồng chính (ticket/gate vẫn chạy bình thường). URL cấu hình
qua env `AGENTOS_WAKII_EVENT_WEBHOOK` (Owner cấp từ card automation "Portal
events → Wakii (webhook)"). Chưa cấu hình → không gửi gì.

3 loại sự kiện (schema validator `validate_event`):
- ticket_created {ticketId, orgId, route, botId}
- gate_waiting   {ticketId, gateKind, waitingMinutes}
- pilot_done     {ticketId, metricsPath}
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from services.api.config import get_wakii_event_webhook

logger = logging.getLogger("agentos.api.portal_events")

_TIMEOUT_S = 2.0

_EVENT_SCHEMAS: dict[str, set[str]] = {
    "ticket_created": {"ticketId", "orgId", "route", "botId"},
    "gate_waiting": {"ticketId", "gateKind", "waitingMinutes"},
    "pilot_done": {"ticketId", "metricsPath"},
}


def validate_event(kind: str, payload: dict[str, Any]) -> bool:
    """Payload event đủ field bắt buộc + không thừa? False = bỏ không gửi."""
    schema = _EVENT_SCHEMAS.get(kind)
    if schema is None or not isinstance(payload, dict):
        return False
    return schema <= set(payload) and set(payload) <= schema


def post_event(kind: str, payload: dict[str, Any]) -> bool:
    """Fire-and-forget POST webhook — luôn trả False khi hỏng, KHÔNG văng."""
    url = get_wakii_event_webhook()
    if not url or not validate_event(kind, payload):
        return False
    try:
        r = httpx.post(url, json={"kind": kind, **payload}, timeout=_TIMEOUT_S)
        return r.status_code < 300
    except Exception:  # noqa: BLE001 — webhook chết không được phá luồng chính
        logger.debug("webhook %s fail (im lặng)", kind)
        return False
