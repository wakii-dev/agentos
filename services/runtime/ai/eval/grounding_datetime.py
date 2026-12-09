"""Date and time-of-day reading for grounding (spec ocr-core-quality R-6b, T-13).

Split from :mod:`.grounding` (file-size budget); :mod:`.grounding` re-exports every name, so
callers keep importing from it. One reader of a date / date-time / time of day written in a
document or a phone screen.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Any

_DATE_PATTERN = re.compile(
    r"(?P<iso>\b\d{4}-\d{1,2}-\d{1,2}\b)"
    r"|(?P<numeric>\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b)"
    r"|(?P<words>\bngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4}\b)",
    re.IGNORECASE,
)


def _date_from_quote(quote: str) -> date | None:
    matches = list(_DATE_PATTERN.finditer(quote))
    if len(matches) != 1:
        return None
    match = matches[0]
    try:
        if match.group("iso"):
            year, month, day = map(int, match.group("iso").split("-"))
        elif match.group("numeric"):
            day, month, year = map(int, re.split(r"[/-]", match.group("numeric")))
        else:
            day, month, year = map(int, re.findall(r"\d+", match.group("words")))
        return date(year, month, day)
    except (TypeError, ValueError):
        return None


def document_date(text: str) -> date | None:
    """The ONE date written in ``text`` in a document format the platform reads (ISO,
    ``dd/mm/yyyy`` / ``dd-mm-yyyy`` — Vietnamese day-first — or ``ngày d tháng m năm y``);
    ``None`` when there is none, more than one, or it is not a calendar date."""
    return _date_from_quote(text) if isinstance(text, str) else None


#: A time of day as documents and phone screens write it: ``14:35``, ``14:35:20``, ``14h35``,
#: ``02:35 PM`` / ``02:35 CH`` (Vietnamese ``SA``/``CH`` = AM/PM). Never inside a longer
#: number or another time.
_TIME_PATTERN = re.compile(
    r"(?<![\d:])(?P<h>\d{1,2})\s*[:hH]\s*(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?![\d:])"
    r"(?:\s*(?P<ap>AM|PM|SA|CH)(?!\w))?", re.IGNORECASE)
#: ``2026-10-05T14:35``: split the ISO ``T`` so the date and the time read as two tokens.
_ISO_T = re.compile(r"(?<=\d)T(?=\d)")
_ZONE_SUFFIX = re.compile(r":\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)


def _times(text: str) -> list[tuple[time, bool]]:
    """Every valid ``(time of day, written with seconds)`` in ``text``."""
    out = []
    for match in _TIME_PATTERN.finditer(_ISO_T.sub(" ", text)):
        hour, ampm = int(match.group("h")), (match.group("ap") or "").upper()
        if ampm and 1 <= hour <= 12:  # ``14:35 CH``: already 24-hour, the marker adds nothing
            hour = hour % 12 + (12 if ampm in ("PM", "CH") else 0)
        try:
            out.append((time(hour, int(match.group("m")), int(match.group("s") or 0)),
                        match.group("s") is not None))
        except ValueError:
            continue
    return out


def datetime_parts(text: Any) -> tuple[date | None, time | None, bool] | None:
    """``(date, time of day, time written with seconds)`` that ``text`` writes — at most ONE
    :func:`document_date` and at most ONE time of day, in either order (two OCR lines
    joined) or ISO (``2026-10-05T14:35[:20]``); a part not written is ``None``. ``None`` when
    neither is written, either is written twice, a date is not a calendar day, or the text
    carries a time zone (a document writes local time)."""
    if not isinstance(text, str) or _ZONE_SUFFIX.search(text.strip()):
        return None
    plain = _ISO_T.sub(" ", text.strip())
    dates, times = len(_DATE_PATTERN.findall(plain)), _times(plain)
    day = document_date(plain)
    if dates > 1 or (dates and day is None) or len(times) > 1 or not (day or times):
        return None
    return day, (times[0][0] if times else None), bool(times) and times[0][1]


def document_datetime(text: str) -> tuple[datetime, bool] | None:
    """``(the ONE date-time written in text, written with seconds)`` or ``None``: a
    :func:`datetime_parts` with both a date and a time of day."""
    parts = datetime_parts(text)
    if parts is None or parts[0] is None or parts[1] is None:
        return None
    return datetime.combine(parts[0], parts[1]), parts[2]


def datetime_iso(text: Any) -> str | None:
    """The ISO form of a ``datetime`` value (ocr-core-quality R-6/T-13): date and time
    ``YYYY-MM-DDTHH:MM[:SS]`` or a time of day alone ``HH:MM[:SS]`` (a phone screen often
    shows only the time); ``None`` for a date alone or anything else. Seconds only when
    written."""
    parts = datetime_parts(text)
    if parts is None or parts[1] is None:
        return None
    clock = parts[1].isoformat(timespec="seconds" if parts[2] else "minutes")
    return f"{parts[0].isoformat()}T{clock}" if parts[0] else clock


def _datetime_relation(quote: str, value: Any) -> bool:
    """Every part the value carries is in ``quote``: its date as the quote's ONE date (when
    the value has a date) and its time of day (to the second when the value has seconds,
    else to the minute). A date alone is not a ``datetime`` value."""
    parts = datetime_parts(value) if datetime_iso(value) is not None else None
    if parts is None:
        return False
    day, want, has_seconds = parts
    if day is not None and document_date(_ISO_T.sub(" ", quote)) != day:
        return False
    return any((t if has_seconds else t.replace(second=0)) == want for t, _s in _times(quote))
