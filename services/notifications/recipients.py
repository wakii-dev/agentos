"""Recipient resolution + DB helpers cho notification service.
Phân giải người nhận + helpers truy vấn DB.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .service import NotificationEvent

logger = logging.getLogger(__name__)


def _get_conn():
    """Get a psycopg connection to AGENTOS_DB_URL, or None if not set/not postgres."""
    from services.api.config import get_db_url
    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        return None
    from psycopg.rows import dict_row

    from services.runtime.db_pool import direct_connect
    return direct_connect(url, row_factory=dict_row)


def _load_template_from_db(event_type: str) -> str | None:
    """Load template override from PostgreSQL."""
    conn = _get_conn()
    if not conn:
        return None
    try:
        cur = conn.execute(
            "SELECT content FROM notification_templates WHERE name = %s",
            (event_type,),
        )
        row = cur.fetchone()
        if row:
            return row["content"]
        return None
    except Exception:
        return None
    finally:
        conn.close()


def _resolve_from_db_overrides(event: "NotificationEvent") -> list[str]:
    """Resolve from DB role overrides via PostgreSQL."""
    conn = _get_conn()
    if not conn:
        return []
    try:
        role = event.data.get("reviewer_role", "")
        if not role:
            return []
        cur = conn.execute(
            "SELECT emails FROM notification_role_overrides WHERE chain_id = %s AND role = %s",
            (event.chain_id, role),
        )
        row = cur.fetchone()
        if row:
            emails = json.loads(row["emails"])
            return emails if isinstance(emails, list) else []
        return []
    except Exception:
        return []
    finally:
        conn.close()


def resolve_recipients(event: "NotificationEvent") -> list[str]:
    """Phân giải danh sách email từ event context.

    Priority: explicit recipients → DB role overrides → empty.
    """
    if event.recipients:
        return event.recipients

    if event.chain_id:
        emails = _resolve_from_db_overrides(event)
        if emails:
            return emails

    return []
