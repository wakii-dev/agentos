"""D1-P2 (tk_37e0947a30) thành phần 3 — Org Brain namespace
org.brain.<client_id>.* — delegation-only: worker đọc CHỈ qua API có
scope check tenant.py; ghi qua owner/captain role."""
from __future__ import annotations

import json
import time
from typing import Any

from services.api.orgs import _exec, _rows


def brain_key(client_id: str, path: str) -> str:
    """Key chuẩn org.brain.<client_id>.<path> — path không chứa dấu hai chấm."""
    return f"org.brain.{client_id}.{path.strip('.')}"


def read_brain(client_id: str, path: str, *, requester_org: str) -> Any:
    """Delegation-only đọc: requester PHẢI cùng client_id (tenant.py mapping
    client_id=org_id) — khác client → DENY (None + không lộ key)."""
    if client_id != requester_org:
        return None
    rows = _rows("SELECT value FROM org_brain WHERE client_id=%s AND path=%s",
                 (client_id, brain_key(client_id, path)))
    if not rows:
        return None
    try:
        return json.loads(rows[0]["value"])
    except (ValueError, TypeError):
        return rows[0]["value"]



def write_brain(client_id: str, path: str, value: Any) -> None:
    """Ghi (owner/captain role — caller check role trước khi gọi)."""
    _exec(
        "INSERT INTO org_brain (client_id, path, value, updated_at) "
        "VALUES (%s,%s,%s,%s) ON CONFLICT (client_id, path) "
        "DO UPDATE SET value=EXCLUDED.value, updated_at=EXCLUDED.updated_at",
        (client_id, brain_key(client_id, path), json.dumps(value, ensure_ascii=False),
         int(time.time() * 1000)),
    )

