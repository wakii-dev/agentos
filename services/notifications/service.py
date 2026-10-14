"""Notification Service — orchestrator gửi notification qua FPT Chat.
Fire-and-forget — không bao giờ raise exception cho caller.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Settings helper — read from config.settings
# ---------------------------------------------------------------------------


def _is_enabled(tenant_id: str | None = None) -> bool:
    """Kiểm tra FPTChat có bật không. Check if FPTChat is enabled.

    config-sot P3: resolves a per-tenant ``integrations.fptchat_enabled`` override
    (when ``tenant_id`` is given) → env → Settings default."""
    from services.api.config import fptchat_enabled
    return fptchat_enabled(tenant_id=tenant_id or None)


# ---------------------------------------------------------------------------
# Data Models / Mô hình dữ liệu
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class NotificationEvent:
    """Một notification cần gửi. A notification to send."""

    event_type: str
    data: dict = field(default_factory=dict)
    recipients: list[str] = field(default_factory=list)
    chain_id: str = ""
    issue_key: str = ""
    trace_id: str = ""


@dataclass(slots=True)
class NotificationResult:
    """Kết quả gửi notification. Outcome of notification attempt."""

    sent: bool
    recipients_count: int = 0
    error: str = ""
    trace_id: str = ""


# ---------------------------------------------------------------------------
# Main Functions / Hàm chính
# ---------------------------------------------------------------------------


def notify(event: NotificationEvent) -> NotificationResult:
    """Gửi notification qua FPT Chat. Fire-and-forget — không bao giờ raise."""
    trace_id = event.trace_id or uuid.uuid4().hex[:16]

    try:
        # config-sot P3: per-tenant fptchat override keyed on the event's chain.
        if not _is_enabled(event.chain_id):
            return NotificationResult(sent=False, trace_id=trace_id)

        from services.notifications.recipients import resolve_recipients
        from services.notifications.templates import render_template

        recipients = resolve_recipients(event)
        if not recipients:
            logger.warning("notification_no_recipients", extra={"event_type": event.event_type, "trace_id": trace_id})
            return NotificationResult(sent=False, trace_id=trace_id, error="no_recipients")

        text = render_template(event.event_type, event.data)
        if not text:
            return NotificationResult(sent=False, trace_id=trace_id, error="empty_template")

        from services.integrations.fptchat import FPTChatClient

        client = FPTChatClient()
        start = time.time()
        response = client.send_message(user_emails=recipients, text=text)
        latency_ms = int((time.time() - start) * 1000)

        logger.info(
            "notification_sent" if response.success else "notification_failed",
            extra={
                "trace_id": trace_id,
                "event_type": event.event_type,
                "recipients": recipients,
                "chain_id": event.chain_id,
                "latency_ms": latency_ms,
            },
        )

        return NotificationResult(sent=response.success, recipients_count=len(recipients), trace_id=trace_id)

    except Exception as exc:
        logger.warning("notification_error", extra={"event_type": event.event_type, "trace_id": trace_id, "error": str(exc)})
        return NotificationResult(sent=False, trace_id=trace_id, error=str(exc))


def notify_group(
    event_type: str,
    group_id: str,
    data: dict,
    trace_id: str = "",
) -> NotificationResult:
    """Gửi notification vào group FPT Chat. Fire-and-forget."""
    trace_id = trace_id or uuid.uuid4().hex[:16]

    try:
        if not _is_enabled():
            return NotificationResult(sent=False, trace_id=trace_id)

        from services.notifications.templates import render_template

        text = render_template(event_type, data)
        if not text:
            return NotificationResult(sent=False, trace_id=trace_id, error="empty_template")

        from services.integrations.fptchat import FPTChatClient

        client = FPTChatClient()
        response = client.send_message(group_id=group_id, text=text)

        return NotificationResult(sent=response.success, recipients_count=1, trace_id=trace_id)

    except Exception as exc:
        logger.warning("notification_group_error", extra={"event_type": event_type, "trace_id": trace_id, "error": str(exc)})
        return NotificationResult(sent=False, trace_id=trace_id, error=str(exc))


def notify_photo(
    recipient_email: str,
    image_url: str,
    caption: str = "",
    trace_id: str = "",
) -> NotificationResult:
    """Gửi ảnh notification cho user. Fire-and-forget."""
    trace_id = trace_id or uuid.uuid4().hex[:16]

    try:
        if not _is_enabled():
            return NotificationResult(sent=False, trace_id=trace_id)

        from services.integrations.fptchat import FPTChatClient

        client = FPTChatClient()
        response = client.send_photo(user_email=recipient_email, image_url=image_url, caption=caption)

        return NotificationResult(sent=response.success, recipients_count=1, trace_id=trace_id)

    except Exception as exc:
        logger.warning("notification_photo_error", extra={"trace_id": trace_id, "error": str(exc)})
        return NotificationResult(sent=False, trace_id=trace_id, error=str(exc))
