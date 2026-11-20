"""FPT Chat message to the person on grant / revoke (spec cross-tenant-staff R-12, D-11).

Through THE existing send path only (``notifications.service.send_text`` →
``FPTChatClient.send_message`` — the path the ``notify`` skill uses); no second client.
Composed deterministically (no LLM). Sent AFTER the grant row is committed, once, never
retried (AD-8: ``ambiguous`` may already have arrived). Never blocking, never silent: every
outcome is audited (``people.cross_tenant.notified``), counted by ``send_text``
(``agentos_notify_send_total``), logged when not ``sent``, and returned to the caller.
"""
from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger("agentos.api._people_notify")

#: Lead-typed note: bounded, and no links in a chat message the platform sends.
NOTE_MAX = 300
_LINK = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)


def clean_note(note: str | None) -> str:
    text = _LINK.sub("[liên kết đã bỏ]", " ".join(str(note or "").split()))
    return text[:NOTE_MAX]


def message(action: str, *, grant: Any, lead: str, note: str = "") -> str:
    if action == "granted":
        return (f"Anh/chị được {lead} cấp quyền làm việc ở đơn vị {grant.target_tenant}. "
                "Các quy trình của đơn vị đó sẽ dùng mã truy cập/phiên đăng nhập của "
                f"anh/chị ở đơn vị {grant.tenant_id}.")
    tail = f", ghi chú: {note}" if note else ""
    return (f"Anh/chị đã bị gỡ quyền làm việc ở đơn vị {grant.target_tenant} "
            f"(bởi {lead}{tail}).")


def notify(store: Any, *, action: str, grant: Any, email: str, lead: str,
           note: str = "") -> dict[str, str]:
    """Send + record; returns ``{"outcome", "error"}`` for the response. Never raises."""
    from services.notifications.service import send_text

    try:
        result = send_text([email] if email else [], message(
            action, grant=grant, lead=lead, note=note), tenant_id=grant.tenant_id)
        outcome, error = result.outcome or ("sent" if result.sent else "error"), result.error
    except Exception as exc:  # noqa: BLE001 - send_text never raises; a bug here must not 500
        outcome, error = "error", type(exc).__name__
    if outcome != "sent":
        logger.warning("cross-tenant %s notification for %s: %s (%s)", action,
                       grant.person_sub, outcome, error)
    try:
        store.audit(actor=lead, event_type="people.cross_tenant.notified",
                    payload={"grant_id": grant.id, "action": action, "outcome": outcome,
                             "error": error}, tenant_id=grant.tenant_id)
    except Exception as exc:  # noqa: BLE001 - the grant stands; the log line above remains
        logger.error("could not audit the cross-tenant notification of %s: %s", grant.id,
                     type(exc).__name__)
    return {"outcome": outcome, "error": error}


__all__ = ["NOTE_MAX", "clean_note", "message", "notify"]
