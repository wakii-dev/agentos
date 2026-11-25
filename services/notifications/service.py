"""Notification Service — orchestrator gửi notification qua FPT Chat.
Fire-and-forget — không bao giờ raise exception cho caller.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field

from prometheus_client import Counter

logger = logging.getLogger(__name__)

#: One increment per send attempt that reached this service (rules §6.7, spec D-17).
#: ``outcome`` ∈ ``sent`` · ``failed`` · ``disabled`` · ``no_recipients`` ·
#: ``empty_template`` · ``error`` · ``ambiguous`` (delivery unknown: a timeout or a
#: broken connection after the request left — never retried) · ``duplicate`` (an idempotent re-send refused by
#: the caller's ledger — counted through :func:`count_send`) · ``reported`` (a definite failure a
#: ``notify`` step with ``on_failure: report`` tolerated — ``runtime/activities/notify_send`` rule 12).
NOTIFY_SEND_TOTAL = Counter(
    "agentos_notify_send_total",
    "Notification sends by channel and outcome",
    ["channel", "outcome"],
)


def count_send(channel: str, outcome: str) -> None:
    """Never raises: a metrics problem must not change a send outcome."""
    try:
        NOTIFY_SEND_TOTAL.labels(channel, outcome).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("notify metric failed", exc_info=True)


# ---------------------------------------------------------------------------
# Settings helper — read from config.settings
# ---------------------------------------------------------------------------


def _is_enabled(tenant_id: str | None = None) -> bool:
    """Kiểm tra FPTChat có bật không. Check if FPTChat is enabled.

    config-sot P3: resolves a per-tenant ``integrations.fptchat_enabled`` override
    (when ``tenant_id`` is given) → env → Settings default."""
    from services.api.config import fptchat_enabled
    return fptchat_enabled(tenant_id=tenant_id or None)


def channel_enabled(tenant_id: str | None = None) -> bool:
    """Public form of :func:`_is_enabled` for callers that must decide BEFORE composing
    a send (the ``notify_send`` activity: a switched-off channel is a ``skipped`` step,
    not a missing-recipient failure)."""
    return _is_enabled(tenant_id)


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
    #: Closed outcome (see ``NOTIFY_SEND_TOTAL``); ``""`` on the legacy paths.
    outcome: str = ""
    message_id: str | None = None


# ---------------------------------------------------------------------------
# Main Functions / Hàm chính
# ---------------------------------------------------------------------------


def notify(event: NotificationEvent) -> NotificationResult:
    """Gửi notification qua FPT Chat. Fire-and-forget — không bao giờ raise."""
    trace_id = event.trace_id or uuid.uuid4().hex[:16]

    try:
        # config-sot P3: per-tenant fptchat override keyed on the event's chain.
        if not _is_enabled(event.chain_id):
            count_send("fptchat", "disabled")
            return NotificationResult(sent=False, trace_id=trace_id, outcome="disabled")

        from services.notifications.recipients import resolve_recipients
        from services.notifications.templates import render_template

        recipients = resolve_recipients(event)
        if not recipients:
            logger.warning("notification_no_recipients", extra={"event_type": event.event_type, "trace_id": trace_id})
            count_send("fptchat", "no_recipients")
            return NotificationResult(sent=False, trace_id=trace_id, error="no_recipients",
                                      outcome="no_recipients")

        text = render_template(event.event_type, event.data)
        if not text:
            count_send("fptchat", "empty_template")
            return NotificationResult(sent=False, trace_id=trace_id, error="empty_template",
                                      outcome="empty_template")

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

        outcome = "sent" if response.success else "failed"
        count_send("fptchat", outcome)
        return NotificationResult(sent=response.success, recipients_count=len(recipients),
                                  trace_id=trace_id, outcome=outcome)

    except Exception as exc:
        logger.warning("notification_error", extra={"event_type": event.event_type, "trace_id": trace_id, "error": str(exc)})
        count_send("fptchat", "error")
        return NotificationResult(sent=False, trace_id=trace_id, error=str(exc), outcome="error")


def send_text(
    recipients: list[str],
    text: str,
    *,
    tenant_id: str | None = None,
    trace_id: str = "",
    channel: str = "fptchat",
    bot_token: str | None = None,
) -> NotificationResult:
    """Send an already-composed ``text`` to ``recipients`` (emails) — never raises.
    ``bot_token`` = a named bot's token (``notifications.bots``, R-23); ``None`` = the
    platform's default bot.

    The path of the ``notify_send`` activity (spec teach-recorded-workflow-e2e D-12):
    the caller composes the message (deterministic summary + Portal link), so no
    template is rendered here — a ``{`` in a summary can never be read as a template
    field. ``outcome`` tells the caller what happened (``sent`` · ``failed`` ·
    ``disabled`` · ``no_recipients`` · ``empty_template`` · ``error`` ·
    ``ambiguous``) so it can
    persist it and decide on a retry; ``error`` carries the reason, never the token.
    Only the ``fptchat`` channel is implemented; any other is ``error``.
    """
    trace_id = trace_id or uuid.uuid4().hex[:16]
    emails = sorted({e.strip().lower() for e in recipients if e and e.strip()})
    if channel != "fptchat":
        count_send(channel, "error")
        return NotificationResult(sent=False, trace_id=trace_id, outcome="error",
                                  error=f"channel_unsupported:{channel}")
    try:
        if not _is_enabled(tenant_id):
            count_send(channel, "disabled")
            return NotificationResult(sent=False, trace_id=trace_id, outcome="disabled")
        if not emails:
            count_send(channel, "no_recipients")
            return NotificationResult(sent=False, trace_id=trace_id, outcome="no_recipients",
                                      error="no_recipients")
        if not (text or "").strip():
            count_send(channel, "empty_template")
            return NotificationResult(sent=False, trace_id=trace_id, outcome="empty_template",
                                      error="empty_text")
        from services.integrations.fptchat import FPTChatClient

        response = FPTChatClient(bot_token=bot_token).send_message(user_emails=emails, text=text)
        outcome = "sent" if response.success else "failed"
        count_send(channel, outcome)
        logger.info("notification_text_%s", outcome,
                    extra={"trace_id": trace_id, "recipients_count": len(emails),
                           "status_code": response.status_code})
        return NotificationResult(
            sent=response.success, recipients_count=len(emails), trace_id=trace_id,
            outcome=outcome,
            error="" if response.success else f"http_{response.status_code}",
            message_id=None if response.message_id is None else str(response.message_id))
    except Exception as exc:  # noqa: BLE001 - the contract is "never raises"
        # The request may have been delivered (timeout / broken connection after it
        # left) ⇒ ``ambiguous``: a caller must not retry it (review NE-4).
        outcome = "ambiguous" if getattr(exc, "ambiguous", False) else "error"
        logger.warning("notification_text_%s", outcome,
                       extra={"trace_id": trace_id, "error": type(exc).__name__})
        count_send(channel, outcome)
        return NotificationResult(sent=False, trace_id=trace_id, outcome=outcome,
                                  error=type(exc).__name__)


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
