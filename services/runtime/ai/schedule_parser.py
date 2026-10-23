"""G8 — Schedule Parser: natural language → cron expression.

Pure deterministic regex/pattern-based. No LLM needed.
Default timezone: Asia/Ho_Chi_Minh.
"""
from __future__ import annotations

import re

_DEFAULT_TZ = "Asia/Ho_Chi_Minh"

# Day name mappings
_DAYS = {
    "monday": 1, "mon": 1, "thứ hai": 1, "thứ 2": 1, "t2": 1,
    "tuesday": 2, "tue": 2, "thứ ba": 2, "thứ 3": 2, "t3": 2,
    "wednesday": 3, "wed": 3, "thứ tư": 3, "thứ 4": 3, "t4": 3,
    "thursday": 4, "thu": 4, "thứ năm": 4, "thứ 5": 4, "t5": 4,
    "friday": 5, "fri": 5, "thứ sáu": 5, "thứ 6": 5, "t6": 5,
    "saturday": 6, "sat": 6, "thứ bảy": 6, "thứ 7": 6, "t7": 6,
    "sunday": 0, "sun": 0, "chủ nhật": 0, "cn": 0,
}

# Cron validation: 5 fields
_CRON_RE = re.compile(r"^[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+\s+[0-9*/,\-]+$")


def _parse_time(text: str) -> tuple[int, int] | None:
    """Extract HH:MM from text. Returns (hour, minute) or None."""
    # "7am", "7:30am", "7:30 am", "07:00", "9:30"
    m = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", text, re.I)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if m.group(3):
            if m.group(3).lower() == "pm" and h < 12:
                h += 12
            elif m.group(3).lower() == "am" and h == 12:
                h = 0
        return (h, mi)

    m = re.search(r"(\d{1,2})\s*(am|pm)", text, re.I)
    if m:
        h = int(m.group(1))
        if m.group(2).lower() == "pm" and h < 12:
            h += 12
        elif m.group(2).lower() == "am" and h == 12:
            h = 0
        return (h, 0)

    # Vietnamese: "7h", "7h30", "7 giờ", "7 giờ 30", "7h sáng", "3h chiều"
    m = re.search(r"(\d{1,2})\s*(?:h|giờ)\s*(\d{2})?\s*(sáng|chiều)?", text, re.I)
    if m:
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) else 0
        if m.group(3) and m.group(3).lower() == "chiều" and h < 12:
            h += 12
        return (h, mi)

    # Bare "HH:MM" without am/pm
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
    if m:
        return (int(m.group(1)), int(m.group(2)))

    return None


def _find_day(text: str) -> int | None:
    """Find a single day-of-week in text."""
    lower = text.lower()
    for name, num in sorted(_DAYS.items(), key=lambda x: -len(x[0])):
        if name in lower:
            return num
    return None


def _find_day_range(text: str) -> str | None:
    """Detect weekday/mon-fri patterns."""
    lower = text.lower()
    if any(w in lower for w in ("weekday", "mon-fri", "monday to friday", "thứ 2-6", "t2-t6", "món-fri", "ngày làm việc", "ngày làm", "các ngày trong tuần")):
        return "1-5"
    if any(w in lower for w in ("weekend", "sat-sun", "cuối tuần", "thứ 7 và cn")):
        return "0,6"
    return None


def parse_schedule(natural_language: str, *, allow_monthly: bool = False) -> dict:
    """Parse natural language schedule to cron.

    Returns: {ok, cron, timezone, parsed_intent, error?}
    """
    if not natural_language or not natural_language.strip():
        return {"ok": False, "cron": None, "timezone": _DEFAULT_TZ, "parsed_intent": "", "error": "EMPTY_SCHEDULE"}

    text = natural_language.strip()

    # Check if already a valid 5-field cron
    if _CRON_RE.match(text):
        return {"ok": True, "cron": text, "timezone": _DEFAULT_TZ, "parsed_intent": f"Explicit cron: {text}"}

    lower = text.lower()

    # "every N minutes"
    m = re.search(r"every\s+(\d+)\s+minute", lower)
    if m:
        mins = int(m.group(1))
        if 1 <= mins <= 59:
            return {"ok": True, "cron": f"*/{mins} * * * *", "timezone": _DEFAULT_TZ, "parsed_intent": f"Every {mins} minutes"}

    # "every hour"
    if re.search(r"every\s+hour|hourly", lower):
        return {"ok": True, "cron": "0 * * * *", "timezone": _DEFAULT_TZ, "parsed_intent": "Every hour"}

    # "every weekday at TIME" / "mon-fri at TIME"
    day_range = _find_day_range(text)
    time_parsed = _parse_time(text)

    if day_range and time_parsed:
        h, mi = time_parsed
        return {"ok": True, "cron": f"{mi} {h} * * {day_range}", "timezone": _DEFAULT_TZ, "parsed_intent": f"Days {day_range} at {h:02d}:{mi:02d}"}

    # "daily at TIME" + Vietnamese "hàng ngày", "mỗi ngày"
    if "daily" in lower or "every day" in lower or "hàng ngày" in lower or "mỗi ngày" in lower:
        if time_parsed:
            h, mi = time_parsed
            return {"ok": True, "cron": f"{mi} {h} * * *", "timezone": _DEFAULT_TZ, "parsed_intent": f"Daily at {h:02d}:{mi:02d}"}
        return {"ok": True, "cron": "0 9 * * *", "timezone": _DEFAULT_TZ, "parsed_intent": "Daily at 09:00 (default)"}

    # "weekly" / "hàng tuần" / "mỗi tuần"
    if "weekly" in lower or "hàng tuần" in lower or "mỗi tuần" in lower:
        if time_parsed:
            h, mi = time_parsed
        else:
            h, mi = 9, 0
        return {"ok": True, "cron": f"{mi} {h} * * 1", "timezone": _DEFAULT_TZ, "parsed_intent": f"Weekly on Monday at {h:02d}:{mi:02d}"}

    # Monthly schedules fire on the first day, matching the wizard's date preview.
    if allow_monthly and ("monthly" in lower or "hàng tháng" in lower or "mỗi tháng" in lower):
        h, mi = time_parsed if time_parsed else (9, 0)
        return {"ok": True, "cron": f"{mi} {h} 1 * *", "timezone": _DEFAULT_TZ, "parsed_intent": f"Monthly on day 1 at {h:02d}:{mi:02d}"}

    # "every <day>" e.g. "every Monday"
    day = _find_day(text)
    if day is not None:
        if time_parsed:
            h, mi = time_parsed
        else:
            h, mi = 9, 0  # default 9am
        return {"ok": True, "cron": f"{mi} {h} * * {day}", "timezone": _DEFAULT_TZ, "parsed_intent": f"Every day-{day} at {h:02d}:{mi:02d}"}

    # Weekday range without explicit "every weekday" keyword but with time
    if day_range and not time_parsed:
        return {"ok": True, "cron": f"0 9 * * {day_range}", "timezone": _DEFAULT_TZ, "parsed_intent": f"Days {day_range} at 09:00 (default)"}

    # Last resort: if we have a time but no day info, assume daily
    if time_parsed:
        h, mi = time_parsed
        return {"ok": True, "cron": f"{mi} {h} * * *", "timezone": _DEFAULT_TZ, "parsed_intent": f"Daily at {h:02d}:{mi:02d} (inferred)"}

    return {"ok": False, "cron": None, "timezone": _DEFAULT_TZ, "parsed_intent": "", "error": "INVALID_SCHEDULE"}


# ── Structured schedule → cron (spec cowork-teach-activate-wizard R-4) ──────────
#
# The Cowork activate wizard sends a STRUCTURED choice (frequency + weekday /
# day-of-month + time) rather than natural language, so the schedule is exact and
# never guessed. This builder is the ONE place that maps that choice to a cron —
# deterministic, no LLM, additive beside parse_schedule (which stays for the NL
# path the Portal still uses). "Last day of month" is the cron `L` day-of-field,
# which croniter resolves to the real last day (28/29/30/31) per month.

#: Valid frequencies for a structured schedule spec.
SCHEDULE_FREQS: tuple[str, ...] = ("daily", "weekly", "monthly")
#: Non-numeric day-of-month choices: the real first / last day of each month.
_DOM_ALIASES = {"first": "1", "last": "L"}


class ScheduleSpecError(ValueError):
    """A structured schedule spec that cannot be turned into a cron (fail-loud)."""


def _spec_time(spec: dict) -> tuple[int, int]:
    raw = spec.get("time")
    if not isinstance(raw, str):
        raise ScheduleSpecError("time_required")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", raw.strip())
    if not m:
        raise ScheduleSpecError("time_format")
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        raise ScheduleSpecError("time_range")
    return h, mi


def schedule_spec_to_cron(spec: dict) -> str:
    """Build a 5-field cron from a structured schedule choice.

    ``spec`` = ``{freq, time:"HH:MM", day_of_week?, day_of_month?}``:
      * ``daily``   → ``MI H * * *``
      * ``weekly``  → ``MI H * * D``        (D = ``day_of_week`` 0..6, 0=Sunday)
      * ``monthly`` → ``MI H N * *``        (N = ``day_of_month`` 1..28),
                      ``MI H 1 * *`` for ``"first"``, ``MI H L * *`` for ``"last"``
                      (``L`` = the real last day of the month, resolved by croniter).

    Raises :class:`ScheduleSpecError` on any malformed field — the caller surfaces a
    422 the person can act on, never a silently-wrong schedule (harness §0).
    """
    if not isinstance(spec, dict):
        raise ScheduleSpecError("spec_type")
    freq = spec.get("freq")
    if freq not in SCHEDULE_FREQS:
        raise ScheduleSpecError(f"freq:{freq}")
    h, mi = _spec_time(spec)

    if freq == "daily":
        return f"{mi} {h} * * *"

    if freq == "weekly":
        dow = spec.get("day_of_week")
        if not isinstance(dow, int) or isinstance(dow, bool) or not (0 <= dow <= 6):
            raise ScheduleSpecError(f"day_of_week:{dow}")
        return f"{mi} {h} * * {dow}"

    # monthly
    dom = spec.get("day_of_month")
    if isinstance(dom, str) and dom in _DOM_ALIASES:
        field = _DOM_ALIASES[dom]
    elif isinstance(dom, int) and not isinstance(dom, bool) and 1 <= dom <= 28:
        field = str(dom)
    else:
        raise ScheduleSpecError(f"day_of_month:{dom}")
    return f"{mi} {h} {field} * *"
