"""Deterministic value candidates in one chat turn (spec capability-registry R-9, T-11).

Harness component: **Context** (ground a workflow input in what the user actually
wrote). This module only READS the turn: it lists every date, month, number, code
token and quoted text it can prove from the characters, each with its span. It
never decides which slot a value belongs to — :mod:`.slots` does that against the
target's typed schema, and an ambiguous or missing value becomes a question there.

Dates are computed by CODE from the tenant's "today" (never by a model): relative
words (``hôm nay`` / ``hôm qua`` / ``hôm kia`` / ``ngày mai`` / ``mai`` / ``ngày kia``),
``yyyy-mm-dd``, ``dd/mm/yyyy`` (``/`` ``-`` ``.``), ``ngày D tháng M [năm Y]`` and
``dd/mm`` without a year (= the current year). Months: ``tháng này/trước/sau``,
``tháng M/YYYY``, ``tháng M năm YYYY``, ``T9/2026``, ``mm/yyyy``, ``yyyy-mm``. A month
without a year (``tháng 9``) is NOT a value: in October it could be last month or a
past year, so it is asked. Vague phrases (``tuần trước``, ``đầu tháng``, weekdays)
produce nothing on purpose.

Matching runs on the accent-folded lowercase text (``text_utils.strip_accents_vi``
keeps the length, so spans line up with the original); codes and quoted text are cut
from the ORIGINAL characters so case is never rewritten.

A value is read only from what the person WROTE (#2099): a time word matches when its
original characters are that word with its own accents or with none at all — «khuyến
mãi», «thương mại» are not «mai» (tomorrow); a code is a whole word, never the ASCII
part of an accented one («có» is not a code ``c``, «kiểm» is not ``ki`` + ``m``,
«KM-Tết» is not ``KM``). The turn is read in NFC (composed accents). A misspelt accent
(«bửa nay») is no time word: it is asked, never guessed.

A pasted link (``http(s)://…``, spec access-request-chat-self-service R-4) is ONE value
of kind ``url``: its characters are claimed first, so nothing inside it (a ticket code,
a date in a path, a page id) is offered as a separate token, number or date — a link
names what the person wants to reach, and only a declared ``x-agentos-derive`` rule
(:mod:`.slot_derive`) may read a slot value out of it.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from services.runtime.text_utils import strip_accents_vi

#: Redaction placeholders (``«NAME_1»``) are never a value: the real text was masked.
_SENTINEL = re.compile(r"«[^»]*»")

#: Relative day words as written WITH their accents (matched as written, or unaccented).
_RELATIVE_DAYS: tuple[tuple[str, int], ...] = (
    ("hôm nay", 0), ("bữa nay", 0), ("hôm qua", -1), ("hôm kia", -2),
    ("ngày mai", 1), ("ngày kia", 2),
)
#: A bare ``mai`` (tomorrow) right after these words is a person's name (``chị Mai``).
_NAME_TITLES = ("anh", "chi", "em", "ban", "co", "chu", "bac", "ong", "ba", "a", "c")

_ISO_DATE = re.compile(r"(?<![\d/.-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d/.-])")
_DMY = re.compile(r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?![\d/.-])")
_WORDS_DATE = re.compile(r"\bngay (\d{1,2}) thang (\d{1,2})(?: nam (\d{4}))?\b")
_DM = re.compile(r"(?<![\d/.-])(\d{1,2})/(\d{1,2})(?![\d/.-])")
_MONTH_WORD_YEAR = re.compile(r"\bthang (\d{1,2})(?:/| nam | )(\d{4})\b")
_MONTH_T = re.compile(r"\bt(\d{1,2})/(\d{4})\b")
_MONTH_MY = re.compile(r"(?<![\d/.-])(\d{1,2})/(\d{4})(?![\d/.-])")
_MONTH_YM = re.compile(r"(?<![\d/.-])(\d{4})-(\d{2})(?![\d/.-])")
_MONTH_REL = re.compile(r"\bthang (nay|truoc|sau|toi)\b")
#: Time phrases that NAME a date/month without fixing it. They yield no value, but a turn
#: that has one next to a precise value names two times ⇒ the slot is ambiguous.
_VAGUE_DATE = re.compile(
    r"\b(?:tuan (?:nay|truoc|sau|toi)|dau thang|cuoi thang|giua thang|"
    r"thu (?:hai|ba|tu|nam|sau|bay)|chu nhat|cuoi tuan|dau tuan)\b")
_VAGUE_MONTH = re.compile(r"\bthang (\d{1,2})\b(?!\s*(?:/|nam)\s*\d)")
_RANGE_GAP = re.compile(r"^\s*(?:den|toi|-|–|—)\s*(?:ngay\s*)?$")
_NUMBER = re.compile(r"(?<![\w.,/-])(\d{1,9})(?![\w.,/-])")
#: A code is a whole word: no letter of any script (an accented one) glued to either end,
#: and the run is atomic so a ``-`` never cuts one short («KM-Tết» is no code ``KM``); a
#: run glued after a ``-`` is not read either («ĐH-3128…»): it is asked, never guessed.
_TOKEN = re.compile(r"(?<![\w-])[A-Za-z0-9][A-Za-z0-9_-]*+(?!\w)")
_QUOTED = re.compile(r"\"([^\"]{1,200})\"|“([^”]{1,200})”")
#: A link the person pasted: scheme + everything up to whitespace, a quote, an angle
#: bracket or a redaction mark. Sentence punctuation stuck to its end is not part of it.
_URL = re.compile(r"https?://[^\s<>\"'«»“”]+", re.IGNORECASE)
_URL_TAIL = ".,;:!?)]}'"


@dataclass(frozen=True)
class Found:
    """One value proven from the turn. ``span`` is ``(start, end)`` in the text."""

    kind: str  # date | month | number | token | quoted | url
    value: object
    span: tuple[int, int]


@dataclass(frozen=True)
class Candidates:
    """Everything the turn states, by kind (dates in order of appearance)."""

    dates: tuple[Found, ...] = ()
    months: tuple[Found, ...] = ()
    numbers: tuple[Found, ...] = ()
    tokens: tuple[Found, ...] = ()
    quoted: tuple[Found, ...] = ()
    #: Pasted links, in order of appearance (value = the link as written).
    urls: tuple[Found, ...] = ()
    #: ``(first, second)`` date pair written as a range ``từ A đến B`` (A ≤ B).
    date_range: tuple[str, str] | None = None
    #: Count of date / month mentions that are not a value (``tuần trước``, ``tháng 8``).
    vague_dates: int = 0
    vague_months: int = 0
    folded: str = field(default="", repr=False)


def fold(text: str) -> str:
    """Accent-folded lowercase text (same length as ``text``)."""
    return strip_accents_vi(text or "").lower()


def _date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _month(year: int, month: int) -> str | None:
    return f"{year:04d}-{month:02d}" if 1 <= month <= 12 and 1900 <= year <= 2999 else None


def _shift_month(today: date, delta: int) -> str:
    index = today.year * 12 + (today.month - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


class _Spans:
    """Character spans already claimed by a more specific match."""

    def __init__(self) -> None:
        self._taken: list[tuple[int, int]] = []

    def free(self, start: int, end: int) -> bool:
        return all(end <= a or start >= b for a, b in self._taken)

    def take(self, start: int, end: int) -> None:
        self._taken.append((start, end))


def _urls(original: str, spans: _Spans) -> list[Found]:
    out: list[Found] = []
    for match in _URL.finditer(original):
        start, value = match.start(), match.group(0).rstrip(_URL_TAIL)
        if len(value) > len("https://") and spans.free(start, start + len(value)):
            spans.take(start, start + len(value))
            out.append(Found("url", value, (start, start + len(value))))
    return out


def _as_written(original: str, span: tuple[int, int], word: str) -> bool:
    """The person wrote ``word`` itself — with its accents, or with none (#2099)."""
    written = original[span[0]:span[1]].lower()
    return written in (word, fold(word))


def _bare_mai(original: str, folded: str, spans: _Spans, today: date) -> list[Found]:
    out: list[Found] = []
    for match in re.finditer(r"\bmai\b", folded):
        start, end = match.span()
        if not spans.free(start, end) or not _as_written(original, (start, end), "mai"):
            continue  # «khuyến mãi», «thương mại»: another word, not "tomorrow"
        before = folded[:start].rstrip().split()
        if before and before[-1] in _NAME_TITLES:
            continue  # "chị Mai" is a person
        if original[start:start + 1].isupper() and before and not before[-1].endswith(
                (".", "!", "?", ",")):
            continue  # a capitalised "Mai" mid-sentence is a name, not "tomorrow"
        spans.take(start, end)
        out.append(Found("date", (today + timedelta(days=1)).isoformat(), (start, end)))
    return out


def _dates(original: str, folded: str, spans: _Spans, today: date) -> list[Found]:
    out: list[Found] = []
    for rx, build in (
        (_ISO_DATE, lambda m: _date(int(m[1]), int(m[2]), int(m[3]))),
        (_DMY, lambda m: _date(int(m[4]), int(m[3]), int(m[1]))),
        (_WORDS_DATE, lambda m: _date(int(m[3] or today.year), int(m[2]), int(m[1]))),
    ):
        for match in rx.finditer(folded):
            value = build(match)
            if value and spans.free(*match.span()):
                spans.take(*match.span())
                out.append(Found("date", value, match.span()))
    for word, delta in _RELATIVE_DAYS:
        for match in re.finditer(rf"\b{fold(word)}\b", folded):
            if spans.free(*match.span()) and _as_written(original, match.span(), word):
                spans.take(*match.span())
                out.append(Found("date", (today + timedelta(days=delta)).isoformat(),
                                 match.span()))
    out += _bare_mai(original, folded, spans, today)
    return out


def _months(folded: str, spans: _Spans, today: date) -> list[Found]:
    out: list[Found] = []
    for rx, build in (
        (_MONTH_WORD_YEAR, lambda m: _month(int(m[2]), int(m[1]))),
        (_MONTH_T, lambda m: _month(int(m[2]), int(m[1]))),
        (_MONTH_MY, lambda m: _month(int(m[2]), int(m[1]))),
        (_MONTH_YM, lambda m: _month(int(m[1]), int(m[2]))),
    ):
        for match in rx.finditer(folded):
            value = build(match)
            if value and spans.free(*match.span()):
                spans.take(*match.span())
                out.append(Found("month", value, match.span()))
    shift = {"nay": 0, "truoc": -1, "sau": 1, "toi": 1}
    for match in _MONTH_REL.finditer(folded):
        if spans.free(*match.span()):
            spans.take(*match.span())
            out.append(Found("month", _shift_month(today, shift[match[1]]), match.span()))
    return out


def _day_month(folded: str, spans: _Spans, today: date) -> list[Found]:
    out: list[Found] = []
    for match in _DM.finditer(folded):
        value = _date(today.year, int(match[2]), int(match[1]))
        if value and spans.free(*match.span()):
            spans.take(*match.span())
            out.append(Found("date", value, match.span()))
    return out


def _range(folded: str, dates: list[Found]) -> tuple[str, str] | None:
    """``từ A đến B``: exactly two dates, joined by đến/tới/-, opened by ``từ``."""
    if len(dates) != 2:
        return None
    first, second = sorted(dates, key=lambda f: f.span[0])
    gap = folded[first.span[1]:second.span[0]]
    opener = folded[:first.span[0]].rstrip()
    if not _RANGE_GAP.match(gap) or not re.search(r"\btu(?: ngay)?$", opener):
        return None
    a, b = str(first.value), str(second.value)
    return (a, b) if a <= b else None


def extract(text: str, *, today: date) -> Candidates:
    """Every value the turn states (see module docstring). Pure."""
    # NFC first: a decomposed turn (combining accents) would fold shorter than it is, so
    # spans would not line up and an accent mark would end a word (#2099).
    original = unicodedata.normalize(
        "NFC", _SENTINEL.sub(lambda m: " " * len(m.group(0)), text or ""))
    folded = fold(original)
    spans = _Spans()
    urls = _urls(original, spans)  # first: nothing inside a link is another value
    dates = _dates(original, folded, spans, today)
    months = _months(folded, spans, today)
    dates += _day_month(folded, spans, today)
    dates.sort(key=lambda f: f.span[0])
    numbers = [Found("number", int(m[1]), m.span()) for m in _NUMBER.finditer(folded)
               if spans.free(*m.span())]
    tokens = [Found("token", m.group(0), m.span()) for m in _TOKEN.finditer(original)
              if spans.free(*m.span())]
    quoted = [Found("quoted", (m[1] or m[2]).strip(), m.span())
              for m in _QUOTED.finditer(original) if (m[1] or m[2]).strip()]
    vague_dates = sum(1 for m in _VAGUE_DATE.finditer(folded) if spans.free(*m.span()))
    vague_months = sum(1 for m in _VAGUE_MONTH.finditer(folded) if spans.free(*m.span()))
    return Candidates(tuple(dates), tuple(months), tuple(numbers), tuple(tokens),
                      tuple(quoted), tuple(urls), _range(folded, dates), vague_dates,
                      vague_months, folded)


__all__ = ["Candidates", "Found", "extract", "fold"]
