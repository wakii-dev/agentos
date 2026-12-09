"""Pure helpers of the ``comment_staleness`` op (split out for the size budget, #2106):
accent folding, ISO instants, this workflow's own reminder text, the once-a-day check."""

from __future__ import annotations

import datetime as dt
import re
import unicodedata

from .base import OperationError


def _fold(text: str) -> str:
    """Lower-case + strip Vietnamese diacritics (OQ-6) for ack matching."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    no_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    # đ/Đ carry no combining mark; normalise explicitly.
    return no_marks.replace("đ", "d")


def _parse_instant(value: object, *, field: str) -> dt.datetime:
    if not isinstance(value, str) or not value.strip():
        raise OperationError(f"comment_staleness: {field} must be a non-empty ISO string",
                             kind="comment_staleness")
    try:
        parsed = dt.datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise OperationError(f"comment_staleness: {field} {value!r} is not ISO 8601: {exc}",
                             kind="comment_staleness") from exc
    if parsed.tzinfo is None:
        raise OperationError(f"comment_staleness: {field} {value!r} needs a timezone offset",
                             kind="comment_staleness")
    return parsed


#: This workflow's OWN reminder, recognised by its TEXT (accent-folded ``_BRANCH_TEMPLATE``
#: core "Ticket <key> đã hơn <age> chưa có trao đổi mới"), not by its author: since
#: ``item_actor_pat`` (spec ams-w1-03-monitor-pat-auto) the reminder is written AS the
#: ticket's Monitor, so ``bot_username`` alone no longer catches it — counting it would
#: reset the clock and re-remind every cycle (every 5 minutes on a test cadence).
#: Two shapes are recognised / Nhận cả hai dạng: the AMS-sheet sentence (row 7, since #2934)
#: "Đến hiện tại vẫn chưa có thông tin phản hồi mới nhất trên ticket này" and the pre-#2934
#: text, so a ticket already reminded the old way is not reminded again.
_OWN_REMINDER = re.compile(
    r"ticket \S+ da hon .{1,24}? chua co trao doi moi"
    r"|den hien tai van chua co thong tin phan hoi moi nhat tren ticket nay")


def _is_own_reminder(body: str) -> bool:
    return bool(_OWN_REMINDER.search(_fold(body)))


def _reminded_today(comments: list, *, now: dt.datetime, zone: str | None) -> bool:
    """True when one of ``comments`` is this workflow's own reminder dated ``now``'s calendar
    day in ``zone`` (the run clock's), else in ``now``'s own offset (R-9: at most one reminder
    per ticket per day), whoever it is attributed to."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(zone) if zone else now.tzinfo
    today = now.astimezone(tz).date()
    for c in comments:
        if not isinstance(c, dict) or not _is_own_reminder(str(c.get("body") or "")):
            continue
        created = _parse_instant(c.get("created"), field="comment.created")
        if created.astimezone(tz).date() == today:
            return True
    return False
