"""D2-HARNESS (tk_1c1c1de4ab) — night-mode policy per org.

Trong window đêm: ticket gặp checkpoint phase → KHÔNG dispatch vào session
bot (đêm không có người duyệt) → đánh dấu night_queued_at + event
gate_waiting; sáng (ngoài window) tick advance tự dispatch như thường —
không cần job riêng. INV9 đêm vẫn escalate (watchdog không đụng)."""
from __future__ import annotations

import time
from typing import Any

from services.api.portal_events import post_event

_cfg_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_CFG_TTL_S = 60.0


def parse_window(cfg: dict[str, Any]) -> tuple[int, int] | None:
    """night_mode {enabled, start 'HH:MM', end 'HH:MM'} → (phút, phút).
    Window qua đêm (start > end) hỗ trợ. Sai định dạng → None (khóa đêm off)."""
    if not cfg.get("enabled"):
        return None
    try:
        sh, sm = str(cfg["start"]).split(":")
        eh, em = str(cfg["end"]).split(":")
        return int(sh) * 60 + int(sm), int(eh) * 60 + int(em)
    except (KeyError, ValueError, TypeError):
        return None


def in_window(cfg: dict[str, Any], now_min: int | None = None) -> bool:
    w = parse_window(cfg)
    if w is None:
        return False
    start, end = w
    now_min = (time.localtime().tm_hour * 60 + time.localtime().tm_min) if now_min is None else now_min
    if start <= end:
        return start <= now_min < end
    return now_min >= start or now_min < end  # window qua đêm


def org_night_cfg(org_id: str) -> dict[str, Any]:
    """Đọc night_mode của org từ org_settings (cache 60s — tick gọi dày)."""
    cached = _cfg_cache.get(org_id)
    now = time.monotonic()
    if cached and now - cached[0] < _CFG_TTL_S:
        return cached[1]
    from services.api.harness_watch import _rows  # import muộn — tránh cycle

    rows = _rows(
        "SELECT night_mode FROM org_settings WHERE org_id=%s", (org_id,)
    )
    cfg = rows[0]["night_mode"] if rows else {}
    if isinstance(cfg, str):
        import json
        try:
            cfg = json.loads(cfg)
        except ValueError:
            cfg = {}
    _cfg_cache[org_id] = (now, cfg or {})
    return cfg or {}


async def checkpoint_queued_night(ticket: dict[str, Any]) -> bool:
    """Seam cho advance loop — True = phase checkpoint đang trong window đêm
    của org → KHÔNG dispatch (tick sáng tự advance). Side effect: đánh dấu
    tickets.night_queued_at + event gate_waiting (1 lần/phase bằng cờ cột)."""
    org_id = ticket.get("org_id") or ""
    cfg = org_night_cfg(org_id)
    if not in_window(cfg):
        return False
    now_ms = int(time.time() * 1000)
    from services.api.harness_watch import _rows
    from services.api.orgs import _exec

    # (D2 review) event chỉ post LẦN ĐẦU — tick sau trong window không spam
    already = _rows(
        "SELECT night_queued_at FROM tickets WHERE id=%s AND night_queued_at IS NOT NULL",
        (ticket["id"],),
    )
    if already:
        return True
    _exec(
        "UPDATE tickets SET night_queued_at=%s WHERE id=%s",
        (now_ms, ticket["id"]),
    )
    post_event("gate_waiting", {
        "ticketId": ticket["id"], "orgId": org_id, "reason": "night_mode",
    })
    return True
