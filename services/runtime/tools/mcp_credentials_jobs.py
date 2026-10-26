"""Scheduled job: expire lapsed owner credentials + remind owners before expiry (R-6).

Harness component (rules.md §0): **Governance** (a lapsed PAT stops being presentable —
the readiness gate then fails closed) + **Observability** (one ``audit_events`` row per
expiry from the writer, ``agentos_notify_send_total`` per message through the canonical
sender). The writers (``mark_expired_credentials`` / ``credentials_due_for_reminder``)
own every DB change; this module only addresses and sends the messages.

Sender = the ONE registered sender ``services.notifications.service.send_text`` (the
same door the ``notify_send`` activity uses), address = the Keycloak e-mail of the owner
username (``activities.notify_send._keycloak_email`` — same lookup). The message carries
the credential label, system and date, and a Portal link — never the value.

Delivery is at-most-once: the reminder stamp is set before the send (the writer), so a
failed send is NOT retried by the next tick (counted ``outcome != sent``). Scheduling the
job (Temporal schedule / worker registration) belongs to ``services/runtime/worker.py``.
"""
from __future__ import annotations

import logging
from collections import Counter
from typing import Any, Callable

from .mcp_credentials import credentials_due_for_reminder, mark_expired_credentials

logger = logging.getLogger("agentos.runtime.tools.mcp_credentials_jobs")

#: Portal page of the owner's connections (``services/ui-v2`` route ``/my-connections``).
PORTAL_PATH = "/my-connections"


def _default_send(recipients: list[str], text: str, *, tenant_id: str | None) -> Any:
    from services.notifications.service import send_text

    return send_text(recipients, text, tenant_id=tenant_id)


def _default_email_of(username: str) -> str | None:
    from ..activities.notify_send import _keycloak_email

    return _keycloak_email(username)


def _portal_link(tenant_id: str | None) -> str:
    from services.api.config_tunables import integration_url

    base = (integration_url("portal", "", tenant_id) or "").rstrip("/")
    return f"{base}{PORTAL_PATH}"


def _name(row: dict) -> str:
    return (row.get("label") or "").strip() or row["server_key"]


def reminder_text(row: dict, *, link: str) -> str:
    date = row["expires_at"].strftime("%d/%m/%Y") if row.get("expires_at") else ""
    return (f"Kết nối «{_name(row)}» ({row['server_key']}) của anh/chị hết hạn ngày {date}. "
            f"Hãy thay mã truy cập mới tại {link} để nhân viên số không bị dừng.")


def expired_text(row: dict, *, link: str) -> str:
    return (f"Kết nối «{_name(row)}» ({row['server_key']}) của anh/chị đã hết hạn — các bước "
            f"dùng kết nối này sẽ dừng cho tới khi anh/chị thay mã mới tại {link}.")


def run_credential_expiry_job(
    conn, *, send: Callable[..., Any] | None = None,
    email_of: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    """One tick: expire lapsed rows, then remind owners of rows expiring within 7 days.

    Returns ``{"expired": n, "reminded": n, "outcomes": {outcome: count}}``; an owner
    with no known address counts as ``no_address``, an unavailable user directory as
    ``directory_unavailable`` (never a silent skip).
    """
    from ..activities.notify_send import NotifyDirectoryUnavailable

    send = send or _default_send
    email_of = email_of or _default_email_of
    expired = mark_expired_credentials(conn)
    due = credentials_due_for_reminder(conn)
    outcomes: Counter[str] = Counter()
    for kind, rows in (("expired", expired), ("reminder", due)):
        for row in rows:
            try:
                email = email_of(row["owner_sub"])
            except NotifyDirectoryUnavailable as exc:
                # A deployment fault, counted apart from "the owner has no address".
                outcomes["directory_unavailable"] += 1
                logger.error("credential %s job: %s (%s)", kind, exc, row["id"])
                continue
            if not email:
                outcomes["no_address"] += 1
                logger.warning("credential %s job: owner %r has no address (%s)",
                               kind, row["owner_sub"], row["id"])
                continue
            link = _portal_link(row["tenant_id"])
            text = (expired_text if kind == "expired" else reminder_text)(row, link=link)
            result = send([email], text, tenant_id=row["tenant_id"])
            outcomes[str(getattr(result, "outcome", "sent"))] += 1
    return {"expired": len(expired), "reminded": len(due), "outcomes": dict(outcomes)}


__all__ = ["PORTAL_PATH", "expired_text", "reminder_text", "run_credential_expiry_job"]
